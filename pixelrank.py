#!/usr/bin/env python3
"""PixelRank — free, legal SEO audits from public signals only.

No paid data, no API key, no bypass. Sources: the target site's own public
pages (robots.txt / sitemap.xml / llms.txt / HTML / headers) plus public
autocomplete (Google Suggest). Python standard library only.
Commands: audit, compare, keywords, cluster
"""
import argparse, json, re, sys, time, urllib.parse, urllib.request, urllib.error
from html.parser import HTMLParser

UA = "Mozilla/5.0 (compatible; PixelRank/1.0; +own-site-audit)"

def fetch(url, timeout=20):
    r=_fetch_urllib(url, timeout)
    c=_fetch_curl(url, timeout)
    return c if len(c["body"])>len(r["body"]) else r

def _fetch_curl(url, timeout=20):
    import subprocess
    t0=time.time()
    try:
        out=subprocess.run(["curl","-sL","-A",UA,"-D","-","-w","\n__STATUS__%{http_code}","--max-time",str(timeout),url],
                           capture_output=True,timeout=timeout+5)
        txt=out.stdout.decode("utf-8","ignore")
        body,_,st=txt.rpartition("\n__STATUS__")
        headers={}
        if "\r\n\r\n" in body:
            head,body=body.rsplit("\r\n\r\n",1) if body.startswith("HTTP/") else ("",body)
            # last header block only
            blocks=[b for b in txt.split("\r\n\r\n") if b.startswith("HTTP/")]
            if blocks:
                for line in blocks[-1].splitlines()[1:]:
                    if ":" in line:
                        k,v=line.split(":",1); headers[k.strip()]=v.strip()
                body=txt.split("\r\n\r\n")[-1].rpartition("\n__STATUS__")[0]
        return {"url":url,"status":int(st or 0),"headers":headers,"body":body,"ms":round((time.time()-t0)*1000)}
    except Exception as e:
        return {"url":url,"status":0,"headers":{},"body":"","ms":round((time.time()-t0)*1000),"error":str(e)}

def _fetch_urllib(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Encoding": "identity"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try: body = r.read(2_000_000)
            except Exception as e: body = getattr(e, "partial", b"") or b""
            return {"url": r.geturl(), "status": r.status, "headers": dict(r.headers),
                    "body": body.decode("utf-8", "ignore"), "ms": round((time.time()-t0)*1000)}
    except urllib.error.HTTPError as e:
        return {"url": url, "status": e.code, "headers": dict(e.headers or {}),
                "body": e.read(200_000).decode("utf-8", "ignore") if e.fp else "", "ms": round((time.time()-t0)*1000)}
    except Exception as e:
        return {"url": url, "status": 0, "headers": {}, "body": "", "ms": round((time.time()-t0)*1000), "error": str(e)}

class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.title=""; self._t=False; self.meta={}; self.links=[]
        self.h1=[]; self.h2=0; self.imgs=0; self.imgs_no_alt=0; self.jsonld=[]; self._j=False; self._jb=""
        self.text=[]; self.canonical=""; self.lang=""
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=="html": self.lang=a.get("lang","")
        if tag=="title": self._t=True
        if tag=="meta":
            k=a.get("name") or a.get("property")
            if k: self.meta[k.lower()]=a.get("content","")
        if tag=="link" and a.get("rel")=="canonical": self.canonical=a.get("href","")
        if tag=="a" and a.get("href"): self.links.append(a["href"])
        if tag=="h1": self._h1=True
        if tag=="h2": self.h2+=1
        if tag=="img":
            self.imgs+=1
            if not a.get("alt"): self.imgs_no_alt+=1
        if tag=="script" and a.get("type")=="application/ld+json": self._j=True; self._jb=""
    def handle_endtag(self, tag):
        if tag=="title": self._t=False
        if tag=="h1": self._h1=False
        if tag=="script" and self._j:
            self._j=False
            try: self.jsonld.append(json.loads(self._jb))
            except Exception: self.jsonld.append({"_invalid": True})
    def handle_data(self, d):
        if self._t: self.title+=d
        if getattr(self,"_h1",False): self.h1.append(d.strip())
        if self._j: self._jb+=d
        if d.strip(): self.text.append(d.strip())

def audit(url):
    if not url.startswith("http"): url="https://"+url
    base=urllib.parse.urlparse(url); origin=f"{base.scheme}://{base.netloc}"
    home=fetch(url); p=P()
    try: p.feed(home["body"])
    except Exception: pass
    robots=fetch(origin+"/robots.txt"); sitemap=fetch(origin+"/sitemap.xml"); llms=fetch(origin+"/llms.txt")
    host=base.netloc
    internal=[l for l in p.links if l.startswith("/") or host in l]
    external=[l for l in p.links if l.startswith("http") and host not in l]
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
    c("One H1", len([h for h in p.h1 if h])==1, f"{len(p.h1)}: {p.h1[:2]}", "Exactly one clear H1")
    c("H2 structure", p.h2>=2, f"{p.h2} H2", "Add H2 sections matching search intent")
    c("JSON-LD schema", bool(schema_types) and "INVALID" not in schema_types, ", ".join(schema_types) or "none", "Add WebSite/Organization/FAQ schema matching real content")
    c("robots.txt", robots["status"]==200, str(robots["status"]), "Add robots.txt with sitemap line")
    c("Sitemap in robots", "sitemap" in robots["body"].lower(), "yes" if "sitemap" in robots["body"].lower() else "no", "Add Sitemap: line to robots.txt")
    c("sitemap.xml", sitemap["status"]==200 and "<url" in sitemap["body"], f"status {sitemap['status']}, urls {sitemap['body'].count('<url>')}", "Publish sitemap.xml")
    c("llms.txt (AI visibility)", llms["status"]==200 and len(llms["body"])>50, f"status {llms['status']}", "Add llms.txt: what site is + key pages")
    ai_bots=["GPTBot","OAI-SearchBot","PerplexityBot","ClaudeBot","Google-Extended"]
    blocked=[b for b in ai_bots if re.search(rf"user-agent:\s*{re.escape(b)}[^#]*?disallow:\s*/\s*$", robots["body"], re.I|re.M|re.S)]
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
    for suffix in [" how"," best"," vs"," price"," bangla"," bd"," pdf"," free"]:
        try:
            d=json.loads(fetch("https://suggestqueries.google.com/complete/search?client=firefox&hl="+lang+"&q="+urllib.parse.quote(seed+suffix))["body"])
            out+=d[1][:5]
        except Exception: pass
    seen=[]; 
    for k in out:
        if k.lower() not in [s.lower() for s in seen]: seen.append(k)
    return seen

INTENT=[("question",r"\b(how|what|why|kivabe|ki|keno)\b"),("comparison",r"\b(vs|versus|alternative|best)\b"),
        ("transactional",r"\b(price|buy|free|download|pdf|course|dam)\b"),("local",r"\b(bd|bangladesh|dhaka|bangla)\b"),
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
    if args.cmd=="audit":
        r=audit(args.url); md=report_md(r)
        if args.out: open(args.out,"w").write(md)
        print(json.dumps(r,indent=2,ensure_ascii=False) if args.json else md)
    elif args.cmd=="compare":
        rows=[audit(u) for u in args.urls]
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
