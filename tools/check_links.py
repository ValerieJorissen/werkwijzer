"""Nachtelijke linkcontrole. Haalt dode vacatures uit index.html en schrijft linkcheck/rapport.json.
Draait in GitHub Actions (daar zijn de vacaturesites wel bereikbaar)."""
import json, re, ssl, sys, time, random, datetime, urllib.request, urllib.parse, urllib.error, http.cookiejar, concurrent.futures as cf

PAD = "index.html"
h = open(PAD, encoding="utf-8").read()
m = re.search(r'(<script type="application/json" id="vacaturedata">)(.*?)(</script>)', h, re.S)
data = json.loads(m.group(2).replace("<\\/", "</"))
V = data["vacatures"]
VANDAAG = datetime.date.today().isoformat()
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
DICHT = re.compile(r"(vacature is (gesloten|vervuld|verlopen)|deze vacature is (niet meer|offline|gesloten|verlopen)|niet (meer|langer) beschikbaar|"
    r"no longer (available|accepting applications|open)|not currently accepting applications|this (job|position|vacancy) (has expired|is closed|has been filled|is no longer)|"
    r"position has been filled|job (posting )?(has expired|is closed)|sollicitatietermijn is verstreken|helaas,? (deze|de) vacature)", re.I)
OVERZICHT = {"", "vacatures", "vacature", "jobs", "job", "careers", "career", "werken-bij", "werkenbij", "en", "nl", "en-us", "nl-nl", "search", "zoeken", "404", "not-found"}

def check(v):
    u = v["url"]
    r = {"id": v["id"], "org": v.get("org"), "titel": v.get("titel"), "url": u}
    if v.get("sluit") and str(v["sluit"]) < VANDAAG:
        r.update(oordeel="dood", reden="sluitingsdatum " + str(v["sluit"]) + " is voorbij"); return r
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.8"})
    body, eind, st = "", u, 0
    for poging in range(3):   # bij 'te veel verzoeken' (429) of een hapering even wachten en opnieuw proberen
        try:
            with op.open(req, timeout=30) as resp:
                st, eind = resp.status, resp.geturl(); body = resp.read(800000).decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            st = e.code
        except Exception as e:
            st = -1; fout = type(e).__name__
        if st not in (429, -1, 502, 503): break
        time.sleep(8 + 12 * poging + random.random() * 5)
    if st == -1:
        r.update(oordeel="twijfel", reden="niet bereikbaar: " + fout); return r
    r["status"], r["eind"] = st, eind
    if st in (404, 410):
        r.update(oordeel="dood", reden=f"pagina bestaat niet (HTTP {st})"); return r
    if st >= 400:
        r.update(oordeel="twijfel", reden=f"site blokkeert de controle (HTTP {st})"); return r
    a, b = urllib.parse.urlparse(u), urllib.parse.urlparse(eind)
    ap, bp = a.path.strip("/"), b.path.strip("/")
    if (a.netloc.lower(), ap) != (b.netloc.lower(), bp) and ap and (bp.lower() in OVERZICHT or len(bp) < len(ap) * 0.5) and not b.query.lower().count("id"):
        r.update(oordeel="dood", reden="stuurt door naar overzicht/homepage: " + eind); return r
    tekst = re.sub(r"<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", body, flags=re.S | re.I)
    tekst = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tekst))
    d = DICHT.search(tekst)
    if d:
        r.update(oordeel="dood", reden="pagina zegt: " + d.group(0)); return r
    if len(tekst) < 300:
        r.update(oordeel="twijfel", reden="pagina laadt via JavaScript, inhoud niet te controleren"); return r
    r.update(oordeel="ok"); return r

# per website een eigen rij, zodat één site niet tegelijk tientallen verzoeken krijgt
from collections import defaultdict
groep = defaultdict(list)
for v in V: groep[urllib.parse.urlparse(v["url"]).netloc.lower()].append(v)
def rij(vs):
    uit = []
    for v in vs:
        uit.append(check(v)); time.sleep(1.5)
    return uit
with cf.ThreadPoolExecutor(16) as ex:
    res = {}
    for uit in ex.map(rij, groep.values()):
        for x in uit: res[x["id"]] = x
R = [res[v["id"]] for v in V]
dood = {x["id"] for x in R if x["oordeel"] == "dood"}
veilig = len(dood) <= max(25, len(V) * 0.3)   # noodrem: als ineens heel veel 'dood' lijkt, klopt er iets niet
if veilig and dood:
    data["vacatures"] = [v for v in V if v["id"] not in dood]
    s = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    open(PAD, "w", encoding="utf-8").write(h[:m.start(2)] + s + h[m.end(2):])
rapport = {"datum": VANDAAG, "gecontroleerd": len(R), "verwijderd": sorted(dood) if veilig else [],
    "noodrem": not veilig, "dood": [x for x in R if x["oordeel"] == "dood"], "twijfel": [x for x in R if x["oordeel"] == "twijfel"],
    "ok": sum(x["oordeel"] == "ok" for x in R)}
import os; os.makedirs("linkcheck", exist_ok=True)
json.dump(rapport, open("linkcheck/rapport.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{len(R)} gecontroleerd: {rapport['ok']} ok, {len(rapport['dood'])} dood, {len(rapport['twijfel'])} twijfel. Verwijderd: {len(rapport['verwijderd'])}" + (" (NOODREM: niets verwijderd)" if not veilig else ""))
