#!/usr/bin/env python3
"""PixelRank — free, legal SEO audits from public signals only.

No paid data, no API key, no bypass. Sources: the target site's own public
pages (robots.txt / sitemap.xml / llms.txt / HTML / headers) plus public
autocomplete (Google Suggest). Python standard library only.
Commands: audit, crawl, compare, keywords, cluster
"""
import argparse, codecs, gzip, html, io, json, re, subprocess, sys, time, unicodedata, urllib.parse, urllib.request, urllib.error
from html.parser import HTMLParser

UA = "Mozilla/5.0 (compatible; PixelRank/1.0; +own-site-audit)"

def decode(body, headers):
    """Decode a page using its declared charset (header, then meta), else UTF-8."""
    ctype = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
    m = re.search(r"charset=[\"']?([\w.:-]+)", ctype, re.I) or \
        re.search(r"<meta[^>]+charset=[\"']?([\w.:-]+)", body[:4096].decode("latin-1"), re.I)
    if body[:2] == b"\x1f\x8b":  # gzipped sitemap (.xml.gz)
        try: body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(2_000_000)
        except Exception: pass
    name = m.group(1).lower() if m else "utf-8"
    if name in ("utf-8", "utf8"): name = "utf-8-sig"
    try:
        # these codecs are not page encodings; a site declaring one is misconfigured
        if codecs.lookup(name).name in ("idna", "punycode", "undefined", "raw-unicode-escape", "unicode-escape"):
            name = "utf-8-sig"
        return body.decode(name, "replace").removeprefix("\ufeff")
    except (LookupError, UnicodeError): return body.decode("utf-8-sig", "replace")

def ascii_url(url):
    """Turn a non-ASCII domain and path into the form that can be requested."""
    u = urllib.parse.urlsplit(url)
    netloc = u.netloc
    if not netloc.isascii():
        host = u.hostname.encode("idna").decode("ascii")
        netloc = host + (f":{u.port}" if u.port else "")
    safe = "/%:@!$&'()*+,;=-._~?"
    return urllib.parse.urlunsplit((u.scheme, netloc, urllib.parse.quote(u.path, safe=safe),
                                    urllib.parse.quote(u.query, safe=safe), ""))

def join(base, link):
    """urljoin that returns "" for a malformed link instead of raising."""
    try: return urllib.parse.urljoin(base, link)
    except ValueError: return ""

def fetch(url, timeout=20):
    """Fetch once with urllib; use curl only if that did not return a usable page."""
    r = _fetch_urllib(url, timeout)
    if r["status"] == 404 or (r["status"] == 200 and r["body"] and not r.get("partial")):
        return r
    c = _fetch_curl(url, timeout)
    return c if c["status"] and len(c["body"]) > len(r["body"]) else r

def _fetch_curl(url, timeout=20):
    t0 = time.time()
    try:
        out = subprocess.run(["curl", "-sL", "-A", UA, "-D", "-", "-w", "\n__META__%{http_code} %{url_effective}",
                              "--max-time", str(timeout), url], capture_output=True, timeout=timeout+5)
        txt, _, meta = out.stdout.decode("latin-1").rpartition("\n__META__")
        meta = meta.encode("latin-1").decode("utf-8", "replace")
        status, _, final = meta.partition(" ")
        headers = {}
        # skip every header block (redirects, proxy CONNECT); keep the last one
        while txt.startswith("HTTP/"):
            m = re.search(r"\r?\n\r?\n", txt)
            if not m: break
            head, txt = txt[:m.start()], txt[m.end():]
            headers = {k.strip(): v.strip() for k, v in
                       (line.split(":", 1) for line in head.splitlines()[1:] if ":" in line)}
        return {"url": final or url, "status": int(status or 0), "headers": headers, "body": decode(txt.encode("latin-1"), headers),
                "ms": round((time.time()-t0)*1000)}
    except Exception as e:
        return {"url": url, "status": 0, "headers": {}, "body": "", "ms": round((time.time()-t0)*1000), "error": str(e)}

def _fetch_urllib(url, timeout=20):
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Encoding": "identity"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            partial = False
            try: body = r.read(2_000_000)
            except Exception as e: body, partial = getattr(e, "partial", b"") or b"", True
            return {"url": r.geturl(), "status": r.status, "headers": dict(r.headers), "partial": partial,
                    "body": decode(body, dict(r.headers)), "ms": round((time.time()-t0)*1000)}
    except urllib.error.HTTPError as e:
        return {"url": url, "status": e.code, "headers": dict(e.headers or {}),
                "body": decode(e.read(200_000), dict(e.headers or {})) if e.fp else "", "ms": round((time.time()-t0)*1000)}
    except Exception as e:
        return {"url": url, "status": 0, "headers": {}, "body": "", "ms": round((time.time()-t0)*1000), "error": str(e)}

# scripts written without spaces between words: (character class, typical characters per word)
UNSPACED = [("\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff", 2), ("\u0e00-\u0eff", 4),
            ("\u1000-\u109f", 4), ("\u1780-\u17ff", 4)]

def count_words(text):
    """Word count; an estimate for Chinese, Japanese, Thai, Lao, Burmese and Khmer."""
    total = 0
    for chars, per_word in UNSPACED:
        n = len(re.findall(f"[{chars}]", text))
        if n:
            total += round(n / per_word)
            text = re.sub(f"[{chars}]", " ", text)
    return total + sum(1 for w in text.split() if any(ch.isalnum() for ch in w))

def width(text):
    """Display width: CJK full-width characters take twice the room in search results."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)

class P(HTMLParser):
    SKIP = ("script", "style", "noscript", "template", "svg")
    def __init__(self):
        super().__init__(); self.title=""; self._t=False; self.meta={}; self.links=[]
        self.h1=[]; self._h1=False; self.h2=0; self.imgs=0; self.imgs_no_alt=0; self.jsonld=[]; self._j=False; self._jb=""
        self.text=[]; self.canonical=""; self.lang=""; self._skip=[]
    def handle_starttag(self, tag, attrs):
        a={k: v or "" for k, v in attrs}
        if tag=="html": self.lang=a.get("lang","")
        if tag=="title" and "svg" not in self._skip: self._t=True
        if tag=="meta":
            k=a.get("name") or a.get("property")
            if k: self.meta[k.lower()]=a.get("content","")
        if tag=="link" and "canonical" in a.get("rel","").lower().split(): self.canonical=a.get("href","")
        if tag=="a" and a.get("href"): self.links.append(a["href"])
        if tag=="h1": self._h1=True; self.h1.append("")
        if tag=="h2": self.h2+=1
        if tag=="img":
            self.imgs+=1
            # alt="" is the correct markup for decorative images; only a missing alt counts
            if "alt" not in a: self.imgs_no_alt+=1
            elif self._h1: self.h1[-1]+=a["alt"]
        if tag=="script" and a.get("type","").lower()=="application/ld+json": self._j=True; self._jb=""
        # like browsers, leave an unclosed <svg> when ordinary page content starts
        if tag in ("p","div","h1","h2","h3","ul","ol","table") and "svg" in self._skip and "foreignobject" not in self._skip:
            del self._skip[self._skip.index("svg"):]
        if tag in self.SKIP or (tag=="foreignobject" and "svg" in self._skip): self._skip.append(tag)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in self.SKIP and self._skip: self._skip.pop()
    def handle_endtag(self, tag):
        if tag=="title": self._t=False
        if tag=="h1" and self._h1:
            self._h1=False; self.h1[-1]=" ".join(self.h1[-1].split())
        if tag=="script" and self._j:
            self._j=False
            try: self.jsonld.append(json.loads(self._jb))
            except Exception: self.jsonld.append({"_invalid": True})
        if tag in self._skip:
            del self._skip[len(self._skip)-1-self._skip[::-1].index(tag):]
    def handle_data(self, d):
        if self._j: self._jb+=d
        if self._t: self.title+=d; return
        if self._skip: return
        if self._h1: self.h1[-1]+=d
        if d.strip(): self.text.append(d.strip())

def robots_blocks(robots, bot):
    """True if robots.txt disallows the whole site for this bot (its own group, else '*')."""
    groups, agents, in_rules = {}, [], False
    for line in robots.splitlines():
        key, sep, value = line.split("#", 1)[0].partition(":")
        if not sep: continue
        key, value = key.strip().lower(), value.strip()
        if key=="user-agent":
            if in_rules: agents, in_rules = [], False
            agents.append(value.lower()); groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            in_rules=True
            for a in agents: groups[a].append((key, value))
    rules=groups.get(bot.lower(), groups.get("*", []))
    return any(k=="disallow" and v in ("/", "/*") for k, v in rules) and ("allow", "/") not in rules

def _host(netloc):
    netloc=netloc.lower()
    if not netloc.isascii():
        try: netloc=netloc.encode("idna").decode("ascii")
        except UnicodeError: pass
    return netloc.removeprefix("www.")

class AuditError(Exception):
    pass

def audit(url):
    if "://" not in url: url="https://"+url
    try:
        target=ascii_url(url); base=urllib.parse.urlparse(target); origin=f"{base.scheme}://{base.netloc}"
    except (ValueError, UnicodeError) as e:
        raise AuditError(f"could not audit {url}: invalid URL ({e})")
    home=fetch(target); p=P()
    if not 200 <= home["status"] < 300:
        why = f"HTTP {home['status']}" if home["status"] else home.get("error", "no response")
        raise AuditError(f"could not audit {url}: {why}")
    base=urllib.parse.urlparse(home["url"]); origin=f"{base.scheme}://{base.netloc}"
    try: p.feed(home["body"])
    except Exception: pass
    robots=fetch(origin+"/robots.txt"); sitemap=fetch(origin+"/sitemap.xml"); llms=fetch(origin+"/llms.txt")
    host=_host(base.netloc)
    internal, external = [], []
    for href in p.links:
        try: u=urllib.parse.urlparse(urllib.parse.urljoin(home["url"], href))
        except ValueError: continue
        if href.startswith("#") or u.scheme not in ("http", "https"): continue
        (internal if _host(u.netloc)==host else external).append(href)
    robots_txt=robots["body"] if robots["status"]==200 else ""
    declared=re.findall(r"^\s*sitemap:\s*(\S+)", robots_txt, re.I|re.M)
    def is_sitemap(res): return res["status"]==200 and ("<urlset" in res["body"] or "<sitemapindex" in res["body"])
    if not is_sitemap(sitemap):
        for loc in declared[:3] + ["/sitemap.xml.gz"]:
            found=fetch(join(origin+"/", loc))
            if is_sitemap(found): sitemap=found; break
    words=count_words(" ".join(p.text))
    schema_types=[]
    for j in p.jsonld:
        items=j if isinstance(j,list) else [j]
        for it in items:
            if isinstance(it,dict):
                if it.get("_invalid"): schema_types.append("INVALID")
                elif it.get("@type"): schema_types.extend(map(str, it["@type"] if isinstance(it["@type"], list) else [it["@type"]]))
                for g in it.get("@graph",[]) if isinstance(it.get("@graph"),list) else []:
                    if isinstance(g,dict) and g.get("@type"): schema_types.extend(map(str, g["@type"] if isinstance(g["@type"], list) else [g["@type"]]))
    checks=[]
    def c(name, ok, detail, fix=""):
        checks.append({"check":name,"pass":bool(ok),"detail":detail,"fix":fix if not ok else ""})
    c("HTTPS", base.scheme=="https", base.scheme, "Serve over HTTPS")
    c("Status 200", home["status"]==200, str(home["status"]), "Fix homepage status")
    c("Title 30-65 chars", 30<=width(p.title.strip())<=65, f"{width(p.title.strip())}: {p.title.strip()[:80]}", "Title 50-60 chars, keyword first")
    desc=p.meta.get("description","")
    c("Meta description 70-170", 70<=width(desc)<=170, f"{width(desc)} chars", "Write 120-160 char description")
    c("Canonical", bool(p.canonical), p.canonical or "missing", "Add self canonical")
    c("Robots meta indexable", not {"noindex","none"} & set(re.split(r"[\s,]+", p.meta.get("robots","").lower())), p.meta.get("robots","(none)"), "Remove noindex if launch ready")
    c("Open Graph", bool(p.meta.get("og:title") and p.meta.get("og:image")), p.meta.get("og:title","missing"), "Add og:title/description/image")
    c("Twitter card", bool(p.meta.get("twitter:card")), p.meta.get("twitter:card","missing"), "Add twitter:card")
    h1=[h for h in p.h1 if h]
    c("One H1", len(h1)==1, f"{len(h1)}: {h1[:2]}", "Exactly one clear H1")
    c("H2 structure", p.h2>=2, f"{p.h2} H2", "Add H2 sections matching search intent")
    c("JSON-LD schema", bool(schema_types) and "INVALID" not in schema_types, ", ".join(schema_types) or "none", "Add WebSite/Organization/FAQ schema matching real content")
    c("robots.txt", robots["status"]==200, str(robots["status"]), "Add robots.txt with sitemap line")
    c("Sitemap in robots", declared, "yes" if declared else "no", "Add Sitemap: line to robots.txt")
    is_index="<sitemapindex" in sitemap["body"]
    c("sitemap.xml", is_sitemap(sitemap),
      f"status {sitemap['status']}, " + (f"index of {sitemap['body'].count('<sitemap>')} sitemaps" if is_index else f"urls {sitemap['body'].count('<url>')}"), "Publish sitemap.xml")
    is_html=llms["body"].lstrip().lower().startswith(("<!doctype", "<html"))
    c("llms.txt (AI visibility)", llms["status"]==200 and len(llms["body"])>50 and not is_html, f"status {llms['status']}"+(" (HTML page, not llms.txt)" if is_html else ""), "Add llms.txt: what site is + key pages")
    ai_bots=["GPTBot","OAI-SearchBot","PerplexityBot","ClaudeBot","Google-Extended"]
    blocked=[b for b in ai_bots if robots_blocks(robots_txt, b)]
    c("AI search bots not blocked", not blocked, "blocked: "+", ".join(blocked) if blocked else "none blocked", "Allow OAI-SearchBot/PerplexityBot for AI citations")
    c("Image alt text", p.imgs==0 or p.imgs_no_alt==0, f"{p.imgs} imgs, {p.imgs_no_alt} no alt", "Add descriptive alt")
    c("Internal links", len(internal)>=3, f"{len(internal)} internal / {len(external)} external", "Link key pages with descriptive anchors")
    c("Word count >=300", words>=300, f"{words} words (visible text)", "Add helpful content / guides / FAQ")
    c("Lang attribute", bool(p.lang), p.lang or "missing", "Add <html lang>")
    c("Viewport meta", bool(p.meta.get("viewport")), p.meta.get("viewport","missing")[:60], "Add responsive viewport")
    hdr={k.lower():v for k,v in home["headers"].items()}
    c("Security headers", bool(hdr.get("strict-transport-security") or hdr.get("content-security-policy")), ", ".join(k for k in hdr if k in ("strict-transport-security","content-security-policy","x-content-type-options")) or "none", "Add HSTS/CSP/nosniff")
    c("Response <1500ms", home["ms"]<1500, f"{home['ms']}ms", "Cache/CDN, trim JS")
    score=round(100*sum(1 for x in checks if x["pass"])/len(checks))
    return {"url":url,"final_url":home["url"],"status":home["status"],"ms":home["ms"],"score":score,
            "title":p.title.strip(),"description":desc,"words":words,"schema":schema_types,
            "internal_links":len(internal),"external_links":len(external),"checks":checks,
            "fixes":[x for x in checks if not x["pass"]]}

def report_md(r):
    cell=lambda v: " ".join(str(v).split()).replace("|","\\|")
    lines=[f"# PixelRank SEO Audit — {r['url']}","",f"**Score: {r['score']}/100** · status {r['status']} · {r['ms']}ms · {r['words']} words","",
           f"- Title: {r['title']}","- Schema: "+(", ".join(r["schema"]) or "none"),"",
           "| Check | Result | Detail |","|---|---|---|"]
    for x in r["checks"]:
        lines.append(f"| {x['check']} | {'✅' if x['pass'] else '❌'} | {cell(x['detail'])} |")
    lines+=["","## Fix list (priority)"]
    lines+=[f"- **{x['check']}**: {x['fix']}" for x in r["fixes"]] or ["- No fixes needed 🎉"]
    lines+=["","_PixelRank uses free public sources only: the site's own public pages and headers. Paid volume/backlink data is not included — use Google Search Console (free, for your own site) for that._"]
    return "\n".join(lines)

SUFFIXES={
    "en":["how","best","vs","price","guide","tutorial","pdf","free"],
    "bn":["কিভাবে","সেরা","বনাম","দাম","গাইড","ফ্রি"],
    "hi":["कैसे","सबसे अच्छा","बनाम","कीमत","गाइड","मुफ्त"],
    "es":["cómo","mejor","vs","precio","guía","gratis"],
    "fr":["comment","meilleur","vs","prix","guide","gratuit"],
    "de":["wie","beste","vs","preis","anleitung","kostenlos"],
    "pt":["como","melhor","vs","preço","guia","grátis"],
    "id":["cara","terbaik","vs","harga","panduan","gratis"],
    "ar":["كيف","أفضل","مقابل","سعر","دليل","مجاني"],
}

def keywords(seed, lang="en"):
    out=[]
    base_url="https://suggestqueries.google.com/complete/search?client=firefox&ie=utf-8&oe=utf-8&hl="+urllib.parse.quote(lang)+"&q="
    words=SUFFIXES.get(lang.split("-")[0].lower(), [])
    for i, query in enumerate([seed]+[f"{seed} {w}" for w in words]):
        try:
            found=json.loads(fetch(base_url+urllib.parse.quote(query))["body"])[1]
            out+=found if i==0 else found[:5]
        except Exception: pass
    seen={}
    for k in out: seen.setdefault(k.casefold(), k)
    return list(seen.values())

# intent words in English, Bangla (+ romanised), Hindi, Spanish, French, German, Portuguese, Indonesian, Arabic
INTENT=[
    ("question","how what why when where কিভাবে কীভাবে কেন কি কী কোথায় কখন kivabe keno kothay कैसे क्या क्यों कब कहाँ cómo qué dónde cuándo comment pourquoi où wie warum como onde quando bagaimana cara mengapa كيف لماذا متى أين"),
    ("comparison","vs versus alternative best সেরা বনাম ভালো বিকল্প sera bonam बनाम बेहतरीन विकल्प mejor alternativa meilleur beste alternative melhor terbaik أفضل مقابل بديل"),
    ("transactional","price buy free download pdf course দাম কিনুন ফ্রি ডাউনলোড কোর্স कीमत खरीदें मुफ्त precio comprar gratis descargar curso prix acheter gratuit preis kaufen kostenlos preço baixar grátis harga beli unduh سعر شراء مجاني تحميل"),
    ("local","local nearby কাছে কাছাকাছি kache पास नज़दीक cerca près nähe perto terdekat قريب"),
    ("navigational","login website official লগইন ওয়েবসাইট लॉगिन वेबसाइट iniciar connexion anmelden entrar masuk دخول"),
]
# for languages written without spaces, match anywhere in the phrase
INTENT_CJK=[("question","如何 怎么 什么 为什么 どう 方法 なぜ 방법"),("comparison","比较 对比 最好 おすすめ 比較 추천"),
            ("transactional","价格 购买 免费 下载 値段 無料 購入 가격 무료"),("local","附近 近く 근처"),("navigational","登录 官网 公式 로그인")]

def intent(keyword):
    text=unicodedata.normalize("NFC", keyword).casefold()
    # split "how-to" and "pricing/plans", and read "what's" as "what"
    tokens={re.sub(r"['’]s$", "", t.strip("?？!.,।؟¿¡\"'()")) for t in re.split(r"[\s\-/,]+", text)}
    if "near me" in text: return "local"
    for name, words in INTENT:
        if tokens & set(unicodedata.normalize("NFC", words).split()): return name
    for name, words in INTENT_CJK:
        if any(w in text for w in words.split()): return name
    return "informational"

def cluster(kws):
    groups={}
    for k in kws: groups.setdefault(intent(k),[]).append(k)
    return groups

# ---- crawl, HTML report
def sitemap_pages(site, limit):
    """Same-host page URLs from the sitemap (follows a sitemap index one level)."""
    try: base=urllib.parse.urlparse(ascii_url(site))
    except (ValueError, UnicodeError) as e: raise AuditError(f"could not crawl {site}: invalid URL ({e})")
    origin=f"{base.scheme}://{base.netloc}"
    robots=fetch(origin+"/robots.txt")
    declared=re.findall(r"^\s*sitemap:\s*(\S+)", robots["body"] if robots["status"]==200 else "", re.I|re.M)
    queue=[join(origin+"/", d) for d in declared[:3]] or [origin+"/sitemap.xml", origin+"/sitemap.xml.gz"]
    pages, seen, fetched = [site], {site.rstrip("/")}, 0
    while queue and len(pages)<limit and fetched<10:
        res=fetch(queue.pop(0)); fetched+=1
        if res["status"]!=200: continue
        locs=[html.unescape(re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", x, flags=re.S).strip())
              for x in re.findall(r"<loc>\s*(.*?)\s*</loc>", res["body"], re.S)]
        if "<sitemapindex" in res["body"]: queue+=locs[:10]; continue
        for loc in locs:
            try: u=urllib.parse.urlparse(loc)
            except ValueError: continue
            if u.scheme in ("http","https") and _host(u.netloc)==_host(base.netloc) and loc.rstrip("/") not in seen:
                pages.append(loc); seen.add(loc.rstrip("/"))
                if len(pages)>=limit: break
    return pages

def crawl(site, limit=10):
    if "://" not in site: site="https://"+site
    reports, errors = [], []
    for page in sitemap_pages(site, limit):
        try: reports.append(audit(page))
        except AuditError as e: errors.append(str(e))
    return reports, errors

def summary_md(reports):
    lines=["| Page | Score | Words | Fixes |","|---|---:|---:|---:|"]
    lines+=[f"| {r['url']} | {r['score']} | {r['words']} | {len(r['fixes'])} |" for r in reports]
    counts={}
    for r in reports:
        for x in r["fixes"]: counts[x["check"]]=counts.get(x["check"],0)+1
    lines+=["","## Most common issues"]+[f"- {name}: {n}/{len(reports)} pages" for name, n in sorted(counts.items(), key=lambda i: -i[1])]
    return "\n".join(lines)

def report_html(reports):
    """Self-contained HTML report. Everything taken from the audited site is escaped."""
    e=lambda v: html.escape(str(v))
    out=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>PixelRank report</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:auto;padding:1rem;overflow-wrap:anywhere}',
         'table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ccc;padding:.4rem;text-align:left;vertical-align:top}',
         '.ok{color:#067647}.no{color:#b42318}</style><h1>PixelRank SEO report</h1>']
    for r in reports:
        out.append(f"<h2>{e(r['url'])}</h2><p><strong>Score {r['score']}/100</strong> · {r['words']} words · {r['ms']}ms</p>")
        out.append("<table><tr><th>Check</th><th>Result</th><th>Detail / fix</th></tr>")
        for x in r["checks"]:
            mark='<span class="ok">Pass</span>' if x["pass"] else '<span class="no">Fail</span>'
            fix="" if x["pass"] else f"<br><em>{e(x['fix'])}</em>"
            out.append(f"<tr><td>{e(x['check'])}</td><td>{mark}</td><td>{e(x['detail'])}{fix}</td></tr>")
        out.append("</table>")
    return "".join(out)+"</html>"

def save(path, reports, markdown):
    text=report_html(reports) if path.lower().endswith((".html",".htm")) else markdown
    with open(path,"w",encoding="utf-8") as f: f.write(text)

def main():
    ap=argparse.ArgumentParser(prog="pixelrank"); sub=ap.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("audit"); a.add_argument("url"); a.add_argument("--json",action="store_true"); a.add_argument("--out"); a.add_argument("--fail-under",type=int)
    cr=sub.add_parser("crawl"); cr.add_argument("url"); cr.add_argument("--pages",type=int,default=10,choices=range(1,51),metavar="1-50"); cr.add_argument("--out"); cr.add_argument("--fail-under",type=int)
    cmp_=sub.add_parser("compare"); cmp_.add_argument("urls",nargs="+")
    k=sub.add_parser("keywords"); k.add_argument("seed"); k.add_argument("--lang",default="en")
    cl=sub.add_parser("cluster"); cl.add_argument("keywords",nargs="+")
    args=ap.parse_args()
    # Windows consoles may not be UTF-8; don't crash on the report's emoji
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.cmd=="audit":
        try: r=audit(args.url)
        except AuditError as e: sys.exit(f"pixelrank: {e}")
        md=report_md(r)
        if args.out: save(args.out,[r],md)
        print(json.dumps(r,indent=2,ensure_ascii=False) if args.json else md)
        if args.fail_under is not None and r["score"]<args.fail_under: sys.exit(2)
    elif args.cmd=="crawl":
        try: reports, errors = crawl(args.url, args.pages)
        except AuditError as e: sys.exit(f"pixelrank: {e}")
        for msg in errors: print(f"pixelrank: {msg}", file=sys.stderr)
        if not reports: sys.exit(1)
        md=summary_md(reports); print(md)
        if args.out: save(args.out,reports,"\n\n".join([md]+[report_md(r) for r in reports]))
        if args.fail_under is not None and min(r["score"] for r in reports)<args.fail_under: sys.exit(2)
    elif args.cmd=="compare":
        rows=[]
        for u in args.urls:
            try: rows.append(audit(u))
            except AuditError as e: print(f"pixelrank: {e}", file=sys.stderr)
        if not rows: sys.exit(1)
        print("| Site | Score | Words | Schema | Fixes |"); print("|---|---:|---:|---|---:|")
        for r in rows: print(f"| {r['url']} | {r['score']} | {r['words']} | {', '.join(r['schema']) or '-'} | {len(r['fixes'])} |")
        for r in rows: print("\n"+report_md(r))
    elif args.cmd=="keywords":
        kws=keywords(args.seed,args.lang)
        print(f"# PixelRank Keywords: {args.seed} ({len(kws)}, Google Suggest)\n")
        for g,items in cluster(kws).items():
            print(f"## {g}"); [print("- "+i) for i in items]; print()
        print("_Search volume and difficulty are paid data and are not invented here. Prioritise with Search Console and your own judgement._")
    elif args.cmd=="cluster":
        for g,items in cluster(args.keywords).items():
            print(f"## {g}"); [print("- "+i) for i in items]

if __name__=="__main__": main()
