# Product

<!-- impeccable:product-schema 1 -->

<!-- Inferred from the repository and the redesign request, not from an interview: the owner gave full creative liberty and asked for a fast local result. Facts below are all grounded in README.md, CLAUDE.md, AGENTS.md and the existing site. Correct anything that is wrong. -->

## Platform

web

## Stack

Static HTML, CSS and vanilla JavaScript, served as plain files (Vercel in production, `python3 -m http.server` locally). No framework or bundler. Explainer pages, the sitemap and `llms-full.txt` are generated from Markdown by `scripts/build_explainers.py`; the rest of the site shell is synced by `scripts/build_site.py`.

## Users

- Students and early-career data scientists learning how algorithmic bias is measured and fixed.
- Practitioners and researchers who want runnable, reproducible audits and a vocabulary of fairness concepts.
- People who found the project through Instagram or LinkedIn and want to understand one idea quickly.
- Contributors who add audits and explainers through pull requests.

## Product Purpose

Fair Code audits real-world AI systems (criminal justice, hiring, lending, insurance, welfare, healthcare, housing) for demographic bias, then engineers a fixed model and measures the gap again. Seven open audits, a cross-domain benchmark harness, a browser-only dataset profiler and 100+ explainers. Success: a visitor believes the bias is measurable and fixable, can reproduce a result, and can find the explainer for any fairness concept.

## Positioning

Every claim ships with code, data and a before/after number a reader can rerun. Removing a protected column is shown not to be enough: proxy variables carry the signal through, and the audits quantify it.

## Operating Context

- Explainers are added by contributors as `explainers/<slug>.md` plus one entry in `assets/explainers-data.json`. That must stay the only manual step; everything else on the site derives from it.
- Prose and code in tracked files avoid the em dash (use a spaced hyphen).
- When a page quotes a benchmark result it must say whether it comes from `results/` (current) or `paper/results-frozen/` (earlier reference snapshot).

## Capabilities and Constraints

- The profiler and benchmark dashboard run entirely client-side; their JS element ids are covered by `tests/browser/` and must not change.
- Explainer pages need: skip link first, `explainer-hero` section, JSON-LD, canonical, OG tags (covered by tests).
- Not legal, medical or compliance advice; the site says so.

## Brand Commitments

Name: Fair Code (the Fair Code Project). Handle: @thefaircodeproject. Created by Yash Kewlani. MIT licensed. Seven audit names and their published numbers are fixed facts.

## Evidence on Hand

Seven audits with committed outputs (`*/audit.yaml`, `unfair.py`, `fair.py`), `results/` benchmark CSVs and figures, 114 explainers, the Instagram account. No testimonials or customers exist; none may be invented.

## Product Principles

- Show the number, then show the code that made it.
- The mechanism is the story: measure the gap, redact the attribute and its proxies, measure again.
- A new explainer should never require touching a page by hand.
- Be honest about residual gaps and non-significant results.
