#!/usr/bin/env python3
"""PixelRank — free, legal SEO audits from public signals only.

No paid data, no API key, no bypass. Sources: the target site's own public
pages (robots.txt / sitemap.xml / llms.txt / HTML / headers) plus public
autocomplete (Google Suggest). Python standard library only.
Commands: audit, compare, keywords, cluster
"""
import argparse, json, re, subprocess, sys, time, urllib.parse, urllib.request, urllib.error
from html.parser import HTMLParser

UA = "Mozilla/5.0 (compatible; PixelRank/1.0; +own-site-audit)"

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
        txt, _, meta = out.stdout.decode("utf-8", "ignore").rpartition("\n__META__")
        status, _, final = meta.partition(" ")
        headers = {}
        # skip every header block (redirects, proxy CONNECT); keep the last one
        while txt.startswith("HTTP/"):
            m = re.search(r"\r?\n\r?\n", txt)
            if not m: break
            head, txt = txt[:m.start()], txt[m.end():]
            headers = {k.strip(): v.strip() for k, v in
                       (line.split(":", 1) for line in head.splitlines()[1:] if ":" in line)}
        return {"url": final or url, "status": int(status or 0), "headers": headers, "body": txt.removeprefix("\ufeff"),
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
                    "body": body.decode("utf-8-sig", "ignore"), "ms": round((time.time()-t0)*1000)}
    except urllib.error.HTTPError as e:
        return {"url": url, "status": e.code, "headers": dict(e.headers or {}),
                "body": e.read(200_000).decode("utf-8", "ignore") if e.fp else "", "ms": round((time.time()-t0)*1000)}
    except Exception as e:
        return {"url": url, "status": 0, "headers": {}, "body": "", "ms": round((time.time()-t0)*1000), "error": str(e)}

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
        if tag in self.SKIP: self._skip.append(tag)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in self.SKIP: self._skip.pop()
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
    return netloc.lower().removeprefix("www.")

class AuditError(Exception):
    pass

def audit(url):
    if "://" not in url: url="https://"+url
    base=urllib.parse.urlparse(url); origin=f"{base.scheme}://{base.netloc}"
    home=fetch(url); p=P()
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
        for loc in declared[:3]:
            found=fetch(urllib.parse.urljoin(origin+"/", loc))
            if is_sitemap(found): sitemap=found; break
    words=len(" ".join(p.text).split())
    schema_types=[]
    for j in p.jsonld:
        items=j if isinstance(j,list) else [j]
        for it in items:
            if isinstance(it,dict):
                if it.get("_invalid"): schema_types.append("INVALID")
                elif it.get("@type"): schema_types.append(str(it["@type"]))
                for g in it.get("@graph",[]) if isinstance(it.get("@graph"),list) else []:
                    if isinstance(g,dict) and g.get("@type"): schema_types.append(str(g["@type"]))
    checks=[]
    def c(name, ok, detail, fix=""):
        checks.append({"check":name,"pass":bool(ok),"detail":detail,"fix":fix if not ok else ""})
    c("HTTPS", base.scheme=="https", base.scheme, "Serve over HTTPS")
    c("Status 200", home["status"]==200, str(home["status"]), "Fix homepage status")
    c("Title 30-65 chars", 30<=len(p.title.strip())<=65, f"{len(p.title.strip())}: {p.title.strip()[:80]}", "Title 50-60 chars, keyword first")
    desc=p.meta.get("description","")
    c("Meta description 70-170", 70<=len(desc)<=170, f"{len(desc)} chars", "Write 120-160 char description")
    c("Canonical", bool(p.canonical), p.canonical or "missing", "Add self canonical")
    c("Robots meta indexable", "noindex" not in p.meta.get("robots","").lower(), p.meta.get("robots","(none)"), "Remove noindex if launch ready")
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
    lines=[f"# PixelRank SEO Audit — {r['url']}","",f"**Score: {r['score']}/100** · status {r['status']} · {r['ms']}ms · {r['words']} words","",
           f"- Title: {r['title']}","- Schema: "+(", ".join(r["schema"]) or "none"),"",
           "| Check | Result | Detail |","|---|---|---|"]
    for x in r["checks"]:
        lines.append(f"| {x['check']} | {'✅' if x['pass'] else '❌'} | {x['detail']} |")
    lines+=["","## Fix list (priority)"]
    lines+=[f"- **{x['check']}**: {x['fix']}" for x in r["fixes"]] or ["- No fixes needed 🎉"]
    lines+=["","_PixelRank uses free public sources only: the site's own public pages and headers. Paid volume/backlink data is not included — use Google Search Console (free, for your own site) for that._"]
    return "\n".join(lines)

def keywords(seed, lang="en"):
    out=[]
    u="https://suggestqueries.google.com/complete/search?client=firefox&hl="+lang+"&q="+urllib.parse.quote(seed)
    try:
        d=json.loads(fetch(u)["body"]); out+=d[1]
    except Exception: pass
    for suffix in [" how"," best"," vs"," price"," guide"," tutorial"," pdf"," free"]:
        try:
            d=json.loads(fetch("https://suggestqueries.google.com/complete/search?client=firefox&hl="+lang+"&q="+urllib.parse.quote(seed+suffix))["body"])
            out+=d[1][:5]
        except Exception: pass
    seen=[]; 
    for k in out:
        if k.lower() not in [s.lower() for s in seen]: seen.append(k)
    return seen

INTENT=[("question",r"\b(how|what|why|when|where)\b"),("comparison",r"\b(vs|versus|alternative|best)\b"),
        ("transactional",r"\b(price|buy|free|download|pdf|course)\b"),("local",r"\b(near me|local|nearby)\b"),
        ("navigational",r"\b(login|website|official)\b")]
def cluster(kws):
    groups={}
    for k in kws:
        g="informational"
        for name,pat in INTENT:
            if re.search(pat,k.lower()): g=name; break
        groups.setdefault(g,[]).append(k)
    return groups

def main():
    ap=argparse.ArgumentParser(prog="pixelrank"); sub=ap.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("audit"); a.add_argument("url"); a.add_argument("--json",action="store_true"); a.add_argument("--out")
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
        if args.out:
            with open(args.out,"w",encoding="utf-8") as f: f.write(md)
        print(json.dumps(r,indent=2,ensure_ascii=False) if args.json else md)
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
