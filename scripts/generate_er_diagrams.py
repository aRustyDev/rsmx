"""Regenerate the rsmx ER overview and eight detail pages from a migrated SQLite file."""

import argparse
from collections import Counter
from html import escape
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from resumx.paths import DIAGRAMS_DIR, SCHEMA_DIR, workspace_database

if __package__:
    from .er_detail import VIEWS, detail_svg
    from .er_routing import TILE_HEIGHT, TILE_WIDTH, route, turns
    from .er_schema import anchor, article, columns_text, read_schema
else:
    from er_detail import VIEWS, detail_svg
    from er_routing import TILE_HEIGHT, TILE_WIDTH, route, turns
    from er_schema import anchor, article, columns_text, read_schema


ASSETS = Path(__file__).with_name("er_assets")
FONT = '<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&display=swap" rel="stylesheet">'
CARDINALITY = {"1": "one", "0..1": "zero-one", "0..*": "many"}
TABLE_TYPES = {
    "extracted": ("EXTRACTED", "Extracted data"),
    "analyzed": ("ANALYZED", "Analyzed data"),
    "operational": ("GENERATED / META", "Logs, generated data, and metadata"),
}


def asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def template(name, **values):
    return re.sub(r"@([A-Z_]+)@", lambda match: str(values[match[1]]), asset(name))


def page_name(slug):
    return f"rsmx-er-{slug}.html"


def relative_url(target, output):
    return quote(Path(os.path.relpath(target, output.resolve())).as_posix(), safe="/.")


def page(title, css, body, script=""):
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} · rsmx</title>
  {FONT}
  <style>
{asset('common.css')}{css}  </style>
</head>
<body>
<main id="top">
{body}
</main>
{f'<script>{chr(10)}{script}</script>' if script else ''}
</body>
</html>
"""
    return re.sub(r"^[ \t]+$", "", html, flags=re.MULTILINE)


def place_tables(layout, tables, references):
    groups = []
    owners = {}
    tiles = {}
    for group in layout["groups"]:
        members = {name: tile for name, tile in group["tables"].items() if name in tables}
        if not members:
            continue
        groups.append((group["slug"], group["title"], tuple(group["bounds"])))
        for name, tile in members.items():
            owners[name] = tile["view"]
            tiles[name] = (tile["x"], tile["y"], tile["kind"], group["slug"])

    additional = sorted(tables.keys() - owners.keys())
    # Follow incoming and outgoing FKs to the nearest established topic. Shared users
    # and the migration ledger do not determine the topic for an otherwise related table.
    unassigned = set(additional)
    while unassigned:
        assigned = {}
        for name in sorted(unassigned):
            neighbors = {ref.target for ref in references if ref.source == name}
            neighbors.update(ref.source for ref in references if ref.target == name)
            topics = Counter(owners[n] for n in neighbors - {"users", "schema_migrations"} if n in owners)
            if topics:
                assigned[name] = min(topics, key=lambda topic: (-topics[topic], topic))
        if not assigned:
            owners.update(dict.fromkeys(unassigned, "ownership"))
            break
        owners.update(assigned)
        unassigned.difference_update(assigned)

    height = 1164
    if additional:
        top = height
        rows = (len(additional)+4)//5
        for i, name in enumerate(additional):
            tiles[name] = (60+228*(i%5), top+60+84*(i//5), "operational", "additional")
        height = top+84*rows+84
        groups.append(("additional", "Additional tables", (36, top, 1176, height-top-24)))
    return 1248, height, groups, owners, tiles


def _coords(point):
    return f"{point[0]:g} {point[1]:g}"


def _offset(a, b, amount):
    dx, dy = b[0]-a[0], b[1]-a[1]
    return a[0]+dx*amount/(abs(dx)+abs(dy)), a[1]+dy*amount/(abs(dx)+abs(dy))


def _path(points, crossings):
    points = turns(points)
    segments = [f"M {_coords(points[0])}"]
    bridges = []
    for i, (start, end) in enumerate(zip(points, points[1:])):
        x, y = start
        a, b = end
        horizontal = y == b
        along = sorted((p for p in crossings if (
            horizontal and p[1] == y and min(x,a) < p[0] < max(x,a)
        )), key=lambda p: abs(x-p[0]))
        for point in along:
            before, after = _offset(point, start, 4.2), _offset(point, end, 4.2)
            arc = f"Q {_coords((point[0], y-7))} {_coords(after)}"
            segments.append(f"L {_coords(before)} {arc}")
            bridges.append((point, f"M {_coords(before)} {arc}"))
        if i+2 < len(points):
            before, after = _offset(end, start, 6), _offset(end, points[i+2], 6)
            segments.append(f"L {_coords(before)} Q {_coords(end)} {_coords(after)}")
        else:
            segments.append(f"L {_coords(end)}")
    return " ".join(segments), bridges


def _markers(point, toward, value):
    x,y = point
    dx,dy = (toward[0]-x)/12, (toward[1]-y)/12
    name = CARDINALITY[value]
    def tick(offset, side):
        return x+offset*dx+side*dy, y+offset*dy-side*dx

    a, b = _coords(tick(3,4)), _coords(tick(3,-4))
    root = f"L {_coords(tick(8,0))} " if value == "0..*" else ""
    first = f'<path class="overview-end card-{name}" d="M {a} {root}L {b}"/>'
    if value == "1":
        return first + f'<path class="overview-end card-{name}" d="M {_coords(tick(10,4))} L {_coords(tick(10,-4))}"/>'
    cx,cy = tick(14 if value=="0..*" else 10,0)
    return first + f'<circle class="overview-circle card-{name}" cx="{cx:g}" cy="{cy:g}" r="2.8"/>'


def _relationship(edge, points, crossings, groups, cross_group):
    # Cut a straight run near the middle, leaving crossings and corners in one half.
    choices = [i for i in range(1,len(points)-1) if points[i] not in crossings and (
        points[i-1][0]==points[i+1][0] or points[i-1][1]==points[i+1][1]
    )]
    if choices:
        split = min(choices, key=lambda i: abs(i-len(points)/2))
        left, right, dash_offset = points[:split+1], points[split:], (-12*split) % 9
    else:
        mid = _offset(points[0], points[1], 6)
        left, right, dash_offset = [points[0],mid], [mid,*points[1:]], 3
    child_color, parent_color = CARDINALITY[edge.children], CARDINALITY[edge.parents]
    first, first_bridges = _path(left, crossings)
    last, last_bridges = _path(right, crossings)
    optional = " overview-optional" if edge.parents == "0..1" else ""
    grouping = " overview-cross-zone" if cross_group else ""
    description = (f"{edge.source} {columns_text(edge.local)} references {edge.target} {columns_text(edge.remote)}. "
                   f"Children per parent {edge.children}. Parents per child {edge.parents}. On delete {edge.action}.")
    line = f"""
      <g class="overview-edge{optional}{grouping}" data-fk="{edge.ident}">
        <title>{escape(description)}</title>
        <path class="overview-wire card-{child_color}" d="{first}"/><path class="overview-wire card-{parent_color}" d="{last}" style="stroke-dashoffset: {dash_offset}"/>
        {_markers(points[0],points[1],edge.children)}{_markers(points[-1],points[-2],edge.parents)}
      </g>"""
    bridges = []
    for color, arcs in ((child_color,first_bridges),(parent_color,last_bridges)):
        for (a,b), path in arcs:
            zone = next((slug for slug,_,(x,y,w,h) in groups if x<a<x+w and y<b<y+h),None)
            mask = f" zone-{zone}" if zone else ""
            bridges.append(f'<path class="overview-hop-mask{mask}" d="{path}"/><path class="overview-wire card-{color}" d="{path}"/>')
    bridge_group = f'<g class="overview-edge overview-hops{grouping}" data-hop="{edge.ident}" aria-hidden="true">{"".join(bridges)}</g>' if bridges else ""
    return line, bridge_group


def overview_svg(width, height, groups, tiles, refs, hints, link_for):
    labels = [(x+6, y+7, len(title)*6+18, 23) for _,title,(x,y,w,h) in groups]
    paths, hops = route({name: xy[:2] for name,xy in tiles.items()}, labels, refs, hints, width, height)

    zones = [
        f'<rect class="overview-zone zone-{slug}" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>'
        f'<text class="overview-zone-title zone-{slug}" x="{x+14}" y="{y+23}">{escape(title)}</text>'
        for slug,title,(x,y,w,h) in groups
    ]
    lines, bridges = [], []
    related = {n: [] for n in tiles}
    for edge in refs:
        line, bridge = _relationship(edge, paths[edge.ident], hops[edge.ident], groups, tiles[edge.source][3]!=tiles[edge.target][3])
        lines.append(line)
        bridges.append(bridge)
        for name in {edge.source, edge.target}:
            related[name].append(edge.ident)

    nodes, styles = [], []
    for name,(x,y,kind,_) in tiles.items():
        token = anchor(name)
        label, category = TABLE_TYPES[kind]
        sizing = ' textLength="168" lengthAdjust="spacingAndGlyphs"' if len(name)*6.6>168 else ""
        isolated = ' data-isolated=""' if not related[name] else ""
        nodes.append(f"""
      <a class="overview-entity tile-{kind}" data-entity="{token}"{isolated} id="table-{token}" href="{link_for(name, 'overview')}" aria-label="{escape(name)} · {category} · open table keys">
        <rect x="{x}" y="{y}" width="{TILE_WIDTH}" height="{TILE_HEIGHT}" rx="6"/>
        <text class="tile-kind" x="{x+12}" y="{y+17}">{label}</text><text class="tile-name" x="{x+12}" y="{y+33}"{sizing}>{escape(name)}</text>
      </a>""")
        if related[name]:
            selectors = ",".join(f'[data-{attr}="{key}"]' for attr in ("fk","hop") for key in related[name])
            styles.append(f'.overview-map:has([data-entity="{token}"]:is(:hover,:focus-visible,:target)) :is({selectors}) {{opacity:1}}')

    svg = f"""<svg class="overview-map" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}"
         style="min-width: {width}px; --map-width: {width}px; --map-height: {height}px"
         role="img" aria-labelledby="rsmx-schema-overview-title rsmx-schema-overview-desc">
      <title id="rsmx-schema-overview-title">All rsmx tables and foreign keys</title>
      <desc id="rsmx-schema-overview-desc">The migrated schema contains {len(tiles)} application tables and {len(refs)} foreign keys. Crow’s-foot marks show relationship cardinality.</desc>
      <rect class="canvas" width="{width}" height="{height}"/>
      {''.join(zones)}
      {''.join(lines)}
      {''.join(bridges)}
      {''.join(nodes)}
    </svg>"""
    return svg, "\n".join(styles)+"\n"


def _render(database, output):
    tables, references, profile = read_schema(database)
    layout = json.loads(asset("layout.json"))
    width, height, groups, owners, tiles = place_tables(layout, tables, references)
    def link_for(name, current):
        target = owners[name]
        if current == target:
            return f"#keys-{anchor(name)}"
        if current == "overview":
            return f"{page_name(target)}#keys-{anchor(name)}"
        return f"rsmx-er.html#table-{anchor(name)}"

    profile_title = ""
    if profile:
        model = profile["model_name"]
        profile_title = "EmbeddingGemma 2" if model.startswith("embeddinggemma-2:") else model
    source_link = relative_url(SCHEMA_DIR / "schema.sql", output)
    migrations_link = relative_url(SCHEMA_DIR / "migrations", output) + "/"
    notes = {
        "embedding_queue": 'Each job queues an embedding target for the same user.',
        "schema_migrations": 'The migration runner records each installed version and its UTC application time here.',
        "match_run_snapshots": 'A snapshot stores captured inputs, eligible vectors, and completed results for one match run.',
    }
    documents = {}
    nav = "<ul>"+"".join(f'<li><a id="{view.slug}" href="{page_name(view.slug)}">{escape(view.title)}</a></li>' for view in VIEWS)+"</ul>"
    svg, style = overview_svg(width,height,groups,tiles,references,layout["routes"],link_for)
    body = template("overview.html", SVG=svg, TABLES=f"{len(tables)} tables",
                    FOREIGN_KEYS=f"{len(references)} foreign keys", NAVIGATION=nav, SCHEMA_LINK=source_link,
                    MIGRATIONS_LINK=migrations_link)
    documents["rsmx-er.html"] = page("Schema overview", asset("overview.css")+style, body, asset("viewer.js"))

    for view in VIEWS:
        members = [name for name in tables if owners[name] == view.slug]
        profile_badge = f"{profile_title} · {profile['dimensions']}d" if profile and view.slug == "embeddings" else None
        svg = detail_svg(view,tables,references,members,link_for,profile_badge)
        profile_card, profile_nav = "", ""
        if profile and view.slug == "embeddings":
            profile_card = template("profile.html", TITLE=profile_title, **{key.upper():escape(str(value)) for key,value in dict(profile).items()})
            profile_nav = '<a href="#default-profile">Default profile</a>'
        index_help = '<p>Select an IDX badge to see the table’s explicitly declared indexes.</p>' if any(tables[name].indexes for name in members) else ""
        body = f"""
  <header class="page-header">
    <div class="spoke-header"><a href="rsmx-er.html">← Schema overview</a><a href="{source_link}"><code>schema.sql</code></a></div>
    <h1 id="detail-heading">{escape(view.title)}</h1>
    <p class="detail-subtitle">{escape(view.description)}</p>
  </header>
  <nav class="context-links" aria-label="On this page"><a href="#{view.slug}">Diagram</a>{profile_nav}<a href="#key-index">Key reference</a></nav>
  <section class="panel" id="{view.slug}" aria-labelledby="detail-heading">
  {svg}
  {profile_card}
  </section>
  <section class="key-index" id="key-index" aria-labelledby="key-index-heading">
    <div class="section-heading">
      <h2 id="key-index-heading">Key reference</h2>
      <p>Each relationship reads from child to parent. The left count is children per parent. The right count is parents per child.</p>
      {index_help}
    </div>
    {''.join(article(tables[name],references,view.slug,link_for,notes.get(name,"")) for name in members)}
  </section>
  <footer><a href="rsmx-er.html">← Schema overview</a></footer>"""
        documents[page_name(view.slug)] = page(view.title, asset("detail.css"), body)
    counts = len(tables), len(references), sum(len(table.indexes) for table in tables.values())
    return documents, counts


def generate(database, output):
    documents, counts = _render(database, output)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as workspace:
        for name, html in documents.items():
            (Path(workspace)/name).write_text(html, encoding="utf-8", newline="\n")
        for name in documents:
            (Path(workspace)/name).replace(output/name)
    return counts


def _check(database, output):
    documents, _ = _render(database, output)
    current = True
    for name, html in documents.items():
        path = output / name
        try:
            existing = path.read_bytes()
        except FileNotFoundError:
            print(f"Missing: {path}")
            current = False
            continue
        if existing != html.encode("utf-8"):
            print(f"Stale: {path}")
            current = False
    if current:
        print(f"All {len(documents)} ER diagram files are up to date in {output}.")
    return 0 if current else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=workspace_database(), help="migrated SQLite database (opened read-only)")
    parser.add_argument("--output-dir", type=Path, default=DIAGRAMS_DIR, help="directory for the nine generated HTML files")
    parser.add_argument("--check", action="store_true", help="report stale or missing diagrams without writing them")
    args = parser.parse_args()
    try:
        if args.check:
            return _check(args.database, args.output_dir)
        tables, fks, indexes = generate(args.database, args.output_dir)
    except (OSError, sqlite3.Error, ValueError) as error:
        action = "check" if args.check else "generate"
        parser.exit(1, f"Could not {action} ER diagrams: {error}\n")
    print(f"Generated nine ER pages in {args.output_dir} with {tables} tables, {fks} foreign keys, and {indexes} indexes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
