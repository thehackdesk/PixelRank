"""Offline tests for PixelRank — network is mocked, no live requests."""
import gzip, sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pixelrank

HTML = """<!doctype html><html lang="en"><head>
<title>Example Site — Helpful Guides and Tools for Everyone</title>
<meta name="description" content="A helpful example site with guides, tools and clear answers for people searching online every day.">
<link rel="canonical" href="https://example.com/">
<meta property="og:title" content="Example"><meta property="og:image" content="https://example.com/og.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script type="application/ld+json">{"@type":"WebSite","name":"Example"}</script>
</head><body><h1>Example</h1><h2>Guides</h2><h2>Tools</h2>
<a href="/a">A</a><a href="/b">B</a><a href="/c">C</a>
<p>""" + " ".join(["helpful"] * 320) + """</p></body></html>"""

def fake_fetch(url, timeout=20):
    if url.endswith("/robots.txt"):
        body = "User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml\n"
    elif url.endswith("/sitemap.xml"):
        body = "<urlset><url><loc>https://example.com/</loc></url></urlset>"
    elif url.endswith("/llms.txt"):
        body = "# Example\n" + "Key pages and summary. " * 5
    else:
        body = HTML
    return {"url": url, "status": 200, "headers": {"Strict-Transport-Security": "max-age=31536000"},
            "body": body, "ms": 120}

class TestPixelRank(unittest.TestCase):
    def test_cluster_intents(self):
        groups = pixelrank.cluster(["how to rank", "best seo tool vs others", "buy course pdf", "seo services near me", "plain topic"])
        self.assertIn("how to rank", groups["question"])
        self.assertIn("best seo tool vs others", groups["comparison"])
        self.assertIn("buy course pdf", groups["transactional"])
        self.assertIn("seo services near me", groups["local"])
        self.assertIn("plain topic", groups["informational"])

    def test_parser(self):
        p = pixelrank.P(); p.feed(HTML)
        self.assertTrue(p.title.startswith("Example Site"))
        self.assertEqual(p.h2, 2)
        self.assertEqual(len(p.links), 3)
        self.assertEqual(p.lang, "en")

    @patch.object(pixelrank, "fetch", side_effect=fake_fetch)
    def test_audit_high_score(self, _mock):
        r = pixelrank.audit("example.com")
        self.assertEqual(len(r["checks"]), 23)
        self.assertGreaterEqual(r["score"], 90)
        self.assertEqual(r["schema"], ["WebSite"])

    @patch.object(pixelrank, "fetch", side_effect=fake_fetch)
    def test_report_md(self, _mock):
        md = pixelrank.report_md(pixelrank.audit("https://example.com"))
        self.assertIn("# PixelRank SEO Audit", md)
        self.assertIn("/100", md)
        self.assertIn("Fix list", md)

    def test_keywords_dedupes(self):
        payload = '{"x":1}'
        def fake(url, timeout=20):
            import json as _j
            return {"url": url, "status": 200, "headers": {}, "ms": 1,
                    "body": _j.dumps(["seed", ["seo tools pdf", "SEO Tools PDF", "seo tools guide"]])}
        with patch.object(pixelrank, "fetch", side_effect=fake):
            kws = pixelrank.keywords("seo tools")
        lowered = [k.lower() for k in kws]
        self.assertEqual(len(lowered), len(set(lowered)))

def run_audit(home="", robots="", sitemap="", llms="", status=200, final=None):
    def fake(url, timeout=20):
        if url.endswith("/robots.txt"): body = robots
        elif url.endswith(".xml"): body = sitemap
        elif url.endswith("/llms.txt"): body = llms
        else: return {"url": final or url, "status": status, "headers": {}, "body": home, "ms": 100}
        return {"url": url, "status": 200, "headers": {}, "body": body, "ms": 100}
    with patch.object(pixelrank, "fetch", side_effect=fake):
        return pixelrank.audit("http://example.com")

def check(report, name):
    return next(c for c in report["checks"] if c["check"].startswith(name))

class TestRegressions(unittest.TestCase):
    def test_nested_h1_counts_once(self):
        self.assertTrue(check(run_audit("<h1>Hello <span>World</span></h1>"), "One H1")["pass"])

    def test_script_and_style_are_not_words(self):
        r = run_audit("<style>a { color: red }</style><script>var a = 1;</script><p>hi</p>")
        self.assertEqual(r["words"], 1)

    def test_svg_title_ignored(self):
        self.assertEqual(run_audit("<title>Home</title><svg><title>icon</title></svg>")["title"], "Home")

    def test_empty_meta_does_not_crash(self):
        run_audit('<meta name="robots" content><link rel><a href>x</a>')

    def test_robots_groups(self):
        other = "User-agent: GPTBot\nAllow: /\n\nUser-agent: BadBot\nDisallow: /\n"
        self.assertFalse(pixelrank.robots_blocks(other, "GPTBot"))
        self.assertTrue(pixelrank.robots_blocks("User-agent: *\nDisallow: /\n", "GPTBot"))
        shared = "User-agent: GPTBot\nUser-agent: ClaudeBot\nDisallow: /\n"
        self.assertTrue(pixelrank.robots_blocks(shared, "GPTBot"))

    def test_sitemap_index_passes(self):
        r = run_audit(sitemap="<sitemapindex><sitemap><loc>x</loc></sitemap></sitemapindex>")
        self.assertTrue(check(r, "sitemap.xml")["pass"])

    def test_html_llms_txt_fails(self):
        r = run_audit(llms="<!doctype html><html>" + "not found " * 10)
        self.assertFalse(check(r, "llms.txt")["pass"])

    def test_link_classification(self):
        r = run_audit('<a href="about.html">a</a><a href="//cdn.other.com/x">b</a>'
                      '<a href="mailto:a@example.com">c</a><a href="#top">d</a>')
        self.assertEqual((r["internal_links"], r["external_links"]), (1, 1))

    def test_redirect_to_https_passes(self):
        self.assertTrue(check(run_audit(final="https://example.com/"), "HTTPS")["pass"])

    def test_unreachable_site_raises(self):
        for status in (0, 403, 500):
            with self.assertRaises(pixelrank.AuditError):
                run_audit(status=status)

    def test_good_fetch_does_not_call_curl(self):
        ok = {"url": "u", "status": 200, "headers": {}, "body": "x", "ms": 1}
        with patch.object(pixelrank, "_fetch_urllib", return_value=ok), \
             patch.object(pixelrank, "_fetch_curl") as curl:
            pixelrank.fetch("u")
        curl.assert_not_called()

class TestSitemapAndUrl(unittest.TestCase):
    def test_relative_sitemap_in_robots_does_not_crash(self):
        r = run_audit(robots="Sitemap: /map.xml\n", sitemap="<urlset></urlset>")
        self.assertTrue(check(r, "sitemap.xml")["pass"])

    def test_bad_declared_sitemap_keeps_working_default(self):
        seen = []
        def fake(url, timeout=20):
            seen.append(url)
            body = "Sitemap: https://example.com/map.xml.gz\n" if url.endswith("robots.txt") else "<urlset></urlset>"
            return {"url": url, "status": 200, "headers": {}, "body": body, "ms": 1}
        with patch.object(pixelrank, "fetch", side_effect=fake):
            r = pixelrank.audit("httpbin.org")
        self.assertTrue(check(r, "sitemap.xml")["pass"])
        self.assertEqual(seen[0], "https://httpbin.org")
        self.assertNotIn("https://example.com/map.xml.gz", seen)

class TestLanguagesAndFeatures(unittest.TestCase):
    def test_intent_in_many_languages(self):
        cases = {"এসইও কিভাবে করে": "question", "seo tools দাম": "transactional", "mejor herramienta seo": "comparison",
                 "सबसे अच्छा नहीं बनाम": "comparison", "seo ما هو سعر": "transactional", "SEO 如何优化": "question",
                 "seo services near me": "local", "বাগান পরিচর্যা": "informational"}
        for phrase, expected in cases.items():
            self.assertEqual(pixelrank.intent(phrase), expected, phrase)

    def test_word_count_without_spaces(self):
        self.assertEqual(pixelrank.count_words("搜索引擎优化" * 100), 300)
        self.assertEqual(pixelrank.count_words("আমি বাংলায় লিখি ।"), 3)

    def test_declared_charset(self):
        body = "<title>Привет</title>".encode("cp1251")
        self.assertIn("Привет", pixelrank.decode(body, {"Content-Type": "text/html; charset=windows-1251"}))
        self.assertIn("Привет", pixelrank.decode(b'<meta charset="windows-1251">' + body, {}))
        self.assertIn("x", pixelrank.decode(b"x", {"content-type": "text/html; charset=nope"}))

    def test_non_ascii_domain(self):
        self.assertEqual(pixelrank.ascii_url("https://bücher.de/ä"), "https://xn--bcher-kva.de/%C3%A4")

    def test_robots_none_is_noindex(self):
        self.assertFalse(check(run_audit('<meta name="robots" content="none">'), "Robots meta")["pass"])

    def test_unclosed_svg_keeps_text(self):
        self.assertEqual(run_audit("<svg><path><p>hello world</p>")["words"], 2)

    def test_html_report_escapes_site_text(self):
        out = pixelrank.report_html([run_audit("<title>&lt;script&gt;x&lt;/script&gt;</title>")])
        self.assertNotIn("<script>", out)

    def test_crawl_stays_on_host_and_respects_limit(self):
        locs = "".join(f"<url><loc>https://example.com/{i}</loc></url>" for i in range(9))
        sitemap = "<urlset><url><loc>https://other.org/x</loc></url>" + locs + "</urlset>"
        def fake(url, timeout=20):
            body = sitemap if url.endswith("sitemap.xml") else ""
            return {"url": url, "status": 200, "headers": {}, "body": body, "ms": 1}
        with patch.object(pixelrank, "fetch", side_effect=fake):
            pages = pixelrank.sitemap_pages("https://example.com", 4)
        self.assertEqual(len(pages), 4)
        self.assertFalse([p for p in pages if "other.org" in p])

class TestSkillCopy(unittest.TestCase):
    def test_skill_script_matches_main_script(self):
        root = Path(__file__).resolve().parent.parent
        copy = root / "skill" / "pixelrank" / "scripts" / "pixelrank.py"
        self.assertEqual(copy.read_bytes(), (root / "pixelrank.py").read_bytes(),
                         "run: cp pixelrank.py skill/pixelrank/scripts/")


class TestGzipSitemap(unittest.TestCase):
    def test_gzipped_sitemap_decodes_and_audits(self):
        raw = gzip.compress(b"<urlset><url><loc>https://example.com/</loc></url></urlset>")
        self.assertIn("<urlset", pixelrank.decode(raw, {}))
        def fake(url, timeout=20):
            if url.endswith("/sitemap.xml.gz"):
                return {"url": url, "status": 200, "headers": {}, "body": pixelrank.decode(raw, {}), "ms": 5}
            if url.endswith("/sitemap.xml"):
                return {"url": url, "status": 404, "headers": {}, "body": "not found", "ms": 5}
            return fake_fetch(url, timeout)
        with patch.object(pixelrank, "fetch", side_effect=fake):
            r = pixelrank.audit("https://example.com")
        check = next(c for c in r["checks"] if c["check"] == "sitemap.xml")
        self.assertTrue(check["pass"])

class TestHostileInput(unittest.TestCase):
    def test_hyphen_and_apostrophe_intent(self):
        for phrase, expected in {"how-to seo": "question", "what's seo": "question",
                                 "best-seo tools": "comparison", "hoover dam history": "informational"}.items():
            self.assertEqual(pixelrank.intent(phrase), expected, phrase)

    def test_bad_charset_does_not_crash(self):
        for name in ("idna", "undefined", "punycode"):
            body = pixelrank.decode(b"<p>ok</p>", {"Content-Type": "text/html; charset=" + name})
            self.assertEqual(body, "<p>ok</p>", name)

    def test_gzip_output_is_capped(self):
        self.assertEqual(len(pixelrank.decode(gzip.compress(b"a" * 5_000_000), {})), 2_000_000)

    def test_cdata_and_malformed_sitemap_entries(self):
        body = ("<urlset><url><loc>http://[bad</loc></url>"
                "<url><loc><![CDATA[https://example.com/a]]></loc></url></urlset>")
        def fake(url, timeout=20):
            return {"url": url, "status": 200, "headers": {}, "body": body if url.endswith(".xml") else "", "ms": 1}
        with patch.object(pixelrank, "fetch", side_effect=fake):
            self.assertIn("https://example.com/a", pixelrank.sitemap_pages("https://example.com", 5))

    def test_invalid_crawl_url_raises_audit_error(self):
        with self.assertRaises(pixelrank.AuditError):
            pixelrank.crawl("https://[oops")


if __name__ == "__main__":
    unittest.main()
