"""Column-level views for the eight rsmx schema topics."""

from collections import defaultdict
from dataclasses import dataclass
from html import escape
from itertools import combinations


if __package__:
    from .er_schema import anchor
else:
    from er_schema import anchor


@dataclass(frozen=True)
class View:
    slug: str
    title: str
    description: str
    locations: dict
    edges: tuple
    focal: tuple = ()


VIEWS = (
    View("matches", "Criterion matching", "Match runs tie criterion outcomes to evidence and can store a snapshot for offline replay.", {
        "job_criteria": (40, 40), "match_runs": (40, 292), "criterion_matches": (456, 132),
        "criterion_match_evidence": (872, 132), "match_run_snapshots": (456, 360),
    }, (("criterion_matches", "job_criteria"), ("criterion_matches", "match_runs"),
        ("criterion_match_evidence", "criterion_matches"), ("match_run_snapshots", "match_runs")),
         ("criterion_match_evidence", "criterion_matches")),
    View("postings", "Job postings", "A saved posting has successive versions with extracted sections, criteria, and locations.", {
        "job_postings": (40, 292), "job_posting_versions": (456, 176), "job_sections": (40, 40),
        "job_criteria": (872, 40), "job_locations": (872, 292),
    }, (("job_posting_versions", "job_postings"), ("job_sections", "job_posting_versions"),
        ("job_criteria", "job_posting_versions"), ("job_locations", "job_posting_versions")),
         ("job_posting_versions", "job_postings")),
    View("ownership", "Ownership and sources", "Users own captured text and organizations. The migration ledger records installed schema versions.", {
        "users": (40, 152), "organizations": (456, 40), "source_documents": (456, 220),
        "organization_industries": (872, 40), "schema_migrations": (872, 220),
    }, (("organizations", "users"), ("source_documents", "users"), ("organization_industries", "organizations"))),
    View("experience", "Applicant history", "A position can carry expected duties and reported experience. A credential can name its issuer independently.", {
        "organizations": (40, 144), "positions": (456, 40), "credentials": (456, 276),
        "position_responsibilities": (872, 40), "experience_items": (872, 236),
    }, (("positions", "organizations"), ("credentials", "organizations"),
        ("position_responsibilities", "positions"), ("experience_items", "positions")),
         ("position_responsibilities", "positions")),
    View("skills", "Skill vocabulary", "Two junction tables attach the same skill vocabulary to job criteria and applicant evidence.", {
        "job_criteria": (40, 40), "experience_items": (40, 264), "job_criterion_skills": (456, 76),
        "experience_skills": (456, 300), "skills": (872, 176),
    }, (("job_criterion_skills", "job_criteria"), ("experience_skills", "experience_items"),
        ("job_criterion_skills", "skills"), ("experience_skills", "skills"))),
    View("resumes", "Résumé versions", "A version owns the ordered bullet and credential selections and can reference a reusable introduction.", {
        "resumes": (40, 48), "resume_intros": (40, 248), "resume_versions": (456, 144),
        "resume_version_bullets": (872, 60), "resume_version_credentials": (872, 268),
    }, (("resume_versions", "resumes"), ("resume_versions", "resume_intros"),
        ("resume_version_bullets", "resume_versions"), ("resume_version_credentials", "resume_versions")),
         ("resume_versions", "resumes")),
    View("bullet-sources", "Résumé bullet provenance", "Each source link joins one reusable résumé bullet to one experience item.", {
        "resume_bullets": (40, 76), "resume_bullet_sources": (456, 108), "experience_items": (872, 48),
    }, (("resume_bullet_sources", "resume_bullets"), ("resume_bullet_sources", "experience_items"))),
    View("embeddings", "Embedding storage", "Embedding inputs use a profile and a target. Queue jobs link to their owners and embedding targets.", {
        "embedding_profiles": (40, 76), "embedding_inputs": (456, 40), "embedding_vectors_768": (872, 76),
    }, (("embedding_inputs", "embedding_profiles"), ("embedding_vectors_768", "embedding_inputs")),
         ("embedding_vectors_768", "embedding_inputs")),
)

PREFERRED = {
    "job_posting_versions": ("job_posting_id", "source_document_id", "organization_id", "version_no", "title", "work_arrangement"),
    "job_criteria": ("job_posting_version_id", "credential_issuer_id", "kind", "priority", "content"),
    "positions": ("organization_id", "title", "start_date", "end_date"),
    "experience_items": ("position_id", "source_document_id", "kind", "content", "confirmed_at"),
    "credentials": ("issuer_organization_id", "source_document_id", "kind", "name", "expires_on"),
    "resume_versions": ("resume_id", "intro_id", "target_job_version_id", "version_no", "rendered_text"),
    "embedding_profiles": ("dimensions", "profile_key", "model_name", "model_revision", "recipe_revision"),
    "embedding_inputs": ("profile_id", "dimensions", "encoding_role", "target_kind", "target_id", "input_sha256"),
    "match_runs": ("user_id", "job_posting_version_id", "embedding_profile_id", "scoring_revision", "as_of_date"),
}
KEY_ROW_ORDER = {"criterion_matches": ("user_id", "criterion_id", "match_run_id")}
WIDTH, CARD, HEAD, ROW = 1192, 264, 36, 24


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    columns: tuple
    footer: str

    @property
    def rect(self):
        return self.x, self.y, self.x + CARD, self.y + HEAD + ROW * (len(self.columns) + bool(self.footer))

    def y_for(self, column):
        return self.y + HEAD + ROW * self.columns.index(column) + ROW // 2


def _rect(x, y, width, height, cls, extra=""):
    return f'<rect class="{cls}" x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}"{extra}/>'


def _text(x, y, value, cls, extra=""):
    return f'<text class="{cls}" x="{x:g}" y="{y:g}"{extra}>{escape(value)}</text>'


def _box(table, box, page, link_for, fk_cols, focal=False):
    x, y, right, bottom = box.rect
    band = "head-band focus-band" if focal else "head-band"
    heading = _rect(x+12, y+10, 40, 16, "type-tag", ' rx="2"')
    index_count = len(table.indexes)
    badge = str(index_count) + " IDX" if index_count and link_for(table.name, page).startswith("#") else "TABLE"
    heading += _text(x+32, y+21, badge, "tag-text", ' text-anchor="middle"')
    if badge != "TABLE":
        heading = f'<a class="node-link index-link" href="#indexes-{anchor(table.name)}" aria-label="{index_count} declared {"index" if index_count == 1 else "indexes"} for {escape(table.name)}">{heading}</a>'
    link = link_for(table.name, page)
    title_attr = ' textLength="188" lengthAdjust="spacingAndGlyphs"' if len(table.name) > 27 else ""
    pieces = [
        f'<g class="node" data-node="{escape(table.name)}"><title>{escape(table.name)}</title>',
        _rect(x, y, CARD, bottom-y, "node-bg", ' rx="6"'),
        f'<path class="{band}" d="M {x+1} {y+HEAD} V {y+6} Q {x+1} {y+1} {x+6} {y+1} H {right-6} Q {right-1} {y+1} {right-1} {y+6} V {y+HEAD} Z"/>',
        f'<path class="hairline" d="M {x} {y+HEAD} H {right}"/>', heading,
        f'<a class="node-link" href="{link}">{_text(x+62, y+23, table.name, "node-name", title_attr)}</a>',
    ]
    for i, name in enumerate(box.columns):
        row = y+HEAD+i*ROW
        col = table.columns[name]
        if i % 2:
            pieces.append(_rect(x+1, row, CARD-2, ROW, "alternate"))
        flags = " · ".join(flag for flag, enabled in (("PK", col.pk), ("FK", name in fk_cols), ("UQ", (name,) in table.uniques)) if enabled)
        available = 127 if flags else 174
        sizing = f' textLength="{available}" lengthAdjust="spacingAndGlyphs"' if len(name) * 6.7 > available else ""
        pieces.append(_text(x+12, row+16, name, "column-name", sizing))
        pieces.append(_text(right-12, row+16, col.type or "—", "sql-type", ' text-anchor="end"'))
        if flags:
            width = 18 + len(flags)*4.5
            pieces.append(_rect(right-68-width, row+5, width, 14, "key-chip", ' rx="2"'))
            pieces.append(_text(right-68-width/2, row+15, flags, "key-text", ' text-anchor="middle"'))
    if box.footer:
        profile_link = box.footer.startswith("Default ·")
        href = "#default-profile" if profile_link else link
        pieces.append(f'<a class="node-link" href="{href}">{_text(x+12, bottom-8, box.footer, "sql-type profile-link-label" if profile_link else "sql-type")}</a>')
    pieces.append("</g>")
    return "\n".join(pieces)


def _span(points):
    return tuple((min(a, c), min(b, d), max(a, c), max(b, d)) for (a,b),(c,d) in zip(points, points[1:]))


def _overlap(a, b, pad=0):
    return a[0] < b[2]+pad and a[2] > b[0]-pad and a[1] < b[3]+pad and a[3] > b[1]-pad


def _wire_conflict(first, second):
    x, y, right, bottom = first
    a, b, r, bot = second
    if x == right and a == r:
        return abs(x-a) < 12 and min(bottom,bot) > max(y,b)
    if y == bottom and b == bot:
        return abs(y-b) < 12 and min(right,r) > max(x,a)
    return _overlap(first, second)


def _routes(edges, boxes):
    fan = defaultdict(list)
    for edge in edges:
        side = 1 if boxes[edge.source].x < boxes[edge.target].x else -1
        col = edge.remote.index("id") if "id" in edge.remote else len(edge.remote)-1
        fan[edge.source, edge.local[col], side].append((edge, 0, boxes[edge.target].y))
        fan[edge.target, edge.remote[col], -side].append((edge, 1, boxes[edge.source].y))
    ports = defaultdict(dict)
    for (table, column, side), connections in fan.items():
        box = boxes[table]
        for i, (edge, end, _) in enumerate(sorted(connections, key=lambda item: item[2])):
            offset = (i - (len(connections)-1)/2) * 16
            ports[edge][end] = (box.x + (CARD if side == 1 else 0), box.y_for(column)+int(offset))

    options = {}
    for edge, points in ports.items():
        start, end = points[0], points[1]
        left, right = sorted((start[0], end[0]))
        middle = sorted(range(left+44, right-43, 4), key=lambda x: abs(x-(left+right)/2))
        choices = [(start, end)] if start[1] == end[1] else [(start, (x,start[1]), (x,end[1]), end) for x in middle]
        options[edge] = [choice for choice in choices if not any(
            _overlap(segment, box.rect, 6) for segment in _span(choice)
            for name, box in boxes.items() if name not in (edge.source, edge.target)
        )]

    order = sorted(options, key=lambda edge: len(options[edge]))
    def place(i, paths, occupied):
        if i == len(order):
            return paths
        edge = order[i]
        for path in options[edge]:
            spans = _span(path)
            if not any(_wire_conflict(seg, other) for seg in spans for other in occupied):
                result = place(i+1, {**paths, edge: path}, occupied+spans)
                if result is not None:
                    return result
        return None

    return place(0, {}, ())


def _corner(a, b, radius):
    dx, dy = b[0]-a[0], b[1]-a[1]
    length = abs(dx)+abs(dy)
    return f"{a[0]+dx*radius/length:g} {a[1]+dy*radius/length:g}"


def _wire(points):
    commands = [f"M {points[0][0]:g} {points[0][1]:g}"]
    for a, b, c in zip(points, points[1:], points[2:]):
        radius = min(8, (abs(a[0]-b[0])+abs(a[1]-b[1]))/2, (abs(c[0]-b[0])+abs(c[1]-b[1]))/2)
        commands.append(f"L {_corner(b,a,radius)} Q {b[0]:g} {b[1]:g} {_corner(b,c,radius)}")
    return " ".join(commands+[f"L {points[-1][0]:g} {points[-1][1]:g}"])


def _end(x, y, side, value):
    a = x+side*4
    b = x+side*(17 if value == "0..*" else 14)
    stroke = f"M {a:g} {y-4:g} V {y+4:g}"
    if value == "0..*":
        stroke = f"M {a:g} {y-4:g} L {x+side*10:g} {y:g} L {a:g} {y+4:g}"
    end = f'<path class="end-mark" d="{stroke}"/>'
    if value == "1":
        return end + f'<path class="end-mark" d="M {b:g} {y-4:g} V {y+4:g}"/>'
    return end + f'<circle class="end-circle" cx="{b:g}" cy="{y:g}" r="3.3"/>'


def _lines(paths, boxes, focal):
    parts, labels = [], []
    blocked = [box.rect for box in boxes.values()]
    wires = [span for path in paths.values() for span in _span(path)]
    for edge, points in paths.items():
        status = " optional" if edge.parents == "0..1" else ""
        status += " focus-wire" if (edge.source, edge.target) == focal else ""
        side = 1 if points[0][0] < points[-1][0] else -1
        label = f'{edge.source} ({", ".join(edge.local)}) references {edge.target} ({", ".join(edge.remote)}). On delete {edge.action}.'
        parts.append(
            f'<g data-link="{edge.ident}"><title>{escape(label)}</title><path class="wire{status}" d="{_wire(points)}"/>'
            f'{_end(*points[0],side,edge.children)}{_end(*points[-1],-side,edge.parents)}</g>'
        )
        width = 13+len(edge.action)*4.9
        for x, y, right, bottom in sorted(_span(points), key=lambda item: item[2]-item[0]+item[3]-item[1], reverse=True):
            if y == bottom and right-x >= width+20:
                candidates = [(x+(right-x)*fraction, y+offset) for fraction in (.5,.33,.67) for offset in (-14,14)]
            elif x == right and bottom-y >= 24:
                candidates = [(x+side*(width/2+8), (y+bottom)/2) for side in (1,-1)]
            else:
                continue
            for a, b in candidates:
                mask = (a-width/2, b-6, a+width/2, b+6)
                if not any(_overlap(mask, other, 2) for other in [*blocked, *wires]):
                    blocked.append(mask)
                    labels.append(_rect(mask[0], mask[1], width, 12, "label-mask", ' rx="2"'))
                    labels.append(_text(a, b+3, edge.action, "action", ' text-anchor="middle"'))
                    break
            else:
                continue
            break
    return parts+labels


def _legend(y):
    parts = [f'<path class="hairline" d="M 40 {y-24} H 1152"/>']
    for x, label in [(40,"PK · Primary key"),(158,"FK · Foreign key"),(276,"UQ · Unique column"),
                     (827,"Dashed · Nullable FK"),(1001,"Action · On delete")]:
        parts.append(_text(x,y,label,"legend"))
    for x, value, label in [(418,"1","Exactly one"),(545,"0..1","Zero or one"),(676,"0..*","Zero or more")]:
        parts.extend([f'<path class="wire" d="M {x} {y-3} h 32"/>',_end(x,y-3,1,value),_text(x+41,y,label,"legend")])
    return parts


def _section(locations, selected, tables, refs, page, link_for, focal=(), compact=(), profile_title=None):
    boxes = {}
    bottom = defaultdict(int)
    for name, (x,y) in sorted(locations.items(), key=lambda item: item[1]):
        if name not in tables:
            continue
        table = tables[name]
        required = set(table.pk)
        for edge in selected:
            required.update(edge.local if edge.source == name else edge.remote if edge.target == name else ())
        priority = (*KEY_ROW_ORDER.get(name, table.pk), *PREFERRED.get(name, ()), *table.columns)
        ordered = tuple(dict.fromkeys(col for col in priority if col in table.columns))
        if name in compact:
            columns = tuple(col for col in ordered if col in required)
        else:
            # Contract keys keep their row even when the table has grown.
            size = max(len(required), 7 if len(ordered)>8 else 8)
            chosen = set(ordered[:size]) | required
            removable = [col for col in reversed(ordered) if col in chosen and col not in required]
            for col in removable[:max(0,len(chosen)-size)]:
                chosen.remove(col)
            columns = tuple(col for col in ordered if col in chosen)
        remainder = len(table.columns)-len(columns)
        footer = f"+ {remainder} more {'column' if remainder == 1 else 'columns'} · table details" if remainder else ""
        if name == "embedding_profiles" and profile_title:
            footer = f"Default · {profile_title}"
        y = max(y, bottom[x]+24)
        boxes[name] = Box(x,y,columns,footer)
        bottom[x] = boxes[name].rect[3]
    paths = _routes(selected, boxes)
    # A changed column layout can make a curated connection cross a card. Keep
    # the largest drawable subset here; the overview and key reference are exhaustive.
    if paths is None:
        for size in range(len(selected)-1, -1, -1):
            paths = next((path for edges in combinations(selected,size)
                          if (path := _routes(edges,boxes)) is not None), None)
            if paths is not None:
                break
    lines = _lines(paths, boxes, focal)
    drawings = lines + [_box(tables[name], box, page, link_for, refs[name], name == (focal[0] if focal else None))
                        for name, box in boxes.items()]
    return drawings, max(bottom.values(), default=40)


def detail_svg(view, tables, references, members, link_for, profile_title):
    locations = view.locations
    pairs = set(view.edges)
    fk_columns = defaultdict(set)
    for ref in references:
        fk_columns[ref.source].update(ref.local)

    def choices(keys, allowed):
        chosen = {}
        for ref in references:
            pair = ref.source, ref.target
            if pair in keys and all(name in allowed and name in tables for name in pair):
                chosen.setdefault(pair, ref)
        return tuple(chosen.values())

    drawings, bottom = _section(locations, choices(pairs, locations), tables, fk_columns,
                                view.slug, link_for, view.focal, profile_title=profile_title)
    included = set(locations)
    if view.slug == "embeddings" and "embedding_queue" in tables:
        queue_y = bottom+76
        target_order = ("users", "job_criteria", "resume_versions")
        targets = {ref.target for ref in references if ref.source == "embedding_queue" and ref.target != ref.source}
        ordered = [name for name in target_order if name in targets] + sorted(targets.difference(target_order))
        queue_locations = {name:(692,queue_y+120*i) for i,name in enumerate(ordered)}
        queue_locations["embedding_queue"] = (236,queue_y+max(0,60*(len(ordered)-1)-8))
        queue_keys = {("embedding_queue", name) for name in ordered}
        queue, new_bottom = _section(queue_locations, choices(queue_keys, queue_locations), tables,
                                     fk_columns, view.slug, link_for, compact=targets)
        drawings.extend([
            f'<path class="hairline" d="M 40 {bottom+24} H 1152"/>',
            _text(40,bottom+50,"Queue ownership","queue-caption"),
            _text(40,bottom+68,"The keys below identify the owner and the eligible embedding targets.","legend"),
            *queue,
        ])
        included.update(queue_locations)
        bottom = new_bottom
    extras = [name for name in members if name not in included]
    if extras:
        drawings.extend([
            f'<path class="hairline" d="M 40 {bottom+24} H 1152"/>',
            _text(40,bottom+50,"Additional tables","queue-caption"),
        ])
        locations = {name: (40+416*(i%3), bottom+68+264*(i//3)) for i,name in enumerate(extras)}
        cards, bottom = _section(locations, (), tables, fk_columns, view.slug, link_for)
        drawings.extend(cards)

    height = bottom+104
    svg_id = f"rsmx-schema-{view.slug}"
    return f"""<div class="diagram-container" tabindex="0" role="region" aria-label="{escape(view.title)} diagram">
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" style="min-width: {WIDTH}px"
         role="img" aria-labelledby="{svg_id}-title {svg_id}-desc">
      <title id="{svg_id}-title">{escape(view.title)}</title>
      <desc id="{svg_id}-desc">{escape(view.description)}</desc>
      {_rect(0,0,WIDTH,height,"canvas")}
      {chr(10).join([*drawings,*_legend(height-40)])}
    </svg>
  </div>"""
