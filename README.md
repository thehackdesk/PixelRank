<p align="center">
  <img src="assets/banner-animated.svg" alt="PixelRank — free SEO audits from public signals" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-22d3ee" alt="MIT license">
  <img src="https://img.shields.io/badge/python-3.10%2B-a78bfa" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/API_key-not_required-f472b6" alt="No API key required">
  <img src="https://img.shields.io/badge/dependencies-none-94a3b8" alt="No dependencies">
  <img src="https://img.shields.io/badge/checks-23-22d3ee" alt="23 checks">
  <img src="https://img.shields.io/badge/tests-5%2F5-34d399" alt="Tests 5/5">
</p>

<p align="center"><strong>Audit any site's SEO from public signals — free, legal, and with no API key.</strong></p>

PixelRank is a single-file Python CLI that reads only what a site already
publishes — its HTML, headers, `robots.txt`, `sitemap.xml`, and `llms.txt` —
plus public Google Suggest autocomplete for keyword ideas. **No login, no
paid plan, no paywall or terms-of-service bypass, and no invented metrics.**
If a number needs paid data (search volume, backlinks, rank position),
PixelRank says so instead of guessing.

<p align="center">
  <img src="assets/demo-animated.svg" alt="Animated PixelRank terminal demo" width="100%">
</p>

## Contents

- [Quickstart](#quickstart)
- [Commands](#commands)
- [What the audit checks](#what-the-audit-checks-23)
- [Example output](#example-output)
- [How it works](#how-it-works)
- [Honest limits](#honest-limits)
- [Tests](#tests)
- [Contributing](#contributing)
- [License](#license)

## Quickstart

```bash
git clone https://github.com/thehackdesk/PixelRank
cd PixelRank

python3 pixelrank.py audit https://example.com
python3 pixelrank.py compare https://example.com https://example.org
python3 pixelrank.py keywords "hsc mcq"
python3 pixelrank.py cluster "hsc mcq pdf" "best streaming bd"
```

Requires Python 3.10+. No dependencies, no API key, nothing to install.
Optionally `pip install .` to get a `pixelrank` command.

## Commands

| Command | What it does |
|---|---|
| `audit <url> [--json] [--out report.md]` | 23-check SEO + AI-visibility audit with score and priority fix list |
| `compare <url> <url> [...]` | Side-by-side score, word count, schema, and fix count, then full reports |
| `keywords "<seed>" [--lang en]` | Keyword ideas from Google Suggest, grouped by search intent |
| `cluster "<kw>" "<kw>" [...]` | Group your own keywords by intent: question / comparison / transactional / local / navigational / informational |

## What the audit checks (23)

- **Basics:** HTTPS, status 200, title length, meta description, canonical, robots meta, Open Graph, Twitter card
- **Structure:** exactly one H1, H2 structure, image alt text, internal links, word count, `lang`, viewport
- **Schema:** JSON-LD presence and validity, with detected types
- **Crawling:** `robots.txt`, sitemap line in robots, live `sitemap.xml`
- **AI visibility:** `llms.txt`, and whether AI search bots (OAI-SearchBot, PerplexityBot, GPTBot, ClaudeBot, Google-Extended) are blocked
- **Technical:** security headers (HSTS / CSP / nosniff), response time

Every failed check comes with a concrete fix, in priority order.

## Example output

Real audits run on 2026-12-23 (scores will change as the sites change):

| Site | Score | Words | Schema | Fixes |
|---|---:|---:|---|---:|
| https://dekhbokoi.cyou | 87 | 3,802 | WebSite, WebPage, ItemList, FAQPage | 3 |
| https://hsc.darkpixelcrew.tech | 87 | 194 | WebSite, WebPage, FAQPage | 3 |

## How it works

<p align="center">
  <img src="assets/architecture.svg" alt="How PixelRank works" width="100%">
</p>

PixelRank fetches the homepage plus `robots.txt`, `sitemap.xml`, and
`llms.txt`, parses the HTML with the standard library, and scores 23 checks.
Keyword ideas come from Google Suggest autocomplete with suffix expansion
(how / best / vs / price / bangla / bd / pdf / free), then get clustered by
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
