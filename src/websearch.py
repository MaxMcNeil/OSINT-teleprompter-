"""Recherche web GRATUITE, sans clé ni quota — secours quand la « recherche Google intégrée » de Gemini n'a pas de quota.

Moteurs (testés depuis les serveurs GitHub le 03/12/2026 ; chacun peut tomber sans rien casser) :
  1. Google Actualités (flux RSS public)  — résultats pertinents, articles datés
  2. Wikipédia (API, fr + en)             — faits établis, affaires passées
  3. Wikiquote (API, fr + en)             — attribution des citations
  (Bing renvoie des résultats sans rapport aux robots, DuckDuckGo / Mojeek / Yahoo les bloquent : écartés.)
Le résultat est une liste [{"titre", "url", "extrait", "moteur"}], dédoublonnée. Aucune IA ici.

verifier(question, requetes) : fait ces recherches puis demande à une IA (sans outil de recherche) de trancher
UNIQUEMENT d'après les extraits trouvés → True / False / None (rien trouvé : on ne conclut pas)."""
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
# Wikimedia refuse (429) les navigateurs anonymes venant de serveurs : il exige un robot qui se présente
WUA = {"User-Agent": "OSINT-teleprompter/1.0 (https://github.com/MaxMcNeil/OSINT-teleprompter-) python-requests"}
GL = {"fr": ("fr", "FR"), "en": ("en", "US"), "ar": ("ar", "SA"), "it": ("it", "IT"), "es": ("es", "ES"), "de": ("de", "DE")}
_TAG = re.compile(r"<[^>]+>")


def _txt(s):
    return " ".join(html.unescape(_TAG.sub(" ", s or "")).split())


def _bing(q, n):
    r = requests.get("https://www.bing.com/search", params={"q": q, "format": "rss", "count": n}, headers=UA, timeout=20)
    if r.status_code != 200 or "<rss" not in r.text[:500]:
        return []
    out = []
    for it in ET.fromstring(r.content).iter("item"):
        out.append({"titre": _txt(it.findtext("title")), "url": (it.findtext("link") or "").strip(),
                    "extrait": _txt(it.findtext("description")), "moteur": "Bing"})
    return out[:n]


def _ddg(q, n):
    r = requests.post("https://html.duckduckgo.com/html/", data={"q": q}, headers=UA, timeout=20)
    if r.status_code != 200:
        return []
    out = []
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S):
        u = html.unescape(m.group(1))
        if "uddg=" in u:                                   # lien de redirection DuckDuckGo → vraie adresse
            u = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("uddg", [u])[0])
        out.append({"titre": _txt(m.group(2)), "url": u, "extrait": _txt(m.group(3)), "moteur": "DuckDuckGo"})
        if len(out) >= n:
            break
    return out


def _gnews(q, n, lang="fr"):
    hl, gl = GL.get(lang, ("fr", "FR"))
    r = requests.get("https://news.google.com/rss/search", params={"q": q, "hl": hl, "gl": gl, "ceid": f"{gl}:{hl}"},
                     headers=UA, timeout=20)
    if r.status_code != 200 or "<rss" not in r.text[:500]:
        return []
    return [{"titre": _txt(it.findtext("title")), "url": (it.findtext("link") or "").strip(),
             "extrait": _txt(it.findtext("description")), "moteur": "Google Actualités"}
            for it in list(ET.fromstring(r.content).iter("item"))[:n]]


def _wiki(q, n, site="wikipedia", lang="fr"):
    r = requests.get(f"https://{lang}.{site}.org/w/api.php", headers=WUA, timeout=20, params={
        "action": "query", "list": "search", "srsearch": q, "srlimit": n, "format": "json", "utf8": 1})
    if r.status_code != 200:
        return []
    return [{"titre": x.get("title", ""), "url": f"https://{lang}.{site}.org/wiki/" + urllib.parse.quote(x.get("title", "").replace(" ", "_")),
             "extrait": _txt(x.get("snippet")), "moteur": site.capitalize()} for x in r.json().get("query", {}).get("search", [])]


def chercher(q, n=8, wiki=False, lang="fr"):
    """Résultats web pour la requête q (jamais d'exception : liste vide si tout échoue)."""
    res, vus = [], set()
    q = re.sub(r"[«»“”\"]", " ", q).strip()          # guillemets : souvent zéro résultat
    moteurs = [lambda: _gnews(q, n, lang)]
    if wiki:
        moteurs += [lambda: _wiki(q, 4, "wikiquote", lang), lambda: _wiki(q, 4, "wikipedia", lang)]
        if lang != "en":
            moteurs += [lambda: _wiki(q, 3, "wikiquote", "en"), lambda: _wiki(q, 3, "wikipedia", "en")]
    else:
        moteurs += [lambda: _wiki(q, 3, "wikipedia", lang)]
    for m in moteurs:
        try:
            for x in m():
                if x["url"] and x["url"] not in vus and (x["titre"] or x["extrait"]):
                    vus.add(x["url"])
                    res.append(x)
        except Exception as e:                             # un moteur en panne n'empêche pas les autres
            print(f"   ! recherche web ({str(e)[:60]})")
    return res


def verifier(question, requetes, ask_text, lang="fr"):
    """True / False / None. ask_text(prompt) -> str : une IA SANS recherche, qui juge d'après les extraits fournis."""
    res = []
    for q in requetes:
        res += chercher(q, n=6, wiki=True, lang=lang)
    if not res:
        return None
    ext = "\n".join(f"- [{x['moteur']}] {x['titre']} — {x['extrait'][:300]} ({x['url']})" for x in res[:16])
    p = (f"{question}\nRéponds UNIQUEMENT d'après ces résultats de recherche web (pas de mémoire) :\n{ext}\n\n"
         "Première ligne : OUI (les résultats le confirment), NON (ils le contredisent ou montrent une attribution douteuse / "
         "apocryphe), ou INCONNU (rien de clair). Puis une phrase de justification.")
    try:
        t = (ask_text(p) or "").strip()
    except Exception as e:
        print(f"   ! vérification par recherche web impossible ({str(e)[:60]})")
        return None
    first = (t.splitlines() or [""])[0].upper()
    if first.startswith("OUI") or first.startswith("YES"):
        return True
    if first.startswith("NON") or first.startswith("NO"):
        return False
    return None
