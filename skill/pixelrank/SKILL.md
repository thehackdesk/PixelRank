---
name: pixelrank
description: Audit a website's SEO and AI-search visibility from public signals with the bundled PixelRank script. Use when asked to check, audit or compare a site's SEO, or to find keyword ideas.
---

# PixelRank SEO audit

Run the bundled script (Python 3.10+, no dependencies). Paths are relative to this skill's folder.

```bash
python3 scripts/pixelrank.py audit https://SITE
python3 scripts/pixelrank.py crawl https://SITE --pages 20
python3 scripts/pixelrank.py compare https://SITE https://OTHER
python3 scripts/pixelrank.py keywords "seed phrase" --lang en
python3 scripts/pixelrank.py cluster "keyword one" "keyword two"
```

Add `--json` to `audit` for structured output, or `--out report.md` / `report.html` to save it.
For `keywords`, set `--lang` to the language of the seed phrase (bn, hi, es, ar ...).

## Reporting

1. Reply in the user's language.
2. Give the score, then the 3-5 fixes that matter most: indexability (status, noindex, robots.txt) first, then title, description, H1, content, then extras such as llms.txt and Twitter card.
3. For each fix, say concretely what to change on this site.
4. Offer to make the changes if the site's code is available.

## Rules

- If the script cannot reach the site, say so and ask the user to run the command themselves and paste the output. Never guess results.
- `keywords` returns an empty list when Google Suggest is unreachable; report that as a failed lookup.
- Do not invent search volume, difficulty, backlinks or rankings. For real queries point to Google Search Console.
- `audit` covers one page; use `crawl` for several. Both read static HTML only; JavaScript-rendered content may be missed.
- The score is this tool's own checklist, not a Google ranking score.
