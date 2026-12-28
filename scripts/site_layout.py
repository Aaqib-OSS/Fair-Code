"""Shared page chrome for every Fair Code page: head tags, nav, footer, icon sprite.

One source of truth so the generated explainer pages (scripts/build_explainers.py)
and the hand-authored pages (index.html, method.html, ...) can never drift apart.
scripts/build_site.py splices these partials into the hand-authored pages between
`<!--site:nav-->...<!--/site:nav-->` style markers.

Every function takes `prefix`, the relative path back to the repo root ("" for a
top-level page, "../" for a page one folder down), so pages also work when opened
straight from disk.
"""
from __future__ import annotations

SITE_URL = "https://www.thefaircode.xyz"
REPO_URL = "https://github.com/yakew7/Fair-Code"
INSTAGRAM_URL = "https://instagram.com/thefaircodeproject"
LINKEDIN_URL = "https://www.linkedin.com/in/yash-kewlani-7ab090357"

# (key, label, href) - the key is matched against <body data-page="...">.
NAV = [
    ("audits", "Audits", "audits.html"),
    ("explainers", "Explainers", "explainers.html"),
    ("profiler", "Profiler", "profiler.html"),
    ("benchmark", "Benchmark", "benchmark.html"),
    ("method", "Method", "method.html"),
    ("about", "About", "about.html"),
]

_ICONS = {
    "arrow-right": '<path d="M4 12h15M13 6l6 6-6 6"/>',
    "arrow-up-right": '<path d="M7 17 17 7M8 7h9v9"/>',
    "github": '<path d="M12 2.5a9.5 9.5 0 0 0-3 18.5c.5.1.65-.2.65-.46v-1.7c-2.65.58-3.2-1.14-3.2-1.14-.43-1.1-1.06-1.4-1.06-1.4-.87-.6.07-.58.07-.58.96.07 1.47.99 1.47.99.85 1.46 2.24 1.04 2.78.8.09-.62.33-1.04.6-1.28-2.11-.24-4.33-1.06-4.33-4.7 0-1.04.37-1.88.98-2.55-.1-.24-.43-1.21.09-2.52 0 0 .8-.26 2.62.97a9 9 0 0 1 4.76 0c1.82-1.23 2.62-.97 2.62-.97.52 1.31.19 2.28.1 2.52.61.67.98 1.51.98 2.55 0 3.65-2.22 4.46-4.34 4.7.34.3.65.88.65 1.78v2.64c0 .26.16.56.66.46A9.5 9.5 0 0 0 12 2.5Z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="1.5"/><path d="M15.5 8.5v-2a1.5 1.5 0 0 0-1.5-1.5H6.5A1.5 1.5 0 0 0 5 6.5V14a1.5 1.5 0 0 0 1.5 1.5h2"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "menu": '<path d="M4 8h16M4 16h16"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
}


def sprite() -> str:
    symbols = "".join(
        f'<symbol id="i-{name}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{body}</symbol>'
        for name, body in _ICONS.items()
    )
    return f'<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">{symbols}</svg>'


def icon(name: str, cls: str = "ico") -> str:
    return f'<svg class="{cls}" aria-hidden="true" focusable="false"><use href="#i-{name}"/></svg>'


LOGO_MARK = (
    '<svg class="mark" viewBox="0 0 100 100" aria-hidden="true" focusable="false">'
    '<rect x="26" y="14" width="16" height="72" fill="currentColor"/>'
    '<rect x="26" y="14" width="52" height="16" fill="currentColor"/>'
    '<rect x="26" y="44" width="42" height="16" class="mark-bar"/></svg>'
)


_HEAD_COMMON = """<link rel="icon" href="{p}assets/icons/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="{p}assets/icons/favicon-32x32.png">
<link rel="icon" type="image/png" sizes="16x16" href="{p}assets/icons/favicon-16x16.png">
<link rel="apple-touch-icon" sizes="180x180" href="{p}assets/icons/apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="{p}assets/icons/icon-192.png">
<link rel="preload" href="{p}assets/fonts/BricolageGrotesque-var.woff2" as="font" type="font/woff2" crossorigin>
<script>
  (function () {
    var d = document.documentElement;
    d.classList.add('js');
    var pref = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    var saved = null;
    try { saved = localStorage.getItem('fc-theme'); } catch (e) {}
    d.setAttribute('data-theme', saved || pref);
  })();
</script>
<link rel="stylesheet" href="{p}assets/site.css">
<script>
  window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };
  window.si = window.si || function () { (window.siq = window.siq || []).push(arguments); };
</script>
<script defer src="/_vercel/insights/script.js"></script>
<script defer src="/_vercel/speed-insights/script.js"></script>
<script defer src="https://cloud.umami.is/script.js" data-website-id="84e0aebf-44e1-466e-b2c6-62f75e1c36c7"></script>
<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-NKQT6S39"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
  dataLayer.push({'gtm.start': new Date().getTime(), event: 'gtm.js'});
</script>"""


def head_common(prefix: str = "") -> str:
    return _HEAD_COMMON.replace("{p}", prefix)


def nav(prefix: str = "", active: str = "") -> str:
    links = []
    for key, label, href in NAV:
        current = ' aria-current="page"' if key == active else ""
        links.append(f'<li><a href="{prefix}{href}"{current}>{label}</a></li>')
    items = "\n        ".join(links)
    return f"""{sprite()}
<header class="site-nav" data-nav>
  <div class="nav-bar wrap">
    <a class="brand" href="{prefix}index.html" aria-label="Fair Code, home">{LOGO_MARK}<span class="brand-name">Fair Code</span></a>
    <nav class="nav-links" aria-label="Primary" id="primaryNav">
      <ul>
        {items}
      </ul>
    </nav>
    <div class="nav-tools">
      <a class="nav-gh" href="{REPO_URL}" target="_blank" rel="noopener noreferrer">{icon("github")}<span>GitHub</span></a>
      <button class="icon-btn" type="button" data-theme-toggle aria-label="Switch color theme">{icon("sun", "ico ico-sun")}{icon("moon", "ico ico-moon")}</button>
      <button class="icon-btn nav-burger" type="button" data-nav-toggle aria-expanded="false" aria-controls="primaryNav" aria-label="Open menu">{icon("menu", "ico ico-open")}{icon("close", "ico ico-close")}</button>
    </div>
  </div>
</header>"""


def footer(prefix: str = "") -> str:
    return f"""<footer class="site-footer theme-dark" role="contentinfo">
  <div class="wrap">
    <div class="foot-top">
      <p class="foot-claim">Measure the gap.<br>Redact the cause.<br><span class="foot-hl">Measure again.</span></p>
      <div class="foot-cols">
        <div>
          <h2 class="foot-h">Explore</h2>
          <ul>
            <li><a href="{prefix}audits.html">Audits</a></li>
            <li><a href="{prefix}explainers.html">Explainers</a></li>
            <li><a href="{prefix}profiler.html">Profiler</a></li>
            <li><a href="{prefix}benchmark.html">Benchmark</a></li>
          </ul>
        </div>
        <div>
          <h2 class="foot-h">Project</h2>
          <ul>
            <li><a href="{prefix}method.html">Method</a></li>
            <li><a href="{prefix}about.html">About</a></li>
            <li><a href="{prefix}about.html#roadmap">Roadmap</a></li>
            <li><a href="{prefix}about.html#faq">FAQ</a></li>
          </ul>
        </div>
        <div>
          <h2 class="foot-h">Elsewhere</h2>
          <ul>
            <li><a href="{REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub {icon("arrow-up-right", "ico ico-sm")}</a></li>
            <li><a href="{INSTAGRAM_URL}" target="_blank" rel="noopener noreferrer">Instagram {icon("arrow-up-right", "ico ico-sm")}</a></li>
            <li><a href="{LINKEDIN_URL}" target="_blank" rel="noopener noreferrer">LinkedIn {icon("arrow-up-right", "ico ico-sm")}</a></li>
            <li><a href="{REPO_URL}/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">MIT License {icon("arrow-up-right", "ico ico-sm")}</a></li>
          </ul>
        </div>
      </div>
    </div>
    <div class="foot-bottom">
      <p>&copy; 2026 Yash Kewlani. Fair Code is research and educational content, not legal, medical or compliance advice.</p>
      <p><a href="{INSTAGRAM_URL}" target="_blank" rel="noopener noreferrer">@thefaircodeproject</a></p>
    </div>
  </div>
</footer>
<script src="{prefix}assets/site.js" defer></script>"""
