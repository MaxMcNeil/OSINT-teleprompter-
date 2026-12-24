"""Collecte multi-sources : presse, agences, GDELT, YouTube, X, Reddit, HN, recherche Google."""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime

import requests

from . import config, llm


@dataclass
class Source:
    id: str = ""
    kind: str = ""          # presse | gdelt | web | youtube | x | reddit | hn
    title: str = ""
    url: str = ""
    publisher: str = ""
    date: str = ""
    text: str = ""
    meta: dict = field(default_factory=dict)


def _get(url, **kw):
    kw.setdefault("timeout", 15)
    headers = {"User-Agent": config.UA}
    headers.update(kw.pop("headers", {}))
    try:
        return requests.get(url, headers=headers, **kw)
    except Exception:
        return None


def _run(jobs, workers=8):
    """jobs = [(fn, args...)] -> liste aplatie des résultats, erreurs ignorées."""
    out = []
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(j[0], *j[1:]) for j in jobs]
        for f in futs:
            try:
                out += f.result() or []
            except Exception as e:
                print(f"  ! collecte: {str(e)[:100]}")
    return out


# ---------------------------------------------------------------- Google News
def google_news(query, hl, gl, limit=8, fiab=None):
    url = (f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}"
           f"&hl={hl}&gl={gl}&ceid={gl}:{hl}")
    r = _get(url)
    if not r or r.status_code != 200:
        return []
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError:
        return []
    out = []
    for it in root.findall(".//item")[:limit]:
        title = (it.findtext("title") or "").strip()
        src = it.find("source")
        publisher = src.text.strip() if src is not None and src.text else ""
        if publisher and title.endswith(" - " + publisher):
            title = title[: -len(publisher) - 3]
        try:
            date = parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
        except Exception:
            date = ""
        meta = {"edition": f"{hl}-{gl}"}
        if fiab:
            meta["fiab"] = fiab
        out.append(Source(kind="presse", title=title, url=(it.findtext("link") or "").strip(),
                          publisher=publisher, date=date, meta=meta))
    return out


def press_sweep(sujet):
    jobs = []
    for d in config.TOP_PRESS:
        hl, gl = ("fr", "FR") if d.endswith(".fr") else ("en", "US")
        jobs.append((google_news, f"{sujet} site:{d}", hl, gl, 3, "haute"))
    return _run(jobs, workers=8)


# ---------------------------------------------------------------- Flux hors grands médias (catalogue World Monitor)
def flux_monde(sujet, queries, limit=25):
    from . import flux_monde as FM
    out = []
    for a in FM.cherche([sujet] + list(queries or []), _get, limit):
        out.append(Source(kind="presse", title=a["titre"], url=a["url"], publisher=a["nom"], date=a["date"],
                          meta={"via": "flux-monde", "resume": a["desc"]}))
    return out


# ---------------------------------------------------------------- Bing Actualités (liens directs)
def bing_news(query, mkt="fr-FR", limit=12):
    """Flux RSS de Bing Actualités : le lien réel de l'article est dans le paramètre url=, pas de redirection à décoder."""
    r = _get("https://www.bing.com/news/search",
             params={"q": query, "format": "rss", "mkt": mkt, "setlang": mkt[:2]})
    if not r or r.status_code != 200:
        print(f"  ! bing_news: statut {getattr(r, 'status_code', 'erreur')}")
        return []
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError:
        return []
    out = []
    for it in root.findall(".//item")[:limit]:
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        if "apiclick" in link or "bing.com/news" in link:
            real = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [""])[0]
            link = urllib.parse.unquote(real) if real else ""
        if not title or not link.startswith("http"):
            continue
        publisher = ""
        for ch in it:                      # <News:Source> : l'espace de noms change à chaque requête
            if ch.tag.split("}")[-1] == "Source" and ch.text:
                publisher = ch.text.strip()
        try:
            date = parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
        except Exception:
            date = ""
        host = urllib.parse.urlparse(link).netloc.replace("www.", "")
        out.append(Source(kind="presse", title=title, url=link, publisher=publisher or host, date=date,
                          text=re.sub(r"<[^>]+>", " ", it.findtext("description") or "").strip(),
                          meta={"edition": mkt, "via": "bing"}))
    return out


# ---------------------------------------------------------------- GDELT
_VIDES = set("the and for with from that this into over after about what when where which while their there those these than then "
             "will would could should have has had been being are was were not but who whom whose how why its it's".split())


GDELT_SATURE = threading.Event()     # refus persistant : les requêtes suivantes du run sont sautées (le temps d'écrire d'abord)


def _mots_gdelt(query):
    return [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", query) if len(w) > 2 and w.lower() not in _VIDES]


def gdelt(query, limit=40):
    """GDELT DOC 2.0 (24/12/2026 : « pas de réponse » — diagnostic sur un runner GitHub : HTTP 429 « une requête toutes les
    5 s » dès la 1re requête, car l'adresse IP du runner est PARTAGÉE avec d'autres dépôts ; et une requête en français
    renvoie « {} » car GDELT cherche dans les traductions ANGLAISES de la presse mondiale). Donc : mots-clés ANGLAIS courts
    (3 à 5 mots), nouvel essai patient sur 429 / 5xx / coupure (8 → 25 s), requête raccourcie si zéro article, et un
    journal clair (plus jamais de silence)."""
    mots = _mots_gdelt(query)[:5]
    if len(mots) < 1:
        return []
    essais_mots = [mots] + ([mots[:3]] if len(mots) > 3 else []) + ([mots[:2]] if len(mots) > 2 else [])
    attente = [8, 15, 25]
    codes = []
    for ms in essais_mots:
        params = {"query": " ".join(ms), "mode": "artlist", "maxrecords": limit, "format": "json", "sort": "hybridrel"}
        for k in range(len(attente) + 1):
            r = _get("https://api.gdeltproject.org/api/v2/doc/doc", params=params, timeout=40)
            code = r.status_code if r is not None else "coupure"
            if code == 200:
                try:
                    arts = (r.json() or {}).get("articles", []) if r.text.strip().startswith("{") else []
                except Exception:
                    arts = []
                if not arts:
                    codes.append("0 article")
                    break                                  # requête plus courte
                out = []
                for a in arts:
                    d = a.get("seendate", "")
                    date = f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 else ""
                    out.append(Source(kind="gdelt", title=a.get("title", ""), url=a.get("url", ""),
                                      publisher=a.get("domain", ""), date=date,
                                      meta={"pays": a.get("sourcecountry"), "langue": a.get("language")}))
                print(f"   gdelt « {' '.join(ms)} » : {len(out)} article(s)" + (f" (après {len(codes)} refus)" if codes else ""))
                return out
            codes.append(str(code))
            if k < len(attente):
                time.sleep(attente[k])
        else:
            print(f"   ! gdelt « {' '.join(ms)} » : toujours refusé ({', '.join(codes[-3:])}) — IP du serveur GitHub saturée chez GDELT")
            GDELT_SATURE.set()
            return []
    print(f"   gdelt « {' '.join(mots)} » : aucun article ({', '.join(codes[-3:])})")
    return []


def _requetes_gdelt(sujet, queries):
    """Requêtes ANGLAISES pour GDELT : celles déjà en anglais, sinon le sujet traduit en mots-clés (1 appel IA)."""
    en = [q for q in [sujet] + list(queries) if q and q.isascii() and len(_mots_gdelt(q)) >= 2]
    if len(en) >= 2:
        return en[:3]
    try:
        from . import llm
        j = llm.ask_json("Translate this news topic into 3 short ENGLISH keyword queries for the GDELT news search "
                         "(3 to 5 words each, names and places kept, no quotes). Reply {\"queries\": [\"...\", \"...\", \"...\"]}\n\n"
                         f"Topic: {sujet}\nRelated searches: {' | '.join(list(queries)[:6])}", temperature=0.2)
        en += [str(q) for q in (j.get("queries") or []) if str(q).isascii()]
    except Exception as e:  # noqa: BLE001
        print(f"   ! gdelt : requêtes anglaises non traduites ({str(e)[:80]})")
    return en[:3]


# ---------------------------------------------------------------- YouTube
# Plusieurs clés : secrets YT_API_KEYS (séparées par virgule / espace / retour à la ligne) et/ou YT_API_KEY.
# Une clé dont le quota du jour est épuisé (403 quotaExceeded) est mise de côté et la suivante prend le relais.
_YT_DEAD = set()
_YT_CLIENTS = {}


def _yt_keys():
    raw = ",".join(os.getenv(n, "") for n in ("YT_API_KEYS", "YT_API_KEY", "YOUTUBE_API_KEYS", "YOUTUBE_API_KEYS_PLUS")).replace("\n", ",").replace(" ", ",")
    return [k for k in dict.fromkeys(x.strip() for x in raw.split(",")) if k]


def _yt_exec(make_request):
    """Exécute make_request(client) en passant à la clé suivante si le quota est épuisé."""
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    keys = _yt_keys()
    last = None
    for i, k in enumerate(keys):
        if k in _YT_DEAD:
            continue
        if k not in _YT_CLIENTS:
            _YT_CLIENTS[k] = build("youtube", "v3", developerKey=k, cache_discovery=False)
        try:
            return make_request(_YT_CLIENTS[k]).execute()
        except HttpError as e:
            last = e
            msg = str(e)
            if e.resp.status in (403, 429) and any(x in msg for x in ("quota", "Quota", "dailyLimit", "rateLimit")):
                print(f"  YouTube : quota de la clé {i + 1}/{len(keys)} épuisé → clé suivante")
                _YT_DEAD.add(k)
                continue
            if e.resp.status in (400, 403) and ("API key" in msg or "keyInvalid" in msg or "has not been used" in msg):
                print(f"  YouTube : clé {i + 1}/{len(keys)} refusée → clé suivante")
                _YT_DEAD.add(k)
                continue
            raise
    raise last or RuntimeError("aucune clé YouTube utilisable")


def youtube(query, hl, n=8):
    if not _yt_keys():
        return []
    ids = []
    for order in ("relevance", "viewCount"):
        r = _yt_exec(lambda yt: yt.search().list(q=query, part="id", maxResults=n, order=order,
                                                 type="video", relevanceLanguage=hl))
        ids += [i["id"]["videoId"] for i in r.get("items", [])]
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    res = _yt_exec(lambda yt: yt.videos().list(id=",".join(ids[:50]), part="snippet,statistics"))
    out = []
    for it in res.get("items", []):
        sn, st = it["snippet"], it.get("statistics", {})
        out.append(Source(
            kind="youtube", title=sn["title"], publisher=sn["channelTitle"],
            url=f"https://www.youtube.com/watch?v={it['id']}", date=sn["publishedAt"][:10],
            text=f"{sn['title']}. {sn.get('description', '')[:600]}",
            meta={"vues": int(st.get("viewCount", 0)), "video_id": it["id"], "fiab": "faible"}))
    return out


def _iso_minutes(d):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    h, mi, se = (int(x or 0) for x in m.groups())
    return h * 60 + mi + (1 if se >= 30 else 0)


def youtube_top(queries, hl, n=15):
    """Vidéos candidates triées par AUDIENCE : recherche par nombre de vues + stats complètes. Retourne une liste de dicts."""
    if not _yt_keys():
        return []
    ids = []
    # 23/12/2026 : la requête courte (« Vastaamo cyberattaque Kivimäki banlieue parisienne ») était trop précise → 0 vidéo.
    # On ajoute son NOYAU (2 premiers mots : le nom de l'affaire), puis, si c'est encore maigre, la recherche toutes langues
    # (une affaire étrangère a souvent ses vidéos les plus vues en anglais : utile pour l'analyse titres / miniatures).
    noyau = []
    for q in queries[:1]:
        m = q.split()
        if len(m) > 2:
            noyau.append(" ".join(m[:2]))
        noms = [w for w in m if w[:1].isupper() and len(w) > 3]          # noms propres : « Vastaamo », « Kivimäki »
        if noms:
            noyau.append(" ".join(noms[:2]))
    qs = list(dict.fromkeys([q for q in queries if q] + noyau))
    for langue in (hl, None):
        for q in qs:
            for order in ("viewCount", "relevance"):
                try:
                    kw = {"relevanceLanguage": langue} if langue else {}
                    r = _yt_exec(lambda yt: yt.search().list(q=q, part="id", maxResults=n, order=order, type="video", **kw))
                    ids += [i["id"]["videoId"] for i in r.get("items", [])]
                except Exception as e:
                    print(f"  ! youtube_top: {str(e)[:80]}")
        if len(set(ids)) >= 12:
            break
    ids = list(dict.fromkeys(ids))[:50]
    print(f"   YouTube (analyse concurrence) : {len(ids)} vidéo(s) candidate(s) pour {qs}")
    if not ids:
        return []
    res = _yt_exec(lambda yt: yt.videos().list(id=",".join(ids), part="snippet,statistics,contentDetails"))
    out = []
    for it in res.get("items", []):
        sn, st = it["snippet"], it.get("statistics", {})
        out.append({"id": it["id"], "titre": sn["title"], "chaine": sn["channelTitle"], "date": sn["publishedAt"][:10],
                    "vues": int(st.get("viewCount", 0)), "duree_min": _iso_minutes(it.get("contentDetails", {}).get("duration")),
                    "description": sn.get("description", "")[:300], "url": f"https://www.youtube.com/watch?v={it['id']}"})
    return sorted(out, key=lambda v: -v["vues"])


def transcript(video_id, langs):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi as Y
        if hasattr(Y, "get_transcript"):
            return " ".join(p["text"] for p in Y.get_transcript(video_id, languages=langs))
        return " ".join(s.text for s in Y().fetch(video_id, languages=langs))
    except Exception:
        return ""


# ---------------------------------------------------------------- X / Reddit / HN
def x_posts(query, n=20):
    tok = os.getenv("X_BEARER_TOKEN")
    if not tok:
        return []
    r = _get("https://api.x.com/2/tweets/search/recent",
             params={"query": f"{query} -is:retweet", "max_results": max(10, min(n, 100)),
                     "tweet.fields": "created_at,public_metrics", "expansions": "author_id",
                     "user.fields": "username"},
             headers={"Authorization": f"Bearer {tok}"})
    if not r or r.status_code != 200:
        print(f"  ! X API: {getattr(r, 'status_code', 'erreur')} (plan payant requis)")
        return []
    j = r.json()
    users = {u["id"]: u["username"] for u in j.get("includes", {}).get("users", [])}
    out = []
    for t in j.get("data", []):
        u = users.get(t.get("author_id"), "i")
        out.append(Source(kind="x", title=t["text"][:120], text=t["text"], publisher=f"@{u}",
                          url=f"https://x.com/{u}/status/{t['id']}",
                          date=t.get("created_at", "")[:10],
                          meta={**t.get("public_metrics", {}), "fiab": "faible"}))
    return out


def reddit(query, n=10):
    r = _get("https://www.reddit.com/search.json",
             params={"q": query, "sort": "top", "t": "year", "limit": n})
    if not r or r.status_code != 200:
        return []
    out = []
    for c in r.json().get("data", {}).get("children", []):
        d = c["data"]
        out.append(Source(kind="reddit", title=d["title"], publisher=f"r/{d['subreddit']}",
                          url="https://www.reddit.com" + d["permalink"],
                          text=f"{d['title']}. {d.get('selftext', '')[:800]}",
                          date=time.strftime("%Y-%m-%d", time.gmtime(d["created_utc"])),
                          meta={"score": d.get("score"), "fiab": "faible"}))
    return out


def hackernews(query, n=10):
    r = _get("https://hn.algolia.com/api/v1/search", params={"query": query, "tags": "story", "hitsPerPage": n})
    if not r or r.status_code != 200:
        return []
    return [Source(kind="hn", title=h.get("title") or "", publisher="Hacker News",
                   url=h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                   date=(h.get("created_at") or "")[:10], meta={"fiab": "faible"})
            for h in r.json().get("hits", []) if h.get("title")]


# ---------------------------------------------------------------- Recherche Google (grounding Gemini)
def grounded(query):
    """Fait une vraie recherche Google via Gemini et récupère les URL citées."""
    prompt = (f"Recherche sur le web : {query}\n"
              "Donne les faits chiffrés, dates, noms, décisions et déclarations les plus solides, "
              "en citant les sites sources.")
    try:
        r = llm.ask(prompt, temperature=0.2, search=True, fatal=False)
    except Exception:              # pas de quota de recherche Google sur la clé : secours gratuit plus bas
        r = None
    out = []
    try:
        for c in r.candidates[0].grounding_metadata.grounding_chunks or []:
            if c.web and c.web.uri:
                out.append(Source(kind="web", title=c.web.title or "", url=c.web.uri,
                                  publisher=c.web.title or "", meta={"requete": query}))
    except Exception:
        pass
    if not out:                    # recherche Google intégrée sans quota / en panne : recherche web GRATUITE (Bing, DuckDuckGo)
        from . import websearch
        from urllib.parse import urlparse
        for x in websearch.chercher(query, n=8):
            pub = x["titre"].rsplit(" - ", 1)[1] if x["moteur"] == "Google Actualités" and " - " in x["titre"] \
                else urlparse(x["url"]).netloc.replace("www.", "")
            out.append(Source(kind="web", title=x["titre"], url=x["url"], publisher=pub, text=x["extrait"],
                              meta={"requete": query, "extrait": x["extrait"][:400], "moteur": x["moteur"]}))
    return out


# ---------------------------------------------------------------- Requêtes
def expand_queries(sujet, these, lang_nom, avoid=(), n=None):
    n = n or config.N_QUERIES
    p = (f"Sujet : {sujet}\nThèse / angle : {these or '(aucune)'}\n\n"
         f"Génère {n} requêtes de recherche web courtes (2 à 7 mots), en {lang_nom} "
         "(dont 2 en anglais, et 1 dans la langue du pays au cœur du sujet s'il est différent), pour trouver : chiffres officiels, dates, décisions de justice, "
         "rapports, déclarations exactes, affaires, réactions sur X et forums, couverture "
         "internationale, contradictions et promesses non tenues, ET la valeur ajoutée : historique et chronologie (comment on en est arrivé là), "
         "précédents comparables (ici ou à l'étranger), qui finance / qui en profite, faits peu connus ou passés inaperçus, prévisions et scénarios d'experts. "
         f"Évite ces requêtes déjà faites : {list(avoid)[:20]}.\n"
         "Réponds en JSON : une liste de chaînes.")
    try:
        j = llm.ask_json(p, temperature=0.6)
    except RuntimeError as e:      # délai global dépassé, etc. : on continue avec le sujet brut
        print(f"   ! requêtes non générées ({str(e)[:80]})")
        j = None
    if isinstance(j, dict):        # {"requetes": [...]} au lieu d'une liste
        j = next((v for v in j.values() if isinstance(v, list)), [])
    qs = [q.strip() for q in (j or []) if isinstance(q, str) and q.strip() and q.strip() not in avoid]
    return qs[:n] or ([sujet] if not avoid else [])


def analyse_requete(sujet, these, lang_nom, titres=()):
    """Comprend la requête (souvent une longue phrase) : ce qu'elle veut démontrer, son raisonnement, ses cibles,
    puis la décompose en POINTS distincts pour qu'aucun ne soit oublié.
    Retourne {"court", "points": [{"id","intitule","requetes"}], "demontrer", "raisonnement", "cibles"}."""
    long = len(sujet.split()) > 25
    revue = ("" if not titres else
             f"\nMODE REVUE DE PRESSE : la requête liste {len(titres)} titres d'actualité. Crée EXACTEMENT un point par titre, dans le même ordre "
             "(intitulé = l'affaire du titre, reformulée nettement), et cherche les LIENS entre ces affaires pour \"demontrer\" et \"raisonnement\".\n")
    p = f"""{revue}REQUÊTE DE L'UTILISATEUR (lis-la ENTIÈREMENT, jusqu'au dernier mot) :
\"\"\"{sujet}\"\"\"
THÈSE / ANGLE DONNÉ À PART : {these or '(aucune : déduis-la de la requête)'}

Tu prépares un live d'analyse et d'investigation. Avant tout, COMPRENDS la requête comme un rédacteur en chef :
1. "demontrer" : en une phrase directe, ce que l'auteur veut prouver au public (sa thèse, même implicite), dans SES termes, sans l'adoucir.
2. "raisonnement" : la chaîne logique de la requête, 2 à 6 étapes courtes dans l'ordre (ex. cause -> mécanisme -> conséquence -> responsables).
   Repère les liens « à cause de », « donc », « alors que », « pendant que », les contradictions et sous-entendus.
3. "cibles" : personnes, institutions, entreprises ou politiques mis en cause.
4. "points" : {'4 à 8' if long else '2 à 6'} POINTS distincts qu'un live complet doit TOUS traiter (chaque affirmation, chaque personne,
   chaque reproche, chaque angle, même allusif). Ne reformule pas pour adoucir, ne supprime rien, ne fusionne pas deux idées différentes.
   Pour chaque point : un intitulé net (une phrase) et 3 ou 4 requêtes de recherche courtes (2 à 6 mots) : deux en {lang_nom},
   une en anglais, et UNE dans la langue du pays concerné si ce point vise surtout un pays d'une autre langue
   (arabe pour le monde arabe, italien pour l'Italie, persan, russe, hébreu, espagnol, etc.), visant des FAITS vérifiables (chiffres, dates, décisions, déclarations, documents, enquêtes) — pas des opinions.
5. "court" : 3 à 6 mots (noms propres + thème) pour chercher sur YouTube/presse.
Réponds en JSON : {{"demontrer": str, "raisonnement": [str], "cibles": [str], "court": str,
"points": [{{"intitule": str, "requetes": [str, str, str, str]}}]}}
La requête peut être en français, arabe, italien, anglais ou autre : comprends-la dans sa langue. Rédige "demontrer", "raisonnement",
"cibles" et les intitulés en {lang_nom}. Aucun sujet n'est tabou : ne refuse pas, n'édulcore pas, quel que soit le pays, la religion,
le dirigeant ou l'institution visés."""
    out = {"court": sujet if len(sujet.split()) <= 8 else " ".join(sujet.split()[:8]), "points": [],
           "demontrer": "", "raisonnement": [], "cibles": []}
    j = None
    for temp in (0.2, 0.4):
        try:
            j = llm.ask_json(p, temperature=temp)
        except RuntimeError as e:
            print(f"   ! analyse de la requête indisponible ({str(e)[:80]})")
            return out
        if isinstance(j, dict) and isinstance(j.get("points"), list) and j["points"]:
            break
    if not isinstance(j, dict):
        return out
    if isinstance(j.get("court"), str) and j["court"].strip():
        out["court"] = " ".join(j["court"].split())[:80]
    if isinstance(j.get("demontrer"), str):
        out["demontrer"] = " ".join(j["demontrer"].split())[:400]
    for k in ("raisonnement", "cibles"):
        v = j.get(k)
        if isinstance(v, list):
            out[k] = [" ".join(x.split())[:160] for x in v if isinstance(x, str) and x.strip()][:8]
    for k, pt in enumerate(j.get("points") if isinstance(j.get("points"), list) else [], 1):
        if not isinstance(pt, dict) or not isinstance(pt.get("intitule"), str) or not pt["intitule"].strip():
            continue
        qs = [q.strip() for q in (pt.get("requetes") if isinstance(pt.get("requetes"), list) else [])
              if isinstance(q, str) and q.strip()][:4]
        out["points"].append({"id": f"P{k}", "intitule": pt["intitule"].strip()[:300], "requetes": qs})
    out["points"] = out["points"][:8]
    return out


def collect_all(sujet, queries, lang, deep=False):
    hl, gl = lang["hl"], lang["gl"]
    editions = [(hl, gl)] + [e for e in config.EDITIONS if e != (hl, gl)]
    jobs = []
    if not deep:
        jobs += [(google_news, sujet, h, g, 10) for h, g in editions]
        jobs.append((press_sweep, sujet))
        jobs += [(youtube, sujet, hl), (x_posts, sujet), (reddit, sujet), (hackernews, sujet)]
        jobs.append((flux_monde, sujet, queries))
    mkts = [f"{hl}-{gl}"] + [m for m in ("en-US", "en-GB") if m != f"{hl}-{gl}"]
    if not deep:
        jobs += [(bing_news, sujet, m, 12) for m in mkts]
    for i, q in enumerate(queries):
        jobs.append((google_news, q, hl, gl, 6))
        jobs.append((bing_news, q, mkts[0], 8))
        if i < config.GROUNDED_MAX:
            jobs.append((grounded, q))
    jobs += [(youtube, q, hl) for q in queries[:2]]
    out = _run(jobs, workers=6)
    # GDELT séquentiel (limite de débit)
    for q in _requetes_gdelt(sujet, queries):
        if GDELT_SATURE.is_set():
            print("   gdelt : requêtes suivantes sautées (refus persistant), les autres sources suffisent")
            break
        out += gdelt(q)
        time.sleep(6)
    # liens directs avant liens Google News encodés : à titre égal, on garde l'adresse réelle
    out.sort(key=lambda x: "news.google.com" in x.url)
    from collections import Counter
    cnt = Counter((x.meta.get("via") if x.meta.get("via") in ("bing", "flux-monde") else x.kind) for x in out)
    print("   collecte brute :", ", ".join(f"{k} {v}" for k, v in cnt.most_common()))
    return out


# ---------------------------------------------------------------- Nettoyage
def _norm_title(t):
    return re.sub(r"\W+", " ", t.lower()).strip()[:70]


def dedupe(sources, known=()):
    seen_u, seen_t, out = set(known), set(), []
    for s in sources:
        u = s.url.split("#")[0]
        t = _norm_title(s.title)
        if not u or u in seen_u or (t and t in seen_t):
            continue
        seen_u.add(u)
        if t:
            seen_t.add(t)
        out.append(s)
    return out


def assign_ids(sources, start=1):
    for i, s in enumerate(sources, start):
        s.id = f"S{i}"
    return start + len(sources)


_gn_lock = threading.Lock()
_gn_stats = {"ok": 0, "ko": 0, "err": "", "t": 0.0, "stop": ""}
_gn_cache = {}
GN_TOTAL_S = float(os.getenv("GNEWS_TOTAL_S", "360"))   # temps total max consacré au décodage sur tout le run


def resolve_gnews(url):
    """Décode un lien Google News en adresse réelle. Un appel à la fois (Google bloque les rafales).
    Disjoncteur : ces appels sont faits un par un ; s'ils deviennent lents ou échouent trop, on arrête de décoder
    (le lien Google News reste utilisable) pour ne jamais bloquer la recherche ni l'écriture."""
    if "news.google.com" not in url:
        return url
    if url in _gn_cache:
        return _gn_cache[url]
    with _gn_lock:
        g = _gn_stats
        if url in _gn_cache:
            return _gn_cache[url]
        if not g["stop"]:
            n = g["ok"] + g["ko"]
            if g["ko"] >= 8 and g["ok"] == 0:
                g["stop"] = "aucun succès"
            elif n >= 12 and g["ok"] / n < 0.25:
                g["stop"] = "trop d'échecs"
            elif g["t"] > GN_TOTAL_S:
                g["stop"] = f"temps max {GN_TOTAL_S:.0f} s atteint"
            elif n >= 10 and g["t"] / n > 8:
                g["stop"] = "Google trop lent"
            if g["stop"]:
                print(f"   ! décodage des liens Google News arrêté ({g['stop']}) : liens gardés tels quels")
        if g["stop"]:
            return url
        t0 = time.monotonic()
        out = url
        try:
            from googlenewsdecoder import gnewsdecoder
            d = gnewsdecoder(url, interval=1)
            if (d.get("success") or d.get("status")) and str(d.get("decoded_url", "")).startswith("http"):   # "status" = anciennes versions
                g["ok"] += 1
                out = d["decoded_url"]
            else:
                g["err"] = str(d.get("message", d))[:100]
        except Exception as e:
            g["err"] = str(e)[:100]
        if out == url:
            g["ko"] += 1
        g["t"] += time.monotonic() - t0
        _gn_cache[url] = out
    return out


def reliability(s):
    host = urllib.parse.urlparse(s.url).netloc.lower()
    if s.kind in ("youtube", "x", "reddit", "hn"):
        return "faible"
    if any(host.endswith(d) for d in config.OFFICIAL_SUFFIX):
        return "haute"
    if any(host.endswith(d) or host.endswith("." + d) for d in config.TOP_PRESS):
        return "haute"
    return "moyenne"


def _domainlike(t):
    t = (t or "").strip()
    return not t or (" " not in t and "." in t and len(t) < 60)


def _fill_meta(s, meta):
    """Titre / date / média réels de la page quand la source n'avait que son nom de domaine (recherche Google intégrée)."""
    if not meta:
        return
    title = (getattr(meta, "title", "") or "").strip()
    if title and _domainlike(s.title):
        s.title = title[:200]
    if not s.date and getattr(meta, "date", None):
        s.date = str(meta.date)[:10]
    site = (getattr(meta, "sitename", "") or "").strip()
    if site and _domainlike(s.publisher):
        s.publisher = site[:60]


def _fetch(s, max_chars):
    if s.kind in ("youtube", "x", "reddit"):
        return
    s.url = resolve_gnews(s.url)
    r = _get(s.url, allow_redirects=True, timeout=20)
    if r is None or r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
        return
    s.url = r.url
    try:
        import trafilatura
        t = trafilatura.extract(r.text, include_comments=False, include_tables=True, favor_recall=True)
        _fill_meta(s, trafilatura.extract_metadata(r.text))
    except Exception:
        t = None
    if t:
        s.text = t[:max_chars]


def enrich(sources, lang, max_fetch=45, max_chars=7000):
    """Récupère le texte intégral des meilleurs articles + transcriptions YouTube."""
    prio = {"presse": 3, "web": 3, "gdelt": 2, "hn": 1, "reddit": 1}
    cand = [s for s in sources if s.kind in prio and (not s.text or s.meta.get("via") == "bing")]
    cand.sort(key=lambda s: (-(reliability(s) == "haute"), "news.google.com" in s.url, -prio[s.kind]))
    def safe_fetch(s):
        try:
            _fetch(s, max_chars)
        except Exception as e:
            print(f"  ! texte non récupéré ({str(e)[:60]})")

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(safe_fetch, cand[:max_fetch]))
    g = _gn_stats
    if g["ok"] or g["ko"]:
        print(f"   liens Google News décodés : {g['ok']} réussis, {g['ko']} échecs" + (f" ({g['err']})" if g["err"] else ""))
    full = sum(1 for s in sources if len(s.text) > len(s.title) + 80)
    print(f"   textes complets récupérés : {full}/{len(sources)} sources")
    vids = sorted([s for s in sources if s.kind == "youtube"],
                  key=lambda s: -s.meta.get("vues", 0))[:3]
    for s in vids:
        t = transcript(s.meta.get("video_id", ""), [lang["code"], "en"]) if s.meta.get("video_id") else ""
        t = t if isinstance(t, str) else ""
        if t:
            s.text = (s.text + " " + t)[:max_chars]
    for s in sources:
        s.meta.setdefault("fiab", reliability(s))
        if not s.text:
            s.text = s.title
    return sources
