<p align="center">
  <img src="assets/banner-animated.svg?v=2" alt="PixelRank — free SEO audits from public signals" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-22d3ee" alt="MIT license">
  <img src="https://img.shields.io/badge/python-3.10%2B-a78bfa" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/API_key-not_required-f472b6" alt="No API key required">
  <img src="https://img.shields.io/badge/dependencies-none-94a3b8" alt="No dependencies">
  <img src="https://img.shields.io/badge/checks-23-22d3ee" alt="23 checks">
  <img src="https://img.shields.io/badge/tests-27%2F27-34d399" alt="Tests 27/27">
</p>

<p align="center"><strong>Audit any site's SEO from public signals — free, legal, and with no API key.</strong></p>

PixelRank is a single-file Python CLI that reads only what a site already
publishes — its HTML, headers, `robots.txt`, `sitemap.xml`, and `llms.txt` —
plus public Google Suggest autocomplete for keyword ideas. **No login, no
paid plan, no paywall or terms-of-service bypass, and no invented metrics.**
If a number needs paid data (search volume, backlinks, rank position),
PixelRank says so instead of guessing.

<p align="center">
  <img src="assets/demo-animated.svg?v=2" alt="Animated PixelRank terminal demo" width="100%">
</p>

## Contents

- [Quickstart](#quickstart)
- [Commands](#commands)
- [What the audit checks](#what-the-audit-checks-23)
- [Example output](#example-output)
- [How it works](#how-it-works)
- [Honest limits](#honest-limits)
- [Agent skill](#agent-skill)
- [Tests](#tests)
- [Contributing](#contributing)
- [License](#license)

## Quickstart

```bash
git clone https://github.com/thehackdesk/PixelRank
cd PixelRank

python3 pixelrank.py audit https://example.com
python3 pixelrank.py compare https://example.com https://example.org
python3 pixelrank.py crawl https://example.com --pages 20 --out report.html
python3 pixelrank.py keywords "seo tools"
python3 pixelrank.py cluster "seo audit checklist" "best seo tool"
```

Requires Python 3.10+. No dependencies, no API key, nothing to install.
Optionally `pip install .` to get a `pixelrank` command.

## Commands

| Command | What it does |
|---|---|
| `audit <url> [--json] [--out report.md]` | 23-check SEO + AI-visibility audit with score and priority fix list |
| `crawl <url> [--pages 1-50] [--out report.html] [--fail-under N]` | Audit several pages from the sitemap and list the most common issues |
| `compare <url> <url> [...]` | Side-by-side score, word count, schema, and fix count, then full reports |
| `keywords "<seed>" [--lang en]` | Keyword ideas from Google Suggest, grouped by search intent |
| `cluster "<kw>" "<kw>" [...]` | Group your own keywords by intent: question / comparison / transactional / local / navigational / informational |

`--out` writes HTML for `.html` files and Markdown otherwise. `--fail-under N`
exits with code 2 when a score is below N, for use in CI.

## Languages

Sites in any language can be audited, including non-English domains and
declared non-UTF-8 charsets. Word counts for Chinese, Japanese, Thai, Lao,
Burmese and Khmer are estimates. Keyword intent grouping knows English,
Bangla, Hindi, Spanish, French, German, Portuguese, Indonesian, Arabic and
basic Chinese, Japanese and Korean; other phrases count as informational.
Reports are written in English; the agent skill replies in your language.

## What the audit checks (23)

- **Basics:** HTTPS, status 200, title length, meta description, canonical, robots meta, Open Graph, Twitter card
- **Structure:** exactly one H1, H2 structure, image alt text, internal links, word count, `lang`, viewport
- **Schema:** JSON-LD presence and validity, with detected types
- **Crawling:** `robots.txt`, sitemap line in robots, live `sitemap.xml`
- **AI visibility:** `llms.txt`, and whether AI search bots (OAI-SearchBot, PerplexityBot, GPTBot, ClaudeBot, Google-Extended) are blocked
- **Technical:** security headers (HSTS / CSP / nosniff), response time

Every failed check comes with a concrete fix, in priority order.

## Example output

A real audit of the intentionally minimal `example.com` placeholder,
run on 2026-12-23 — a low score is expected there, and the fix list is
the point:

| Site | Score | Words | Schema | Fixes |
|---|---:|---:|---|---:|
| https://example.com | 35 | 32 | none | 15 |

## How it works

<p align="center">
  <img src="assets/architecture.svg?v=2" alt="How PixelRank works" width="100%">
</p>

PixelRank fetches the homepage plus `robots.txt`, `sitemap.xml`, and
`llms.txt`, parses the HTML with the standard library, and scores 23 checks.
Keyword ideas come from Google Suggest autocomplete with suffix expansion
(how / best / vs / price / guide / tutorial / pdf / free), then get clustered by
search intent.

## Honest limits

- **Search volume, difficulty, CPC, backlinks, and rank position are paid
  data.** PixelRank does not invent them. For your own site's real queries
  and clicks, use Google Search Console — free, and it is also where you
  submit your sitemap.
- JavaScript-rendered content that is absent from the static HTML will read
  as fewer words / headings. Treat the report as a static-HTML view.
- Whether AI answers cite your brand still needs a manual prompt check
  (ChatGPT / Perplexity) unless you pay for a tracker. PixelRank checks the
  signals you control: `llms.txt`, AI-bot access, and FAQ schema.
- Response time is a single fetch, not lab Core Web Vitals. Use PageSpeed
  Insights (free) for CWV.

## Agent skill

This repo ships a ready-to-use agent skill in
[`skill/pixelrank/`](skill/pixelrank/) — a `SKILL.md` plus the bundled
`scripts/pixelrank.py`, so an AI assistant can run audits for you and
report the score with the fixes that matter most.

To use it, copy the `skill/pixelrank/` folder into your agent's skills
directory (or zip that folder as `pixelrank.skill` for skill-file import),
then ask:

> "Use pixelrank to audit my site's SEO: https://example.com"

Note: some hosted chat apps cannot reach external sites from their
sandbox. In that case the skill will ask you to run the command on your
own computer and paste the output — it will not invent results. In an
environment with internet access (for example a local coding agent), the
full audit runs directly.

## Tests

Offline unit tests — the network is mocked, so they run anywhere:

```bash
python3 -m unittest discover -s tests -v
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The one hard rule: public signals
only — no paid-data scraping, no bypasses, no invented metrics.

## License

[MIT](LICENSE) © 2026 thehackdesk
