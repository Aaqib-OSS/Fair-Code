#!/usr/bin/env python3
"""Build the Fair Code site shell and every data-driven section of it.

What contributors touch to add an explainer is still only two things:
explainers/<slug>.md and one entry in assets/explainers-data.json. This script
(and scripts/build_explainers.py) derive everything else from them:

  - splices the shared head / nav / footer (scripts/site_layout.py) into the
    hand-authored pages between `<!--site:nav-->...<!--/site:nav-->` markers
  - fills the data-driven regions of those pages: the explainer count, the
    homepage explainer list and tag chips, the full explainer library index
  - builds the audit ledger, the strategy ladder and the benchmark matrix from
    assets/audits-data.json and results/summary.csv (so the numbers can never
    drift from the committed results)
  - writes audits.html and audits/<slug>.html in full from assets/audits-data.json

Run with:  python3 scripts/build_site.py          (write)
           python3 scripts/build_site.py --check  (exit 1 if anything is stale)
"""
from __future__ import annotations

import csv
import json
import re
import sys
from html import escape
from pathlib import Path

try:  # run as `python3 scripts/build_site.py` or imported as `scripts.build_site`
    from site_layout import REPO_URL, SITE_URL, footer, head_common, icon, nav
except ImportError:  # pragma: no cover
    from scripts.site_layout import REPO_URL, SITE_URL, footer, head_common, icon, nav

ROOT = Path(__file__).resolve().parent.parent
EXPLAINERS_JSON = ROOT / "assets" / "explainers-data.json"
AUDITS_JSON = ROOT / "assets" / "audits-data.json"
RESULTS_SUMMARY = ROOT / "results" / "summary.csv"

HAND_PAGES = ["index.html", "explainers.html", "method.html", "about.html", "profiler.html", "benchmark.html"]

TAG_LABELS = {
    "detection": "Detection",
    "metrics": "Metrics",
    "data": "Data bias",
    "explainability": "Explainability",
    "healthcare": "Healthcare",
    "case-study": "Case study",
}


def tag_label(tag: str) -> str:
    return TAG_LABELS.get(tag, tag.replace("-", " ").capitalize())


def e(value) -> str:
    return escape(str(value), quote=True)


def load_entries() -> list[dict]:
    return json.loads(EXPLAINERS_JSON.read_text(encoding="utf-8"))


def load_audits() -> list[dict]:
    return json.loads(AUDITS_JSON.read_text(encoding="utf-8"))


# ── benchmark data (results/summary.csv, the current results) ──────────────

# audit key in results/ -> the audits-data.json slug and the attribute the audit page leads with
AUDIT_KEYS = {
    "compas": ("compas", "race"),
    "ai_fair_recruitment": ("ai-hiring", "gender"),
    "german_credit_lending": ("german-credit", "age"),
    "insurance_denial": ("insurance-denial", "age"),
    "benefits_denial": ("benefits-denial", "sex"),
    "healthcare_readmission": ("healthcare-readmission", "age"),
    "tenant_screening": ("tenant-screening", "race"),
}
STRATEGIES = [
    ("baseline", "As trained"),
    ("unawareness", "Drop protected"),
    ("unawareness_proxy_removal", "Drop + proxies"),
    ("in_processing", "In-processing"),
    ("post_processing", "Post-processing"),
]


def load_dp_gaps(path: Path | None = None) -> dict[tuple[str, str, str], tuple[float, int, int]]:
    """(audit, strategy, attribute) -> (|demographic parity difference| in points, models significant, models)."""
    out = {}
    with (path or RESULTS_SUMMARY).open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["metric"] != "demographic_parity_diff":
                continue
            out[(row["audit"], row["strategy"], row["protected_attribute"])] = (
                abs(float(row["mean_value"])) * 100,
                int(row["n_models_significant"]),
                int(row["n_models"]),
            )
    return out


def fmt_pts(value: float) -> str:
    return f"{value:.1f}" if value < 10 else f"{value:.0f}"


# ── fragments ──────────────────────────────────────────────────────────────

def fragment_ledger(audits: list[dict]) -> str:
    rows = []
    for i, a in enumerate(audits):
        after_w = max(a["gapAfter"] / a["gapBefore"] * 100, 1.5)
        rows.append(
            f'<li><a class="ledger-row" href="audits/{a["slug"]}.html" data-reveal style="--d:{i * 50}ms">'
            f'<span class="ledger-name"><strong>{e(a["name"])}</strong><small>{e(a["domain"])} &middot; {e(a["attribute"].lower())}</small></span>'
            f'<span class="ledger-bars" aria-hidden="true"><i class="lb lb--before" style="--w:100"></i><i class="lb lb--after" style="--w:{after_w:.1f}"></i></span>'
            f'<span class="ledger-nums"><s>{a["gapBefore"]:.2f}%</s><b>{a["gapAfter"]:.2f}%</b><em>&minus;{a["reductionPct"]:g}%</em></span>'
            f'{icon("arrow-up-right", "ico ledger-go")}'
            f'<span class="sr-only">Gap fell from {a["gapBefore"]:.2f}% to {a["gapAfter"]:.2f}%, a {a["reductionPct"]:g}% reduction.</span>'
            f"</a></li>"
        )
    return "\n".join(rows)


def ladder_options(gaps: dict | None = None) -> list[dict]:
    gaps = gaps if gaps is not None else load_dp_gaps()
    spec = {
        "baseline": ("As trained", "Every column visible, race included.", ""),
        "unawareness": ("Drop the protected attribute", "Remove Ethnic_Code_Text and retrain.", "race"),
        "unawareness_proxy_removal": ("Drop it and its proxy", "Also remove CustodyStatus, a proxy for race.", "race proxy"),
        "in_processing": ("Constrain the training", "Fairlearn ExponentiatedGradient, demographic parity constraint.", ""),
        "post_processing": ("Adjust the thresholds", "Fairlearn ThresholdOptimizer, one threshold per group.", ""),
    }
    out = []
    for key, _label in STRATEGIES:
        gap, sig, models = gaps[("compas", key, "race")]
        name, how, cols = spec[key]
        sig_text = (f"The gap is statistically significant in {sig} of {models} model families."
                    if sig else f"Not statistically significant in any of the {models} model families.")
        readouts = {
            "baseline": f"<strong>{gap:.1f} points.</strong> With every column visible the model flags the two groups at wildly different rates. {sig_text}",
            "unawareness": f"<strong>{gap:.1f} points.</strong> Removing the race column takes out most of the gap, not all of it: other columns still correlate with race. {sig_text}",
            "unawareness_proxy_removal": f"<strong>{gap:.1f} points.</strong> Removing CustodyStatus as well trims a little more. A gap this size is the residue that remains when the data itself encodes the disparity. {sig_text}",
            "in_processing": f"<strong>{gap:.1f} points.</strong> The model trains under a demographic parity constraint, so every column stays visible. It optimises the metric being reported, so read this beside the accuracy cost in the benchmark dashboard. {sig_text}",
            "post_processing": f"<strong>{gap:.1f} points.</strong> The trained model is left alone and decision thresholds are tuned per group. Like the constraint, it targets the reported metric. {sig_text}",
        }
        out.append(dict(key=key, name=name, how=how, cols=cols, gap=gap, readout=readouts[key]))
    return out


def fragment_ladder(gaps: dict | None = None) -> str:
    rows = []
    for o in ladder_options(gaps):
        rows.append(
            f'<li><button class="ladder-opt" type="button" role="radio" aria-checked="false" tabindex="-1" '
            f'data-gap="{o["gap"]:.2f}" data-cols="{o["cols"]}" data-readout="{e(o["readout"])}">'
            f'<span class="ladder-name">{e(o["name"])}</span><span class="ladder-how">{e(o["how"])}</span>'
            f'<span class="ladder-gap">{o["gap"]:.1f}</span></button></li>'
        )
    return "\n".join(rows)


def fragment_matrix(gaps: dict | None = None) -> str:
    gaps = gaps if gaps is not None else load_dp_gaps()
    audits = {a["slug"]: a for a in load_audits()}
    head = "".join(f'<th scope="col">{e(label)}</th>' for _k, label in STRATEGIES)
    body = []
    for n, (audit_key, (slug, attr)) in enumerate(AUDIT_KEYS.items()):
        cells = []
        for m, (strategy, _label) in enumerate(STRATEGIES):
            gap = gaps[(audit_key, strategy, attr)][0]
            t = min(1.0, (gap / 20.0) ** 0.6)
            dark = " is-dark" if t > 0.55 else ""
            cells.append(f'<td class="num{dark}" style="--t:{t:.2f};--d:{n * 60 + m * 30}ms">{fmt_pts(gap)}</td>')
        body.append(f'<tr><th scope="row">{e(audits[slug]["name"])}</th>{"".join(cells)}</tr>')
    return (
        '<table class="mx" data-observe><caption class="sr-only">Demographic parity gap in percentage points, by audit and mitigation strategy. Darker means a larger gap.</caption>'
        f'<thead><tr><td></td>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'
        '<p class="mx-key"><span>0 pts</span><i></i><span>20+ pts</span></p>'
    )


def fragment_home_explainers(entries: list[dict], limit: int = 8) -> str:
    rows = []
    total = len(entries)
    for offset, entry in enumerate(reversed(entries[-limit:])):
        n = total - offset
        rows.append(
            f'<li><a class="ex-item" href="explainers/{e(entry["slug"])}.html">'
            f'<span class="n">{n:03d}</span><h3>{e(entry["title"])}</h3>{icon("arrow-up-right")}'
            f'<p>{e(entry["subtitle"])}</p></a></li>'
        )
    return "\n".join(rows)


def tag_counts(entries: list[dict]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for entry in entries:
        for tag in entry["tags"]:
            counts[tag] = counts.get(tag, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def fragment_tag_chips(entries: list[dict]) -> str:
    return "\n".join(
        f'<a class="chip" href="explainers.html?tag={e(tag)}">{e(tag_label(tag))} <span class="ct">{count}</span></a>'
        for tag, count in tag_counts(entries)
    )


def fragment_library_chips(entries: list[dict]) -> str:
    chips = [f'<button class="chip" type="button" data-filter="all" aria-pressed="true">All <span class="ct">{len(entries)}</span></button>']
    chips += [
        f'<button class="chip" type="button" data-filter="{e(tag)}" aria-pressed="false">{e(tag_label(tag))} <span class="ct">{count}</span></button>'
        for tag, count in tag_counts(entries)
    ]
    return "\n".join(chips)


def fragment_library_index(entries: list[dict]) -> str:
    rows = []
    for index, entry in enumerate(entries):
        n = index + 1
        tags = " ".join(entry["tags"])
        text = " ".join([entry["title"], entry["subtitle"], entry["summary"], tags]).lower()
        tag_html = "".join(f'<span class="tag">{e(t)}</span>' for t in entry["tags"])
        rows.append(
            f'<li class="lib-item" data-item data-tags="{e(tags)}" data-n="{n}" data-title="{e(entry["title"].lower())}" data-text="{e(text)}">'
            f'<a href="explainers/{e(entry["slug"])}.html"><span class="n">{n:03d}</span>'
            f'<span class="lib-main"><strong>{e(entry["title"])}</strong><span class="sub">{e(entry["subtitle"])}</span></span>'
            f'<span class="lib-tags">{tag_html}</span>{icon("arrow-up-right")}</a></li>'
        )
    return "\n".join(rows)


# ── marker splicing ────────────────────────────────────────────────────────

def splice(html: str, name: str, content: str, inline: bool = False) -> str:
    pattern = re.compile(rf"(<!--site:{re.escape(name)}-->)(.*?)(<!--/site:{re.escape(name)}-->)", re.S)
    if not pattern.search(html):
        return html
    glue = "" if inline else "\n"
    return pattern.sub(lambda m: f"{m.group(1)}{glue}{content}{glue}{m.group(3)}", html, count=1)


def sync_hand_page(html: str, entries: list[dict], gaps: dict | None, audits: list[dict]) -> str:
    page = re.search(r'<body[^>]*data-page="([^"]+)"', html)
    active = page.group(1) if page else ""
    html = splice(html, "head", head_common(""))
    html = splice(html, "nav", nav("", active))
    html = splice(html, "footer", footer(""))
    html = splice(html, "explainer-count", str(len(entries)), inline=True)
    if "<!--site:ledger-->" in html:
        html = splice(html, "ledger", fragment_ledger(audits))
    if "<!--site:ladder-->" in html:
        html = splice(html, "ladder", fragment_ladder(gaps))
    if "<!--site:matrix-->" in html:
        html = splice(html, "matrix", fragment_matrix(gaps))
    html = splice(html, "home-explainers", fragment_home_explainers(entries))
    html = splice(html, "tag-chips", fragment_tag_chips(entries))
    html = splice(html, "library-chips", fragment_library_chips(entries))
    html = splice(html, "library-index", fragment_library_index(entries))
    return html


# ── audit pages ────────────────────────────────────────────────────────────

def _page_head(title: str, description: str, canonical_path: str, prefix: str, jsonld: list[dict], extra_css: list[str]) -> str:
    canonical = f"{SITE_URL}/{canonical_path}"
    ld = "\n".join(
        f'<script type="application/ld+json">\n{json.dumps(block, indent=2, ensure_ascii=False)}\n</script>' for block in jsonld
    )
    css = "\n".join(f'<link rel="stylesheet" href="{prefix}assets/{name}">' for name in extra_css)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta name="author" content="Yash Kewlani">
<meta name="robots" content="index, follow, max-image-preview:large">
<link rel="canonical" href="{canonical}">
<meta property="og:site_name" content="Fair Code">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{SITE_URL}/assets/og/home.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(description)}">
<meta name="twitter:image" content="{SITE_URL}/assets/og/home.png">
{ld}
<!--site:head-->
{head_common(prefix)}
<!--/site:head-->
{css}
</head>"""


def _breadcrumbs(items: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": url} for i, (name, url) in enumerate(items)
        ],
    }


def _dataset_ld(a: dict) -> dict:
    d = a["dataset"]
    return {
        "@type": "Dataset",
        "name": d["name"],
        "description": d["description"],
        "url": f"{SITE_URL}/audits/{a['slug']}.html",
        "creator": {"@type": "Organization", "name": "Fair Code", "url": f"{SITE_URL}/"},
        "license": "https://opensource.org/licenses/MIT",
        "isAccessibleForFree": True,
        "measurementTechnique": d["measurementTechnique"],
        "variableMeasured": d["variableMeasured"],
        "distribution": {
            "@type": "DataDownload",
            "encodingFormat": "text/csv",
            "contentUrl": f"{REPO_URL}/tree/main/{a['folder'].replace(' ', '%20')}",
        },
    }


def _terminal(t: dict) -> str:
    lines = "".join(f'<span class="tl tl-{e(l["k"])}">{e(l["text"])}</span>\n' for l in t["lines"])
    file = t["label"].split(" - ")[0]
    role = t["label"].split(" - ")[1] if " - " in t["label"] else ""
    return (
        f'<figure class="term theme-dark" data-reveal><figcaption><code>{e(file)}</code><span>{e(role.lower())}</span></figcaption>'
        f'<pre data-no-copy tabindex="0" aria-label="Script output"><code>{lines}</code></pre></figure>'
    )


def _gap_card(a: dict, state: str, scale: float) -> str:
    g1, g2 = a["groups"]
    before = state == "before"
    r1, r2 = (g1["before"], g2["before"]) if before else (g1["after"], g2["after"])
    gap = a["gapBefore"] if before else a["gapAfter"]
    title = "As trained" if before else "After removing protected attributes and proxies"
    cls = "gap-card gap-card--before" if before else "gap-card gap-card--after"

    def bar(name, value):
        return (
            f'<div class="gc-row"><div class="gc-label"><span>{e(name)}</span><output>{value:.2f}%</output></div>'
            f'<div class="gc-track"><i class="gc-fill" style="--w:{max(value / scale * 100, 0.8):.2f}"></i></div></div>'
        )

    return (
        f'<div class="{cls}" data-reveal><h3>{title}</h3>'
        f'<p class="gc-sub">Share {e(a["rateLabel"])}</p>'
        f'{bar(g1["name"], r1)}{bar(g2["name"], r2)}'
        f'<div class="gc-gap"><span>Gap</span><b class="num">{gap:.2f}<small>pts</small></b></div></div>'
    )


def build_audit_page(a: dict, audits: list[dict], entries: list[dict], index: int) -> str:
    prefix = "../"
    by_slug = {x["slug"]: x for x in entries}
    scale = max(a["groups"][0]["before"], a["groups"][1]["before"], a["groups"][0]["after"], a["groups"][1]["after"])
    prev_a, next_a = audits[index - 1], audits[(index + 1) % len(audits)]
    title = f'{a["name"]} bias audit · Fair Code'
    desc = (f'{a["name"]} bias audit: the {a["attribute"].lower()} gap fell from {a["gapBefore"]:g}% to {a["gapAfter"]:g}% '
            f'after removing protected attributes and proxies. Open code, data and output.')
    head = _page_head(
        title, desc, f"audits/{a['slug']}.html", prefix,
        [{"@context": "https://schema.org", **_dataset_ld(a)},
         _breadcrumbs([("Fair Code", f"{SITE_URL}/"), ("Audits", f"{SITE_URL}/audits.html"), (a["name"], f"{SITE_URL}/audits/{a['slug']}.html")])],
        ["page.css", "audits.css"],
    )
    related = "\n".join(
        f'<li><a class="ex-item" href="{prefix}explainers/{e(s)}.html"><span class="n">&rarr;</span><h3>{e(by_slug[s]["title"])}</h3>{icon("arrow-up-right")}<p>{e(by_slug[s]["subtitle"])}</p></a></li>'
        for s in a["related"] if s in by_slug
    )
    protected = ", ".join(f"<code>{e(p)}</code>" for p in a["protected"])
    proxies = ", ".join(f"<code>{e(p)}</code>" for p in a["proxies"])
    folder_url = f'{REPO_URL}/tree/main/{a["folder"].replace(" ", "%20")}'
    insight = a["insight"].replace(' class="inline-code"', "")
    return f"""{head}
<body data-page="audits">
<a class="skip-link" href="#main">Skip to content</a>
<!--site:nav-->
{nav(prefix, "audits")}
<!--/site:nav-->

<main id="main" tabindex="-1">
  <header class="page-hero wrap audit-hero">
    <a class="crumb" href="{prefix}audits.html">{icon("arrow-right", "ico ico-back")} All audits</a>
    <h1 class="page-title"><span class="mask" data-reveal><span>{e(a["name"])}</span></span></h1>
    <p class="page-lede" data-reveal style="--d:120ms">{e(a["summary"])}</p>
    <dl class="facts" data-reveal style="--d:200ms">
      <div><dt>Domain</dt><dd>{e(a["domain"])}</dd></div>
      <div><dt>Gap measured</dt><dd>{e(a["attribute"])}, demographic parity</dd></div>
      <div><dt>Protected attributes</dt><dd>{protected}</dd></div>
      <div><dt>Proxies removed</dt><dd>{proxies}</dd></div>
      <div><dt>Data</dt><dd>{e(a["source"])}</dd></div>
      <div><dt>Code</dt><dd><a href="{folder_url}" target="_blank" rel="noopener noreferrer"><code>{e(a["folder"])}/</code></a></dd></div>
    </dl>
  </header>

  <section class="section audit-gap" aria-labelledby="gap-title">
    <div class="wrap">
      <div class="section-head" data-reveal>
        <h2 id="gap-title">The gap, before and after.</h2>
        <p>The gap fell {a["reductionPct"]:g}%, from {a["gapBefore"]:.2f} to {a["gapAfter"]:.2f} percentage points. Bars are scaled to the highest rate in this audit.</p>
      </div>
      <div class="gap-pair">
        {_gap_card(a, "before", scale)}
        <div class="gap-mid" aria-hidden="true">{icon("arrow-right", "ico")}<span>&minus;{a["reductionPct"]:g}%</span></div>
        {_gap_card(a, "after", scale)}
      </div>
      <p class="gap-note" data-reveal>{e(a["reductionNote"])}. Source: the committed output of <code>{e(a["folder"])}/unfair.py</code> and <code>{e(a["folder"])}/fair.py</code>.</p>
    </div>
  </section>

  <section class="section band-alt" aria-labelledby="out-title">
    <div class="wrap">
      <div class="section-head" data-reveal>
        <h2 id="out-title">What the scripts print.</h2>
        <p>Each gap ships with a 95% bootstrap confidence interval and a permutation-test p-value, so a real disparity can be told apart from sampling noise.</p>
      </div>
      <div class="terms">
        {"".join(_terminal(t) for t in a["terminals"])}
      </div>
    </div>
  </section>

  <section class="section" aria-labelledby="insight-title">
    <div class="wrap insight">
      <h2 id="insight-title" data-reveal>What it means</h2>
      <p class="insight-body" data-reveal style="--d:100ms">{insight}</p>
    </div>
  </section>

  <section class="section band theme-dark" aria-labelledby="run-title">
    <div class="wrap run">
      <div data-reveal>
        <h2 id="run-title">Run it yourself.</h2>
        <p>From the repository root. The dataset sits beside the scripts, and both scripts use the same seeded split, so your numbers should match to the last digit or two.</p>
        <div class="run-links">
          <a class="btn btn--flag" href="{folder_url}" target="_blank" rel="noopener noreferrer">Open the folder on GitHub {icon("arrow-up-right")}</a>
          <a class="btn btn--line" href="{folder_url}/README.md" target="_blank" rel="noopener noreferrer">Reproducibility notes</a>
        </div>
      </div>
      <pre data-reveal style="--d:100ms" tabindex="0" aria-label="Commands"><code>python "{e(a["folder"])}/unfair.py"
python "{e(a["folder"])}/fair.py"</code></pre>
    </div>
  </section>

  <section class="section" aria-labelledby="rel-title">
    <div class="wrap ex-split">
      <div class="ex-intro" data-reveal>
        <h2 id="rel-title">Read the concepts behind it.</h2>
        <p>Four explainers that unpack what this audit relies on.</p>
      </div>
      <ol class="ex-list" data-reveal>
        {related}
      </ol>
    </div>
  </section>

  <nav class="wrap pager" aria-label="More audits">
    <a href="{prefix}audits/{prev_a["slug"]}.html"><span>Previous audit</span><strong>{e(prev_a["name"])}</strong></a>
    <a href="{prefix}audits/{next_a["slug"]}.html" class="pager-next"><span>Next audit</span><strong>{e(next_a["name"])}</strong></a>
  </nav>
</main>

<!--site:footer-->
{footer(prefix)}
<!--/site:footer-->
</body>
</html>
"""


def build_audits_index(audits: list[dict], entries: list[dict]) -> str:
    prefix = ""
    domains = sorted({a["domain"] for a in audits}, key=[a["domain"] for a in audits].index)
    chips = '<button class="chip" type="button" data-filter="all" aria-pressed="true">All <span class="ct">{}</span></button>'.format(len(audits))
    for d in domains:
        n = sum(1 for a in audits if a["domain"] == d)
        chips += f'\n<button class="chip" type="button" data-filter="{e(d.lower().replace(" ", "-"))}" aria-pressed="false">{e(d)} <span class="ct">{n}</span></button>'
    cards = []
    for i, a in enumerate(audits):
        after_w = max(a["gapAfter"] / a["gapBefore"] * 100, 1.5)
        proxies = ", ".join(a["proxies"])
        cards.append(f"""<li class="audit-card" data-item data-tags="{e(a["domain"].lower().replace(" ", "-"))}">
  <article>
    <div class="ac-main" data-reveal>
      <h2><a href="audits/{a["slug"]}.html">{e(a["name"])}</a></h2>
      <p>{e(a["summary"])}</p>
      <ul class="ac-facts">
        <li><span>Domain</span>{e(a["domain"])}</li>
        <li><span>Gap measured</span>{e(a["attribute"])}</li>
        <li><span>Proxies removed</span>{e(proxies)}</li>
        <li><span>Data</span>{e(a["source"])}</li>
      </ul>
    </div>
    <a class="ac-viz" href="audits/{a["slug"]}.html" data-reveal style="--d:80ms" aria-label="Open the {e(a["name"])} audit: gap fell from {a["gapBefore"]:.2f}% to {a["gapAfter"]:.2f}%">
      <span class="lb-row"><span>As trained</span><b class="num">{a["gapBefore"]:.2f}%</b></span>
      <span class="ledger-bars" aria-hidden="true"><i class="lb lb--before" style="--w:100"></i></span>
      <span class="lb-row"><span>After the fix</span><b class="num">{a["gapAfter"]:.2f}%</b></span>
      <span class="ledger-bars" aria-hidden="true"><i class="lb lb--after" style="--w:{after_w:.1f}"></i></span>
      <span class="ac-cut"><em>&minus;{a["reductionPct"]:g}%</em> gap{icon("arrow-up-right")}</span>
    </a>
  </article>
</li>""")
    ld = [
        {"@context": "https://schema.org", "@graph": [_dataset_ld(a) for a in audits]},
        _breadcrumbs([("Fair Code", f"{SITE_URL}/"), ("Audits", f"{SITE_URL}/audits.html")]),
    ]
    head = _page_head(
        "Bias audits · Fair Code",
        "Seven open audits of real AI systems in criminal justice, hiring, lending, insurance, welfare, healthcare and housing, each measured before and after mitigation.",
        "audits.html", prefix, ld, ["page.css", "audits.css"],
    )
    return f"""{head}
<body data-page="audits">
<a class="skip-link" href="#main">Skip to content</a>
<!--site:nav-->
{nav(prefix, "audits")}
<!--/site:nav-->

<main id="main" tabindex="-1">
  <header class="page-hero wrap">
    <h1 class="page-title"><span class="mask" data-reveal><span>Seven audits.</span></span><span class="mask" data-reveal style="--d:120ms"><span>One <mark class="hl">method.</mark></span></span></h1>
    <p class="page-lede" data-reveal style="--d:240ms">Every audit trains a biased model, measures the gap between groups, removes the protected attributes and their proxies, and measures again. The code, the data and the output are all in the repository.</p>
  </header>

  <section class="wrap audit-list-wrap" aria-label="All audits">
    <div class="filters" role="group" aria-label="Filter audits by domain" data-reveal>
{chips}
    </div>
    <ul class="audit-list" data-filter-list>
{chr(10).join(cards)}
    </ul>
    <p class="empty" data-empty hidden>No audits in that domain.</p>
  </section>
</main>

<!--site:footer-->
{footer(prefix)}
<!--/site:footer-->
<script src="assets/library.js" defer></script>
</body>
</html>
"""


# ── driver ─────────────────────────────────────────────────────────────────

def render_all(root: Path = ROOT) -> dict[Path, str]:
    entries = load_entries()
    audits = load_audits()
    gaps = load_dp_gaps(root / "results" / "summary.csv") if (root / "results" / "summary.csv").exists() else None
    outputs: dict[Path, str] = {}
    for name in HAND_PAGES:
        path = root / name
        if path.exists():
            outputs[path] = sync_hand_page(path.read_text(encoding="utf-8"), entries, gaps, audits)
    outputs[root / "audits.html"] = build_audits_index(audits, entries)
    for i, a in enumerate(audits):
        outputs[root / "audits" / f"{a['slug']}.html"] = build_audit_page(a, audits, entries, i)
    return outputs


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    check = "--check" in argv
    outputs = render_all()
    stale = []
    for path, content in outputs.items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != content:
            stale.append(path.relative_to(ROOT).as_posix())
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
    if check:
        if stale:
            print("Out of date (run `python3 scripts/build_site.py`):\n  " + "\n  ".join(stale))
            return 1
        print(f"Site pages current ({len(outputs)} files).")
        return 0
    print(f"Built site shell: {len(outputs)} pages ({len(stale)} changed).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
