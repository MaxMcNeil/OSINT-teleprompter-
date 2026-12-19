"""🕵️ DOSSIERS NOIRS DU NET — un épisode de Darknet Diaries (Jack Rhysider) comme POINT DE DÉPART d'un script.

Aucun numéro à donner : le workflow lit la liste des épisodes, écarte ceux déjà traités, et choisit LUI-MÊME le plus
« chaud » pour la chaîne (scandale d'État, surveillance, espionnage, argent sale, cyberattaques, big tech qui espionne…),
en tenant compte de l'actualité française du moment.

DROITS : la transcription sert UNIQUEMENT à extraire les faits et la chronologie (comme n'importe quel article lu
pendant la recherche) ; le script est écrit avec nos mots, en français, et cite toujours la source
(« selon le podcast Darknet Diaries de Jack Rhysider »). Jamais de passage traduit mot à mot, jamais son audio.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import xml.etree.ElementTree as ET

import requests

from . import config, llm

SITE = "https://darknetdiaries.com"
NOM = "Darknet Diaries"
AUTEUR = "Jack Rhysider"
_EP = re.compile(r"^\s*(?:EP|Episode)\s*0*(\d{1,4})\s*[:\-–—]\s*(.{2,120}?)\s*$", re.I)


def _get(url, timeout=25):
    try:
        r = requests.get(url, headers={"User-Agent": config.UA}, timeout=timeout)
        if r.status_code == 200 and r.text:
            return r.text
        print(f"   darknet : {url} → HTTP {r.status_code}")
    except Exception as e:  # noqa: BLE001
        print(f"   darknet : {url} illisible ({str(e)[:80]})")
    return ""


def _texte(html):
    try:
        from selectolax.parser import HTMLParser
        t = HTMLParser(html)
        for n in t.css("script, style, noscript"):
            n.decompose()
        body = t.body or t.root
        return body.text(separator="\n") if body else ""
    except Exception:  # noqa: BLE001
        return re.sub(r"<[^>]+>", "\n", html)


def _lignes(html):
    return [" ".join(x.split()) for x in _texte(html).splitlines() if x.strip()]


def _depuis_pages(maxi=4):
    """Liste des épisodes depuis le site (30 par page), en suivant le lien des pages plus anciennes."""
    eps, url, vus = {}, SITE + "/episode/", set()
    for _ in range(maxi):
        if not url or url in vus:
            break
        vus.add(url)
        html = _get(url)
        if not html:
            break
        L = _lignes(html)
        for i, l in enumerate(L):
            m = _EP.match(l)
            if not m:
                continue
            n = int(m.group(1))
            bloc = []
            for x in L[i + 1:i + 8]:
                if _EP.match(x) or x.lower().startswith(("listen", "older", "newer")):
                    break
                bloc.append(x)
            desc = max((x for x in bloc if len(x) > 40), key=len, default="")
            if n not in eps:
                eps[n] = {"n": n, "titre": m.group(2).strip(), "desc": desc[:400]}
        nxt = re.findall(r'href="([^"]*?/episode/page/\d+/?)"', html)
        nxt = [x for x in nxt if x not in vus and (SITE + x if x.startswith("/") else x) not in vus]
        url = (SITE + nxt[-1] if nxt[-1].startswith("/") else nxt[-1]) if nxt else ""
    return eps


def _depuis_rss():
    """Secours : flux du podcast (tous les épisodes, avec description)."""
    eps = {}
    for u in ("https://feeds.megaphone.fm/darknetdiaries", "https://podcast.darknetdiaries.com/"):
        x = _get(u)
        if not x:
            continue
        try:
            root = ET.fromstring(x.encode("utf-8"))
        except ET.ParseError:
            continue
        for it in root.iter("item"):
            m = _EP.match(it.findtext("title") or "")
            if m:
                n = int(m.group(1))
                eps.setdefault(n, {"n": n, "titre": m.group(2).strip(),
                                   "desc": " ".join(re.sub(r"<[^>]+>", " ", it.findtext("description") or "").split())[:400]})
        if eps:
            break
    return eps


def episodes():
    eps = _depuis_pages()
    if len(eps) < 10:
        for n, e in _depuis_rss().items():
            eps.setdefault(n, e)
    return sorted(eps.values(), key=lambda e: -e["n"])


def _dossiers(out):
    """Épisodes déjà traités (dossiers prompter/ dont requete.json porte la clé « darknet »)."""
    res = []
    try:
        noms = sorted(os.listdir(out), reverse=True)
    except OSError:
        return res
    for nom in noms:
        d = os.path.join(out, nom)
        try:
            with open(os.path.join(d, "requete.json"), encoding="utf-8") as fh:
                r = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(r.get("darknet"), dict) and r["darknet"].get("n"):
            fini = os.path.exists(os.path.join(d, "script_teleprompter.txt")) and \
                not os.path.exists(os.path.join(d, "ECRITURE_INCOMPLETE.txt"))
            res.append({"nom": nom, "d": d, "fini": fini, "sujet": r.get("sujet", ""), "these": r.get("these", ""),
                        "darknet": r["darknet"]})
    return res


def _actu():
    """Titres de l'actualité française du moment (Google Actualités) : pour préférer un épisode qui y fait écho."""
    x = _get("https://news.google.com/rss?hl=fr&gl=FR&ceid=FR:fr", timeout=15)
    try:
        return [it.findtext("title") or "" for it in ET.fromstring(x.encode("utf-8")).iter("item")][:25] if x else []
    except ET.ParseError:
        return []


MOTS = re.compile(r"(spy|espion|surveil|nsa|fbi|cia|police|state|government|gouvern|nation|military|army|election|"
                  r"ransom|hospital|bank|money|launder|fraud|scam|stolen|breach|leak|data|privacy|track|watch|cartel|"
                  r"prison|arrest|court|war|russia|china|iran|israel|north korea|france|french|europe)", re.I)


def choisir(out, langue="fr"):
    """Choisit l'épisode le plus porteur pour la chaîne. Renvoie {sujet, these, darknet:{n,titre,url}} ou None."""
    deja = _dossiers(out)
    limite = datetime.datetime.now() - datetime.timedelta(days=4)
    for x in deja:          # run coupé il y a moins de 4 jours : on reprend LE MÊME épisode (la reprise auto suit)
        try:
            recent = datetime.datetime.strptime(x["nom"][:16], "%Y-%m-%d_%Hh%M") >= limite
        except ValueError:
            recent = False
        if recent and not x["fini"] and x["sujet"]:
            print(f"   épisode Darknet Diaries {x['darknet']['n']} à TERMINER (run coupé) : on le reprend")
            return {"sujet": x["sujet"], "these": x["these"], "darknet": x["darknet"]}
    faits = {int(x["darknet"]["n"]) for x in deja}
    eps = [e for e in episodes() if e["n"] not in faits]
    if not eps:
        print("   darknet : liste des épisodes illisible (site injoignable ?)")
        return None
    print(f"   darknet : {len(eps)} épisode(s) pas encore traités ({len(faits)} déjà faits)")
    cands = eps[:70]
    actu = _actu()
    choix = None
    try:
        j = llm.ask_json(
            "Tu es le rédacteur en chef de « Le Journal du NON », chaîne YouTube française d'information choc, indignée, "
            "anti-système, public EUROPÉEN adulte. Choisis dans cette liste d'épisodes du podcast américain Darknet Diaries "
            "(histoires vraies de cybercriminalité, d'espionnage, de hackers) LE meilleur point de départ pour un grand dossier "
            "en français.\nCRITÈRES, par ordre : 1) choc et indignation (abus de pouvoir, surveillance de masse, espionnage d'État, "
            "États ou multinationales qui mentent, argent sale, hôpitaux ou citoyens rançonnés, objets du quotidien qui espionnent) ; "
            "2) écho avec l'actualité française du moment ou lien possible avec la France / l'Europe ; 3) affaire documentée par la "
            "presse (faits vérifiables) ; 4) récent de préférence. ÉCARTE : épisodes festifs ou spéciaux, culture hacker sans enjeu "
            "public, interviews sans histoire, sujets techniques secs.\n\n"
            "ACTUALITÉ FRANÇAISE DU MOMENT :\n" + ("\n".join("- " + t for t in actu) or "(indisponible)") +
            "\n\nÉPISODES (numéro : titre — résumé) :\n" + "\n".join(f"{e['n']} : {e['titre']} — {e['desc']}" for e in cands) +
            f"\n\nRéponds en JSON : {{\"n\": numéro choisi, \"pourquoi\": une phrase, "
            f"\"sujet\": sujet du dossier en {config.lang_cfg(langue, 'x')['nom']} (10 à 18 mots, choc, précis : l'affaire, qui, quoi — "
            f"pas le nom du podcast), \"these\": l'angle à démontrer (une phrase indignée, avec le lien France/Europe s'il existe)}}",
            temperature=0.4)
        if isinstance(j, dict):
            n = int(str(j.get("n", "0")).strip() or 0)
            e = next((e for e in cands if e["n"] == n), None)
            if e and str(j.get("sujet") or "").strip():
                choix = (e, " ".join(str(j["sujet"]).split()), " ".join(str(j.get("these") or "").split()))
                print(f"   épisode choisi : EP {e['n']} « {e['titre']} » — {str(j.get('pourquoi') or '')[:200]}")
    except (Exception, SystemExit) as ex:  # noqa: BLE001
        print(f"   ! choix par l'IA impossible ({str(ex)[:100]}) : choix par mots-clés")
    if not choix:            # sans IA : le plus récent qui touche aux thèmes de la chaîne
        e = next((e for e in cands if MOTS.search(e["titre"] + " " + e["desc"])), cands[0])
        choix = (e, f"{e['titre']} : l'affaire racontée par le podcast {NOM}", "")
        print(f"   épisode choisi (mots-clés) : EP {e['n']} « {e['titre']} »")
    e, sujet, these = choix
    return {"sujet": sujet, "these": these,
            "darknet": {"n": e["n"], "titre": e["titre"], "url": f"{SITE}/episode/{e['n']}/"}}


def transcription(n):
    """Texte de la transcription publique de l'épisode (ou, à défaut, de sa page)."""
    for u in (f"{SITE}/transcript/{n}/", f"{SITE}/episode/{n}/"):
        html = _get(u, timeout=30)
        if not html:
            continue
        t = ""
        try:
            import trafilatura
            t = trafilatura.extract(html, include_comments=False, include_tables=False) or ""
        except Exception:  # noqa: BLE001
            pass
        if len(t) < 3000:
            t = "\n".join(_lignes(html))
        if len(t) > 3000:
            print(f"   transcription EP {n} : {len(t)} caractères ({u})")
            return t, u
        m = re.search(r'href="([^"]*transcript[^"]*)"', html)          # lien « transcription » sur la page de l'épisode
        if m and "/transcript/" not in u:
            u2 = m.group(1) if m.group(1).startswith("http") else SITE + m.group(1)
            h2 = _get(u2, timeout=30)
            t2 = "\n".join(_lignes(h2)) if h2 else ""
            if len(t2) > 3000:
                print(f"   transcription EP {n} : {len(t2)} caractères ({u2})")
                return t2, u2
    print(f"   ! transcription de l'EP {n} introuvable : le dossier s'appuiera sur la recherche presse")
    return "", ""


def sources(dn, morceau=4800, maxi=22):
    """La transcription découpée en morceaux-sources (l'extraction lit 5 000 caractères par source)."""
    from .collect import Source
    t, u = transcription(dn["n"])
    if not t:
        return []
    t = re.sub(r"\n{2,}", "\n", t)
    parts, cur = [], ""
    for para in t.split("\n"):
        if len(cur) + len(para) > morceau and cur:
            parts.append(cur)
            cur = ""
        cur += para + "\n"
    if cur.strip():
        parts.append(cur)
    out = []
    for k, p in enumerate(parts[:maxi], 1):
        out.append(Source(kind="podcast", title=f"{NOM} EP {dn['n']} « {dn['titre']} » — transcription, partie {k}/{min(len(parts), maxi)}",
                          url=f"{u}?partie={k}", publisher=f"podcast {NOM} ({AUTEUR})", date="", text=p,
                          meta={"fiab": "moyenne", "darknet": True}))
    if len(parts) > maxi:
        print(f"   transcription longue : {maxi} premières parties gardées sur {len(parts)}")
    return out


CONSIGNE = ("SOURCE PRINCIPALE : l'épisode {n} « {titre} » du podcast américain Darknet Diaries de Jack Rhysider. "
            "RACONTE l'affaire avec TES mots, en français : JAMAIS de passage traduit mot à mot, jamais de longue citation. "
            "Attribue clairement : « selon le podcast Darknet Diaries de Jack Rhysider », « d'après le récit de… dans Darknet Diaries ». "
            "Ce que seul ce podcast affirme reste présenté comme son récit (« d'après le témoignage recueilli par… »). "
            "Puis la VALEUR AJOUTÉE de la chaîne : ce que la presse a confirmé, et surtout l'écho en France et en Europe "
            "(affaires semblables, ce que ça dit de nos États, de nos données, de nos hôpitaux).")
