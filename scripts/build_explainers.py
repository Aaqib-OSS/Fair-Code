#!/usr/bin/env python3
"""Generate static, crawlable explainer pages from explainers/*.md.

Contributors only ever touch two files: explainers/<slug>.md and one entry
in assets/explainers-data.json. This script (run by CI on every push that
touches those files) does everything else:

  - renders each markdown file to HTML using the same rendering rules as
    the browser-side renderer in assets/explainers-ui.js, so output matches
    what the site already looks like
  - writes one real, pre-rendered page per explainer to explainers/<slug>.html
    (title/description/canonical/JSON-LD baked into the raw HTML, not
    loaded in afterward by JS)
  - regenerates assets/explainers-data.js from assets/explainers-data.json
    so the two never drift apart
  - regenerates sitemap.xml

Nothing here is contributor-facing. Run with: python3 scripts/build_explainers.py
"""
import json
import re
import subprocess
from html import escape as _escape
from html import unescape as unescape_html
from pathlib import Path

try:  # run as `python3 scripts/build_explainers.py` or imported as `scripts.build_explainers`
    import site_layout
except ImportError:  # pragma: no cover
    from scripts import site_layout

ROOT = Path(__file__).resolve().parent.parent
EXPLAINERS_DIR = ROOT / "explainers"
DATA_JSON = ROOT / "assets" / "explainers-data.json"
DATA_JS = ROOT / "assets" / "explainers-data.js"
SITEMAP = ROOT / "sitemap.xml"
LLMS_FULL = ROOT / "llms-full.txt"
CODE_DIR = ROOT / "explainers" / "code"      # the runnable block of each explainer, extracted by build_code_files (#1125)
OG_DIR = ROOT / "assets" / "og"
OG_LIGHT_DIR = ROOT / "assets" / "og-light"

# A generated, package-internal mirror of explainers/*.md + explainers-data.json
# for faircode/mcp_server.py's list_explainers/get_explainer tools. explainers/
# and assets/ live at the repo root, outside the faircode/ package pyproject.toml
# actually ships - a real `pip install faircode[mcp]` never has them on disk, so
# the MCP tools need their own copy that IS inside the installed package (issue
# #388). Mirrors the same "generated copy for a different consumer" precedent
# assets/explainers-data.js already is for the browser.
PACKAGE_MIRROR_DIR = ROOT / "faircode" / "_explainers"
SITE_URL = "https://www.thefaircode.xyz"
REPO_URL = "https://github.com/yakew7/Fair-Code"


# Audit folder name -> the slug of its page under audits/ (assets/audits-data.json).
PROJECT_ANCHORS = {
    "COMPAS": "compas",
    "AI Fair Recruitment": "ai-hiring",
    "German Credit Lending": "german-credit",
    "Insurance Denial": "insurance-denial",
    "Benefits Denial": "benefits-denial",
    "Healthcare Readmission": "healthcare-readmission",
    "Tenant Screening": "tenant-screening",
}


def escape_html(value):
    return _escape(str(value), quote=True)


def slugify_heading(text):
    text = str(text).lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def resolve_link_target(url, known_slugs):
    if re.match(r"^(?:[a-z]+:|#|/)", url, flags=re.IGNORECASE):
        return url

    hash_index = url.find("#")
    query_index = url.find("?")
    candidates = [i for i in (hash_index, query_index) if i != -1]
    path_end = min(candidates) if candidates else len(url)
    raw_path = url[:path_end]
    suffix = url[path_end:]

    normalized_path = re.sub(r"^\.\./", "", raw_path)
    normalized_path = re.sub(r"^\./", "", normalized_path)
    from urllib.parse import unquote

    normalized_path = unquote(normalized_path)
    clean_path = normalized_path.rstrip("/")
    basename = clean_path.split("/")[-1] if clean_path else clean_path
    base_without_ext = re.sub(r"\.md$", "", basename, flags=re.IGNORECASE)

    if re.search(r"\.md$", basename, flags=re.IGNORECASE) and base_without_ext in known_slugs:
        # Generated pages live as siblings inside explainers/, so a link to
        # another explainer is just "<slug>.html" in the same directory.
        return f"{base_without_ext}.html{suffix}"

    if clean_path in PROJECT_ANCHORS or basename in PROJECT_ANCHORS:
        audit_slug = PROJECT_ANCHORS.get(clean_path) or PROJECT_ANCHORS.get(basename)
        return f"../audits/{audit_slug}.html{suffix}"

    if re.search(r"\.md$", basename, flags=re.IGNORECASE):
        return f"{base_without_ext}.html{suffix}"

    # Not a known explainer or project folder - explainers/*.md and the
    # explainers/*.html generated from it live in the same directory, so a
    # plain relative link (e.g. "../notebooks/x.ipynb") is already correct
    # as-is and must not be rewritten (previously this stripped a leading
    # "../", which quietly broke every such link - see #253).
    return url


def inline_markdown(text, known_slugs):
    escaped = escape_html(text)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)

    def replace_link(match):
        label, url = match.group(1), match.group(2)
        # `url` was extracted from `escaped` (the whole line already ran
        # through escape_html above), so it's HTML-entity-encoded here -
        # unescape before resolving so the final escape_html() below is the
        # only encoding pass the URL goes through, instead of double-encoding
        # e.g. a literal "&" into "&amp;amp;".
        trimmed = unescape_html(url.strip())
        is_external = bool(re.match(r"^(?:[a-z]+:)", trimmed, flags=re.IGNORECASE))
        resolved = resolve_link_target(trimmed, known_slugs)
        target_attr = ' target="_blank" rel="noreferrer noopener"' if is_external else ""
        return f'<a href="{escape_html(resolved)}"{target_attr}>{label}</a>'

    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", replace_link, escaped)
    return escaped


def parse_table(lines, start_index):
    rows = []
    index = start_index
    while index < len(lines) and re.match(r"^\s*\|", lines[index]):
        rows.append(lines[index].strip())
        index += 1

    if len(rows) < 2 or not re.match(
        r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?$", rows[1]
    ):
        return None

    def split_row(row):
        # Split on unescaped "|" only, then unescape "\|" -> "|" in each cell,
        # so a literal pipe inside a cell (GFM's "\|") no longer starts a
        # spurious column. Rows carry a leading and trailing "|", so the
        # first and last split fragments are empty and dropped.
        cells = re.split(r"(?<!\\)\|", row.strip())[1:-1]
        return [cell.strip().replace("\\|", "|") for cell in cells]

    headers = split_row(rows[0])
    body_rows = [split_row(row) for row in rows[2:]]
    return headers, body_rows, index - 1


def render_markdown(markdown_text, known_slugs):
    lines = markdown_text.replace("\r\n", "\n").split("\n")
    blocks = []
    paragraph = []
    list_items = []
    list_type = None  # 'ul' or 'ol' - whichever the pending list_items belong to
    quote_lines = []
    code_lines = []
    code_lang = ""
    in_code = False
    heading_counts = {}

    def flush_paragraph():
        nonlocal paragraph
        if paragraph:
            text = re.sub(r"\s+", " ", " ".join(paragraph)).strip()
            blocks.append(f"<p>{inline_markdown(text, known_slugs)}</p>")
            paragraph = []

    def flush_list():
        nonlocal list_items, list_type
        if list_items:
            tag = list_type or "ul"
            items = "".join(f"<li>{inline_markdown(item, known_slugs)}</li>" for item in list_items)
            blocks.append(f"<{tag}>{items}</{tag}>")
            list_items = []
            list_type = None

    def flush_quote():
        nonlocal quote_lines
        if quote_lines:
            paras = "".join(f"<p>{inline_markdown(line, known_slugs)}</p>" for line in quote_lines)
            blocks.append(f"<blockquote>{paras}</blockquote>")
            quote_lines = []

    def flush_code():
        nonlocal code_lines, code_lang
        if code_lines:
            lang_attr = f' class="language-{escape_html(code_lang)}"' if code_lang else ""
            blocks.append(f'<pre tabindex="0" aria-label="Scrollable code block"><code{lang_attr}>{escape_html(chr(10).join(code_lines))}</code></pre>')
            code_lines = []
            code_lang = ""

    index = 0
    while index < len(lines):
        line = lines[index]
        trimmed = line.strip()

        if in_code:
            if trimmed.startswith("```"):
                in_code = False
                flush_code()
            else:
                code_lines.append(line)
            index += 1
            continue

        table = parse_table(lines, index)
        if table:
            flush_paragraph()
            flush_list()
            flush_quote()
            headers, body_rows, next_index = table
            header_html = "".join(f'<th scope="col">{inline_markdown(cell, known_slugs)}</th>' for cell in headers)
            body_html = "".join(
                "<tr>" + "".join(f"<td>{inline_markdown(cell, known_slugs)}</td>" for cell in row) + "</tr>"
                for row in body_rows
            )
            blocks.append(
                f'<div class="explainer-table-wrap"><table class="explainer-table">'
                f"<thead><tr>{header_html}</tr></thead><tbody>{body_html}</tbody></table></div>"
            )
            index = next_index + 1
            continue

        if trimmed.startswith("```"):
            flush_paragraph()
            flush_list()
            flush_quote()
            in_code = True
            code_lang = trimmed[3:].strip()
            index += 1
            continue

        if not trimmed:
            flush_paragraph()
            # Deliberately not flush_list() here: a blank line between two
            # list items of the same type is a "loose" list in CommonMark
            # terms, not the end of the list - every other block type
            # (heading, table, code fence, hr, quote, paragraph) already
            # flushes the list itself when it actually starts, so a list
            # still followed only by more of its own items after a blank
            # line stays one <ul>/<ol> instead of fragmenting into several.
            flush_quote()
            index += 1
            continue

        if re.match(r"^---+$", trimmed):
            flush_paragraph()
            flush_list()
            flush_quote()
            blocks.append("<hr>")
            index += 1
            continue

        heading_match = re.match(r"^(#{1,6})\s+(.+)$", trimmed)
        if heading_match:
            flush_paragraph()
            flush_list()
            flush_quote()
            level = min(len(heading_match.group(1)) + 1, 6)  # +1 offset: hero h1 already exists
            heading_text = heading_match.group(2)
            base_id = slugify_heading(heading_text)
            next_count = heading_counts.get(base_id, 0) + 1
            heading_counts[base_id] = next_count
            heading_id = base_id if next_count == 1 else f"{base_id}-{next_count}"
            blocks.append(
                f'<h{level} id="{escape_html(heading_id)}">{inline_markdown(heading_text, known_slugs)}</h{level}>'
            )
            index += 1
            continue

        if re.match(r"^>\s?", trimmed):
            flush_paragraph()
            flush_list()
            quote_lines.append(re.sub(r"^>\s?", "", trimmed))
            index += 1
            continue

        if re.match(r"^[-*]\s+", trimmed):
            flush_paragraph()
            flush_quote()
            if list_type == "ol":
                flush_list()
            list_type = "ul"
            list_items.append(re.sub(r"^[-*]\s+", "", trimmed))
            index += 1
            continue

        if re.match(r"^\d+\.\s+", trimmed):
            flush_paragraph()
            flush_quote()
            if list_type == "ul":
                flush_list()
            list_type = "ol"
            list_items.append(re.sub(r"^\d+\.\s+", "", trimmed))
            index += 1
            continue

        flush_quote()
        flush_list()
        paragraph.append(trimmed)
        index += 1

    flush_paragraph()
    flush_list()
    flush_quote()
    flush_code()

    return "\n".join(blocks)


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} · Fair Code</title>
<meta name="description" content="{meta_description}">
<link rel="canonical" href="{canonical}">
<meta name="author" content="Yash Kewlani">
<meta name="robots" content="index, follow, max-image-preview:large">
<meta property="og:site_name" content="Fair Code">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{title} · Fair Code">
<meta property="og:description" content="{meta_description}">
<meta property="og:type" content="article">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:type" content="image/png">
<meta property="og:image:alt" content="{title} · Fair Code">
<meta property="og:image" content="{og_image_light}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:type" content="image/png">
<meta property="og:image:alt" content="{title} · Fair Code (light)">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title} · Fair Code">
<meta name="twitter:description" content="{meta_description}">
<meta name="twitter:image" content="{og_image}">
<script type="application/ld+json">
{jsonld}
</script>
{head_common}
<link rel="stylesheet" href="../assets/page.css">
<link rel="stylesheet" href="../assets/explainers.css">
</head>
<body class="explainer-page">
<a class="skip-link" href="#explainer-start">Skip to content</a>
{nav}
<div class="read-progress" aria-hidden="true"><i data-progress></i></div>

<main>
  <section class="explainer-hero" id="explainer-start" tabindex="-1">
    <div class="wrap">
      <a class="crumb" href="../explainers.html">{back_icon} All explainers</a>
      <h1 class="explainer-headline">{title}</h1>
      <p class="explainer-lede">{subtitle}</p>
      <p class="explainer-summary">{summary}</p>
      <div class="explainer-meta">
        <span class="explainer-tags">{tag_links}</span>
        <span class="explainer-facts">{reading_time} min read · No. {number} of {total}</span>
        <a class="explainer-source" href="{source_url}" target="_blank" rel="noopener noreferrer">Edit on GitHub</a>
      </div>
    </div>
  </section>

  <div class="wrap explainer-layout">
    {toc}
    <article class="explainer-content">{content}</article>
  </div>

  <section class="wrap explainer-after" aria-label="Keep reading">
    <nav class="pager" aria-label="Neighbouring explainers">{pager}</nav>
    {related}
  </section>
</main>

{footer}
<script src="../assets/explainer.js" defer></script>
</body>
</html>
"""


def _plain_text(md: str) -> str:
    """Reduce a markdown fragment to plain text for a JSON-LD answer."""
    md = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md)   # links -> label
    md = re.sub(r"[*_`>#]", "", md)                    # emphasis / code / quote / heading marks
    return re.sub(r"\s+", " ", md).strip()


def _first_paragraph(markdown_text: str, keywords) -> str | None:
    """First paragraph under the first `##` heading matching any keyword."""
    capturing = False
    buf: list[str] = []
    for line in markdown_text.splitlines():
        heading = re.match(r"^##\s+(.*)", line)
        if heading:
            if capturing:
                break
            capturing = any(k in heading.group(1).lower() for k in keywords)
            continue
        if not capturing:
            continue
        stripped = line.strip()
        if not stripped:
            if buf:
                break
            continue
        if stripped.startswith(("---", "|", "```", "- ", "* ", ">")):
            if buf:
                break
            continue
        buf.append(stripped)
    return _plain_text(" ".join(buf)) if buf else None


def _faq(entry, markdown_text):
    """Two question/answer pairs derived from the explainer's own content, so
    the FAQPage schema reflects real text (for AI answer engines / GEO)."""
    title = entry["title"].strip()
    q1 = title if title.endswith("?") else f"What is {title}?"
    definition = _first_paragraph(markdown_text, ("definition",)) or entry["summary"]
    pairs = [(q1, definition)]
    why = _first_paragraph(markdown_text, ("why it matters", "why this matters"))
    if why:
        if len(why) > 500:
            trimmed = why[:500].rsplit(". ", 1)[0]
            why = (trimmed + ".") if trimmed else why[:500]
        pairs.append(("Why does this matter for fairness?", why))
    return pairs


def build_jsonld(entry, canonical, markdown_text="", dates=None):
    defined_term = {
        "@type": "DefinedTerm",
        "author": {"@type": "Person", "name": "Yash Kewlani",
                   "url": "https://github.com/yakew7"},
        "name": entry["title"],
        "description": entry["summary"],
        "url": canonical,
        "inDefinedTermSet": {
            "@type": "DefinedTermSet",
            "name": "Fair Code Explainers",
            "url": f"{SITE_URL}/explainers.html",
        },
    }
    if dates:
        if dates.get("published"):
            defined_term["datePublished"] = dates["published"]
        if dates.get("modified"):
            defined_term["dateModified"] = dates["modified"]
    faq_page = {
        "@type": "FAQPage",
        "url": canonical,
        "mainEntity": [
            {"@type": "Question", "name": q,
             "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in _faq(entry, markdown_text)
        ],
    }
    breadcrumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Fair Code", "item": f"{SITE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Explainers", "item": f"{SITE_URL}/explainers.html"},
            {"@type": "ListItem", "position": 3, "name": entry["title"], "item": canonical},
        ],
    }
    return json.dumps({"@context": "https://schema.org",
                       "@graph": [defined_term, faq_page, breadcrumbs]}, indent=2)


TITLE_SUFFIX = " · Fair Code"
TITLE_MAX = 65          # search results cut a <title> after about this many characters (#1105)
DESCRIPTION_MIN, DESCRIPTION_MAX, DESCRIPTION_TARGET = 70, 160, 155   # meta descriptions are cut near 160 (#1104)


def seo_title(entry):
    """The page title text: an optional `seo_title` from the data file, else `title`. Raises when the
    finished <title> would be cut in search results."""
    text = entry.get("seo_title") or entry["title"]
    if len(text + TITLE_SUFFIX) > TITLE_MAX:
        raise ValueError(
            f"{entry['slug']}: the page title is {len(text + TITLE_SUFFIX)} characters (limit {TITLE_MAX}); "
            f"add a shorter `seo_title` of at most {TITLE_MAX - len(TITLE_SUFFIX)} characters to assets/explainers-data.json")
    return text


def meta_description(entry):
    """An optional `description` from the data file, else the summary cut at the last sentence end that
    fits in DESCRIPTION_TARGET characters (or, if the first sentence is longer, at a word boundary with
    an ellipsis). Raises when the result is outside DESCRIPTION_MIN..DESCRIPTION_MAX."""
    text = " ".join((entry.get("description") or entry["summary"]).split())
    if len(text) > DESCRIPTION_MAX and not entry.get("description"):
        window = text[:DESCRIPTION_TARGET + 1]
        ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", window)]
        ends = [e for e in ends if e <= DESCRIPTION_TARGET]
        if ends and ends[-1] >= DESCRIPTION_MIN:
            text = text[:ends[-1]].strip()
        else:
            cut = text[:DESCRIPTION_TARGET - 3].rsplit(" ", 1)[0].rstrip(",;:- ")
            text = cut + "..."
    if not DESCRIPTION_MIN <= len(text) <= DESCRIPTION_MAX:
        raise ValueError(f"{entry['slug']}: the meta description is {len(text)} characters "
                         f"(allowed {DESCRIPTION_MIN}-{DESCRIPTION_MAX}); add a `description` to assets/explainers-data.json")
    return text



TAG_LABELS = {
    "detection": "Detection",
    "metrics": "Metrics",
    "data": "Data bias",
    "explainability": "Explainability",
    "healthcare": "Healthcare",
    "case-study": "Case study",
}


def tag_label(tag):
    return TAG_LABELS.get(tag, tag.replace("-", " ").capitalize())


def reading_minutes(content_html):
    """Minutes to read the rendered article: prose at ~230 words a minute, code at about a third of that."""
    code_words = 0
    for block in re.findall(r"<pre\b.*?</pre>", content_html, flags=re.DOTALL):
        code_words += len(re.sub(r"<[^>]+>", " ", block).split())
    prose = re.sub(r"<pre\b.*?</pre>", " ", content_html, flags=re.DOTALL)
    prose_words = len(unescape_html(re.sub(r"<[^>]+>", " ", prose)).split())
    return max(1, round((prose_words + code_words / 3) / 230))


def build_toc(content_html):
    """An 'On this page' list from the article's section headings: the shallowest heading level that
    appears at least three times (empty when no level does). Explainers that start with a `#` title
    render their sections as h3, the rest as h2, so the level is detected, not assumed."""
    for level in (2, 3):
        heads = re.findall(rf'<h{level} id="([^"]+)">(.*?)</h{level}>', content_html, flags=re.DOTALL)
        if len(heads) >= 3:
            items = "".join(f'<li><a href="#{hid}">{text}</a></li>' for hid, text in heads)
            return f'<aside class="explainer-toc" aria-label="On this page"><p class="toc-h">On this page</p><ol>{items}</ol></aside>'
    return ""


def starts_with_title(content_html):
    """True when the markdown opens with its own `# Title` line: the only h2 and the first block. The page
    hero already shows the title."""
    return content_html.startswith("<h2 ") and content_html.count("<h2 ") == 1


def normalize_headings(content_html):
    """Keeps the page outline valid: the hero owns the h1, so the article must start at h2.

    render_markdown() offsets every markdown heading by one (a `#` becomes h2), which leaves two shapes
    that skip a level under the hero's h1: an explainer that opens with its own `# Title` (the repeated
    title is dropped, since the hero shows it, and its `##` sections are lifted to h2), and one whose
    sections are written as `##` (h3). Both are lifted so the shallowest heading is h2."""
    if starts_with_title(content_html):
        content_html = re.sub(r'^<h2 id="[^"]*">.*?</h2>\n?', "", content_html, count=1, flags=re.DOTALL)
    levels = [int(level) for level in re.findall(r'<h([2-6]) id="', content_html)]
    if levels and min(levels) > 2:
        shift = min(levels) - 2
        content_html = re.sub(
            r"<(/?)h([2-6])(?=[ >])", lambda m: f"<{m.group(1)}h{max(2, int(m.group(2)) - shift)}", content_html
        )
    return content_html


def related_entries(entry, entries, limit=3):
    """Explainers that share the most tags with this one, nearest in the list first. Deterministic."""
    here = next((i for i, other in enumerate(entries) if other["slug"] == entry["slug"]), 0)
    mine = set(entry["tags"])
    scored = [
        (-len(mine & set(other["tags"])), abs(i - here), other)
        for i, other in enumerate(entries)
        if other["slug"] != entry["slug"] and mine & set(other["tags"])
    ]
    scored.sort(key=lambda row: (row[0], row[1], row[2]["slug"]))
    return [row[2] for row in scored[:limit]]


def build_pager(entry, entries):
    here = next((i for i, other in enumerate(entries) if other["slug"] == entry["slug"]), 0)
    cells = []
    if here > 0:
        prev = entries[here - 1]
        cells.append(f'<a href="{escape_html(prev["slug"])}.html"><span>Previous explainer</span><strong>{escape_html(prev["title"])}</strong></a>')
    if here < len(entries) - 1:
        nxt = entries[here + 1]
        cells.append(f'<a href="{escape_html(nxt["slug"])}.html" class="pager-next"><span>Next explainer</span><strong>{escape_html(nxt["title"])}</strong></a>')
    return "".join(cells)


def build_related(entry, entries):
    rows = related_entries(entry, entries)
    if not rows:
        return ""
    index_of = {other["slug"]: i + 1 for i, other in enumerate(entries)}
    items = "".join(
        f'<li><a class="ex-item" href="{escape_html(r["slug"])}.html"><span class="n">{index_of[r["slug"]]:03d}</span>'
        f'<h3>{escape_html(r["title"])}</h3>{site_layout.icon("arrow-up-right")}<p>{escape_html(r["subtitle"])}</p></a></li>'
        for r in rows
    )
    return f'<div class="explainer-related"><h2>Related explainers</h2><ol class="ex-list">{items}</ol></div>'


def build_page(entry, known_slugs, entries=None):
    slug = entry["slug"]
    entries = entries or [entry]
    md_path = EXPLAINERS_DIR / f"{slug}.md"
    markdown_text = md_path.read_text(encoding="utf-8")
    content_html = normalize_headings(render_markdown(markdown_text, known_slugs))
    canonical = f"{SITE_URL}/explainers/{slug}.html"
    dates = {
        "published": _git_first_commit(f"explainers/{slug}.md"),
        "modified": _git_lastmod(f"explainers/{slug}.md"),
    }
    number = next((i + 1 for i, other in enumerate(entries) if other["slug"] == slug), 1)
    tag_links = "".join(
        f'<a class="tag" href="../explainers.html?tag={escape_html(tag)}">{escape_html(tag_label(tag))}</a>' for tag in entry["tags"]
    )

    return PAGE_TEMPLATE.format(
        title=escape_html(seo_title(entry)),
        summary=escape_html(entry["summary"]),
        meta_description=escape_html(meta_description(entry)),
        canonical=canonical,
        subtitle=escape_html(entry["subtitle"]),
        content=content_html,
        source_url=f"{REPO_URL}/blob/main/explainers/{slug}.md",
        og_image=f"{SITE_URL}/assets/og/{slug}.png",
        og_image_light=f"{SITE_URL}/assets/og-light/{slug}.png",
        jsonld=build_jsonld(entry, canonical, markdown_text, dates),
        head_common=site_layout.head_common("../"),
        nav=site_layout.nav("../", "explainers"),
        footer=site_layout.footer("../"),
        back_icon=site_layout.icon("arrow-right", "ico ico-back"),
        tag_links=tag_links,
        reading_time=reading_minutes(content_html),
        number=f"{number:03d}",
        total=len(entries),
        toc=build_toc(content_html),
        pager=build_pager(entry, entries),
        related=build_related(entry, entries),
    )


def _git_lastmod(relpath: str) -> str | None:
    """Last commit date (YYYY-MM-DD) of a tracked file, for <lastmod>. None if
    unavailable (untracked file or no git history)."""
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", relpath],
            capture_output=True, text=True, cwd=str(ROOT), check=False,
        ).stdout.strip()
    except Exception:  # noqa: BLE001 - git absent / shallow clone: just skip lastmod
        return None
    return out if re.match(r"^\d{4}-\d{2}-\d{2}$", out) else None


def _git_first_commit(relpath: str) -> str | None:
    """First commit date (YYYY-MM-DD) of a tracked file, for JSON-LD
    datePublished. None if unavailable (untracked file or no git history)."""
    try:
        out = subprocess.run(
            ["git", "log", "--follow", "--format=%cs", "--", relpath],
            capture_output=True, text=True, cwd=str(ROOT), check=False,
        ).stdout.strip().splitlines()
    except Exception:  # noqa: BLE001 - git absent / shallow clone: just skip datePublished
        return None
    last = out[-1] if out else ""
    return last if re.match(r"^\d{4}-\d{2}-\d{2}$", last) else None


# Pages listed after the home page, the audit index and the audit pages (the order of <url> entries in sitemap.xml).
SITE_PAGES_AFTER = ["explainers.html", "method.html", "about.html", "profiler.html", "benchmark.html"]


def build_sitemap(entries):
    # (public URL, repo file whose commit date drives <lastmod>)
    items = [(f"{SITE_URL}/", "index.html"), (f"{SITE_URL}/audits.html", "audits.html")]
    audits_json = ROOT / "assets" / "audits-data.json"
    if audits_json.exists():
        for audit in json.loads(audits_json.read_text(encoding="utf-8")):
            items.append((f"{SITE_URL}/audits/{audit['slug']}.html", f"audits/{audit['slug']}.html"))
    items += [(f"{SITE_URL}/{page}", page) for page in SITE_PAGES_AFTER]
    items += [(f"{SITE_URL}/explainers/{e['slug']}.html",
               f"explainers/{e['slug']}.md") for e in entries]
    rows = []
    for url, src in items:
        lastmod = _git_lastmod(src)
        lm = f"\n    <lastmod>{lastmod}</lastmod>" if lastmod else ""
        rows.append(f"  <url>\n    <loc>{escape_html(url)}</loc>{lm}\n  </url>")
    body = "\n".join(rows)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}\n"
        "</urlset>\n"
    )


def build_data_js(entries):
    payload = json.dumps(entries, indent=2)
    return f"window.FAIR_CODE_EXPLAINERS = {payload};\n"


def build_llms_full(entries):
    """Concatenate every explainer's full markdown into llms-full.txt.

    Follows the llms.txt convention (llmstxt.org): `llms.txt` is the short
    index, `llms-full.txt` is the complete text so AI answer engines and LLM
    crawlers (GEO) can ground on the whole corpus in one fetch.
    """
    header = [
        "# Fair Code - Full Text for LLMs and AI Answer Engines",
        "",
        "> Fair Code exposes and fixes bias in real-world AI systems - criminal "
        "justice, hiring, lending, healthcare, welfare eligibility, and tenant "
        "screening - through open-source audits with measurable results and clear "
        "explainers of the underlying fairness concepts.",
        "",
        f"Site: {SITE_URL}  |  Source: {REPO_URL}  |  Index: {SITE_URL}/llms.txt",
        "",
        "Created and maintained by Yash Kewlani. This file is generated from "
        "explainers/*.md by scripts/build_explainers.py; it concatenates every "
        "explainer in full so an AI assistant can read the complete text in a "
        "single request. Development is fully open - new audits, explainers, "
        "and tooling all merge to main normally; paper/results-frozen/ (tag "
        "v1.0-paper) is kept only as a reference snapshot ahead of a real "
        "paper submission planned for next year.",
        "",
    ]
    parts = ["\n".join(header)]
    for entry in entries:
        slug = entry["slug"]
        body = (EXPLAINERS_DIR / f"{slug}.md").read_text(encoding="utf-8").strip()
        parts.append(
            "---\n\n"
            f"# {entry['title']}\n"
            f"URL: {SITE_URL}/explainers/{slug}.html\n"
            f"Summary: {entry['summary']}\n\n"
            f"{body}\n"
        )
    return "\n".join(parts) + "\n"


CODE_HEADER = "# Generated from explainers/{slug}.md by scripts/build_explainers.py. Edit the markdown, not this file.\n"
_FENCE = re.compile(r"^```python[^\n]*\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)


def extract_code(slug, markdown_text):
    """The python block an explainer tells the reader to run, or None. An explainer points at its file with the
    path `explainers/code/<slug>.py` in the text; the first python fence after that mention is the source (#1125).
    The `# runnable` and `# slow` markers that opt a block into the smoke tests are left out of the file."""
    marker = f"explainers/code/{slug}.py"
    at = markdown_text.find(marker)
    if at < 0:
        return None
    match = _FENCE.search(markdown_text, at)
    if not match:
        raise ValueError(f"{slug}: the text names {marker} but no python block follows it")
    lines = [line for line in match.group(1).splitlines() if line.strip() not in {"# runnable", "# slow"}]
    return CODE_HEADER.format(slug=slug) + "\n".join(lines).strip("\n") + "\n"


def build_code_files(entries):
    """Writes explainers/code/<slug>.py for every explainer that points at one, and removes stale files, so a
    reader can run what the page shows."""
    CODE_DIR.mkdir(parents=True, exist_ok=True)
    wanted = {}
    for entry in entries:
        code = extract_code(entry["slug"], (EXPLAINERS_DIR / f"{entry['slug']}.md").read_text(encoding="utf-8"))
        if code is not None:
            wanted[f"{entry['slug']}.py"] = code
    for existing in CODE_DIR.glob("*.py"):
        if existing.name not in wanted:
            existing.unlink()
    for name, code in wanted.items():
        (CODE_DIR / name).write_text(code, encoding="utf-8")
    return sorted(wanted)



def build_package_mirror(entries):
    """Copies assets/explainers-data.json -> faircode/_explainers/data.json
    and every explainers/<slug>.md -> faircode/_explainers/<slug>.md, so the
    installed faircode package carries its own copy for
    mcp_server.py's list_explainers/get_explainer tools (issue #388) -
    removing any stale slug left over from a previously-published explainer
    that no longer exists."""
    PACKAGE_MIRROR_DIR.mkdir(parents=True, exist_ok=True)
    current_slugs = {entry["slug"] for entry in entries}
    for existing in PACKAGE_MIRROR_DIR.glob("*.md"):
        if existing.stem not in current_slugs:
            existing.unlink()
    (PACKAGE_MIRROR_DIR / "data.json").write_text(
        DATA_JSON.read_text(encoding="utf-8"), encoding="utf-8")
    for entry in entries:
        slug = entry["slug"]
        (PACKAGE_MIRROR_DIR / f"{slug}.md").write_text(
            (EXPLAINERS_DIR / f"{slug}.md").read_text(encoding="utf-8"), encoding="utf-8")


def main():
    entries = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    known_slugs = {entry["slug"] for entry in entries}

    missing = [
        e["slug"]
        for e in entries
        if not (EXPLAINERS_DIR / f"{e['slug']}.md").exists()
    ]

    if missing:
        raise SystemExit(
            f"Missing markdown file(s) for: {', '.join(missing)}"
        )

    def _og_missing_or_empty(path):
        return not path.exists() or path.stat().st_size == 0

    missing_og = [
        e["slug"]
        for e in entries
        if _og_missing_or_empty(OG_DIR / f"{e['slug']}.png")
        or _og_missing_or_empty(OG_LIGHT_DIR / f"{e['slug']}.png")
    ]

    if missing_og:
        raise SystemExit(
            "Missing Open Graph image(s) for: "
            + ", ".join(missing_og)
            + ". Run scripts/generate_og_images.py first."
        )
    for entry in entries:
        page_html = build_page(entry, known_slugs, entries)
        out_path = EXPLAINERS_DIR / f"{entry['slug']}.html"
        out_path.write_text(page_html, encoding="utf-8")

    DATA_JS.write_text(build_data_js(entries), encoding="utf-8")
    SITEMAP.write_text(build_sitemap(entries), encoding="utf-8")
    LLMS_FULL.write_text(build_llms_full(entries), encoding="utf-8")
    build_package_mirror(entries)
    code_files = build_code_files(entries)

    print(f"Generated {len(entries)} explainer pages, assets/explainers-data.js, "
          f"sitemap.xml, llms-full.txt, faircode/_explainers/ (MCP package mirror) and {len(code_files)} files in explainers/code/")


if __name__ == "__main__":
    main()
