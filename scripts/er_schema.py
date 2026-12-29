"""Read the SQLite catalog and render the detailed key and index reference."""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from html import escape
import re
import sqlite3


SQLITE_CASE = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    required: bool
    pk: int
    generated: bool


@dataclass(frozen=True)
class Index:
    name: str
    columns: str
    predicate: str
    unique: bool


@dataclass(frozen=True)
class Table:
    name: str
    columns: dict
    pk: tuple
    uniques: tuple
    indexes: tuple


@dataclass(frozen=True)
class ForeignKey:
    ident: str
    source: str
    target: str
    local: tuple
    remote: tuple
    action: str
    children: str
    parents: str


def anchor(name):
    """Keep existing table anchors and give quoted identifiers safe, unique anchors."""
    return name if re.fullmatch(r"[A-Za-z0-9_]+", name) else "~" + name.encode("utf-8").hex()


def columns_text(columns):
    return "(" + ", ".join(columns) + ")"


def wrap_identifier(name):
    return escape(name).replace("_", "_<wbr>")


def _index_definition(sql):
    # Ignore quotes and comments when finding the index's top-level parentheses and WHERE.
    tokens = r"""--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|"(?:""|[^"])*"|`(?:``|[^`])*`|\[[^\]]*\]|\w+|[()]"""
    depth = 0
    start = end = None
    for match in re.finditer(tokens, sql, re.S):
        token = match[0]
        if token == "(":
            if start is None:
                start = match.start()
            depth += 1
        elif token == ")":
            depth -= 1
            if depth == 0:
                end = match.end()
        elif depth == 0 and end is not None and token.upper() == "WHERE":
            return " ".join(sql[start:end].splitlines()), " ".join(sql[match.end():].strip().splitlines())
    return " ".join(sql[start:end].splitlines()), ""


def _default_profile(conn, tables):
    fields = ("profile_key", "model_name", "dimensions", "query_template", "document_template")
    table = tables.get("embedding_profiles")
    if table is None or not set(fields) <= table.columns.keys():
        return None
    # This pinned application configuration is the only row data used in the diagrams.
    return conn.execute("""
        SELECT profile_key, model_name, dimensions, query_template, document_template
        FROM embedding_profiles WHERE profile_key = ?
    """, ("embeddinggemma-2-text-768-v1",)).fetchone()


def read_schema(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        tables = {}
        for name, without_rowid, strict in conn.execute("""
            SELECT t.name, p.wr, p.strict
            FROM sqlite_schema AS t JOIN pragma_table_list AS p ON p.name = t.name AND p.schema = 'main'
            WHERE t.type = 'table' AND p.type IN ('table', 'virtual') AND t.name NOT GLOB 'sqlite_*'
            ORDER BY t.rowid
        """):
            rows = conn.execute("SELECT * FROM pragma_table_xinfo(?) ORDER BY cid", (name,)).fetchall()
            pk = tuple(row["name"] for row in sorted(rows, key=lambda col: col["pk"]) if row["pk"])
            declared_indexes = conn.execute("SELECT * FROM pragma_index_list(?) ORDER BY seq DESC", (name,)).fetchall()
            has_pk_index = any(row["origin"] == "pk" for row in declared_indexes)
            columns = {
                row["name"]: Column(
                    row["name"], row["type"],
                    bool(row["notnull"] or row["pk"] and (
                        strict or without_rowid or len(pk) == 1 and not has_pk_index
                    )),
                    row["pk"], row["hidden"] in (2, 3),
                )
                for row in rows if row["hidden"] != 1
            }
            uniques = []
            indexes = []
            for row in declared_indexes:
                index = row["name"]
                keys = tuple(item[0] for item in conn.execute("SELECT name FROM pragma_index_info(?) ORDER BY seqno", (index,)))
                if row["unique"] and not row["partial"] and row["origin"] != "pk" and None not in keys:
                    uniques.append(keys)
                if row["origin"] == "c":
                    sql = conn.execute("SELECT sql FROM sqlite_schema WHERE type='index' AND name=?", (index,)).fetchone()[0]
                    definition, predicate = _index_definition(sql)
                    indexes.append(Index(index, definition, predicate, bool(row["unique"])))
            tables[name] = Table(name, columns, pk, tuple(uniques), tuple(indexes))

        if not tables:
            raise ValueError("The database contains no application tables. Run rsmx init before generating diagrams.")

        names = {name.translate(SQLITE_CASE): name for name in tables}
        column_names = {
            name: {col.translate(SQLITE_CASE): col for col in table.columns}
            for name, table in tables.items()
        }
        result = []
        ids = Counter()
        for table in tables.values():
            groups = defaultdict(list)
            for row in conn.execute("""
                SELECT * FROM pragma_foreign_key_list(?) ORDER BY id DESC, seq
            """, (table.name,)):
                groups[row["id"]].append(row)
            for rows in groups.values():
                target = names.get(rows[0]["table"].translate(SQLITE_CASE))
                if target is None:
                    raise ValueError(f"{table.name} refers to missing table {rows[0]['table']}.")
                local = tuple(column_names[table.name][row["from"].translate(SQLITE_CASE)] for row in rows)
                remote = tuple(row["to"] for row in rows)
                if remote == (None,) * len(rows):
                    remote = tables[target].pk
                else:
                    remote = tuple(column_names[target].get(col.translate(SQLITE_CASE)) if col is not None else None
                                   for col in remote)
                if len(remote) != len(local) or None in remote:
                    raise ValueError(f"{table.name} has a foreign key with unresolved columns in {target}.")
                base_id = f"fk-{anchor(table.name)}--{anchor(target)}"
                ids[base_id] += 1
                ident = base_id if ids[base_id] == 1 else f"{base_id}--{ids[base_id]}"
                unique_fk = any(key and set(key) <= set(local) for key in (table.pk, *table.uniques))
                result.append(ForeignKey(
                    ident, table.name, target, local, remote, rows[0]["on_delete"],
                    "0..1" if unique_fk else "0..*", "1" if all(table.columns[c].required for c in local) else "0..1",
                ))

        return tables, tuple(result), _default_profile(conn, tables)


def _relationship(ref, page, link_for):
    return f"""
        <li class="relation" id="{ref.ident}" data-source="{escape(ref.source)}" data-target="{escape(ref.target)}"
            data-local="{escape(','.join(ref.local))}" data-remote="{escape(','.join(ref.remote))}" data-delete="{ref.action}"
            data-children="{ref.children}" data-parents="{ref.parents}">
          <div class="from"><span class="eyebrow">Child FK</span><code>{escape(columns_text(ref.local))}</code></div>
          <div class="relation-cardinality" aria-label="{ref.children} children per parent, {ref.parents} parents per child">
            <code>{ref.children}</code><span class="link-line{' is-optional' if ref.parents == '0..1' else ''}" aria-hidden="true"></span><code>{ref.parents}</code>
          </div>
          <div class="to"><a href="{link_for(ref.target, page)}"><code>{escape(ref.target)}</code></a><code>{escape(columns_text(ref.remote))}</code></div>
          <div class="delete"><span class="eyebrow">On delete</span><code>{ref.action}</code></div>
        </li>"""


def _index_register(table):
    if not table.indexes:
        return ""
    rows = []
    for index in table.indexes:
        labels = " · ".join(label for show, label in ((index.unique, "Unique"), (index.predicate, "Partial")) if show)
        detail = f'<span class="eyebrow">{labels}</span> ' if labels else ""
        if index.predicate:
            detail += f'<code>WHERE {escape(index.predicate)}</code>'
        predicate = f'<span class="index-predicate">{detail.rstrip()}</span>' if detail else ""
        rows.append(f"""
        <div class="index-entry">
          <dt><code>{wrap_identifier(index.name)}</code></dt>
          <dd><code>{escape(index.columns)}</code>{predicate}</dd>
        </div>""")
    return f"""
    <section class="index-register" id="indexes-{anchor(table.name)}" tabindex="-1">
      <h4 class="eyebrow">Indexes</h4>
      <dl>{''.join(rows)}
      </dl>
    </section>"""


def article(table, references, page, link_for, note=""):
    local_fks = [ref for ref in references if ref.source == table.name]
    fk_columns = {column for ref in local_fks for column in ref.local}
    pk = f'<p><strong>PK</strong> <code>{escape(columns_text(table.pk))}</code></p>' if table.pk else ""
    uq = " · ".join(escape(columns_text(columns)) for columns in table.uniques)
    uq = f'<p><strong>UQ</strong> <code>{uq}</code></p>' if uq else ""
    relation_rows = "".join(_relationship(ref, page, link_for) for ref in local_fks)
    relations = f'<ul class="relationships">{relation_rows}</ul>' if relation_rows else ""
    detail = []
    for col in table.columns.values():
        flags = []
        if col.pk:
            flags.append(f"PK {col.pk}")
        if col.name in fk_columns:
            flags.append("FK")
        if col.generated:
            flags.append("generated")
        flags.append("required" if col.required else "nullable")
        detail.append(
            f'<div class="col-detail" data-column="{escape(col.name)}"><dt><code>{wrap_identifier(col.name)}</code></dt>'
            f'<dd><code>{escape(col.type or "—")}</code> · {" · ".join(flags)}</dd></div>'
        )
    return f"""
  <article class="table-entry" id="keys-{anchor(table.name)}" data-table="{escape(table.name)}" data-pk="{escape(','.join(table.pk))}">
    <header class="table-header">
      <h3><code>{escape(table.name)}</code></h3>
      {pk}{uq}
    </header>
    {relations}
    {f'<p class="register-notes">{note}</p>' if note else ''}
    <details>
      <summary>Columns <span class="count">{len(detail)}</span></summary>
      <dl class="column-register">{''.join(detail)}</dl>
    </details>{_index_register(table)}
  </article>"""
