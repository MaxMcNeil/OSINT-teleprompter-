"""✅ FAITS DES COMMENTAIRES (28/12/2026) : ce que l'IA AJOUTE autour des citations (contexte, histoire, noms, dates) est
vérifié sur le web avant d'arriver au prompteur — vidéo ET document.

Constat (commentaire du post de B. Sanders, 28/12) : les citations étaient vérifiées mot pour mot, mais rien ne relisait
le reste (« chlorhydrate d'iodure de potassium », portrait « passé inaperçu » alors qu'il a été très repris).

Une passe Gemini avec la recherche Google : chaque affirmation absente de la source est jugée confirmée / contredite /
introuvable. Contredite → phrase corrigée ; introuvable → détail retiré. Seules des phrases EXACTES du script sont
remplacées ; citations jamais touchées. Recherche impossible → script gardé, et le prompteur le DIT (ligne ▶ non lue)."""
from __future__ import annotations

import re

from .controle import _motif, chercher_web

ALERTE = {"fr": "▶ ⚠ FAITS AJOUTÉS NON VÉRIFIÉS (recherche web indisponible) : hors citations, reste prudent sur les noms, dates et chiffres",
          "ar": "▶ ⚠ لم يتم التحقق من المعلومات المضافة : انتبه للأسماء والتواريخ والأرقام",
          "en": "▶ ⚠ ADDED FACTS NOT VERIFIED (web search unavailable): be careful with names, dates and figures",
          "it": "▶ ⚠ FATTI AGGIUNTI NON VERIFICATI (ricerca web non disponibile): prudenza su nomi, date e cifre"}


def _extraire(textes: dict, source: str, lang_nom: str) -> str:
    bloc = "\n".join(f"=== {k}\n{v}" for k, v in textes.items() if v)
    return f"""Texte qu'un commentateur va lire en vidéo (en {lang_nom}) et la SOURCE qu'il commente.
Liste CHAQUE affirmation factuelle du texte qui n'est PAS écrite dans la SOURCE : noms, dates, chiffres, lieux, achats,
événements, « qui a dit / fait quoi », termes techniques, et aussi « personne n'en parle », « passé inaperçu », « les médias
se taisent ». Pas les opinions, questions, images, ni les hypothèses annoncées comme telles (« mon analyse », « soit… soit… »).
Ce que la SOURCE affirme n'est JAMAIS à lister, même si c'est faux, douteux ou contesté, même reformulé (« selon cette vidéo… ») : le
commentateur le dira lui-même. Tu ne cherches que ce qui a été AJOUTÉ autour.
"cle" = nom du bloc après ===, "avant" = la phrase ENTIÈRE copiée EXACTEMENT, "quoi" = le ou les faits à vérifier.
Réponds en JSON : {{"affirmations": [{{"cle": "...", "avant": "...", "quoi": "..."}}]}}

SOURCE :
{source[:300000]}

TEXTE :
{bloc}"""


def _question(affirmations: list) -> str:
    liste = "\n".join(f"{n}. {c.get('quoi') or c.get('avant')}" for n, c in enumerate(affirmations))
    return f"""Fais des recherches Google pour vérifier chacun de ces points, et dis pour chacun ce que disent exactement les
sources fiables (détails, termes, dates, chiffres), en citant le média. Signale ce que tu ne trouves pas.
{liste}"""


def _juger(affirmations: list, recherche: str, lang_nom: str) -> str:
    liste = "\n".join(f"[{n}] {c.get('quoi', '')} — phrase : « {c.get('avant', '')} »" for n, c in enumerate(affirmations))
    return f"""Juge chaque affirmation UNIQUEMENT d'après le compte rendu de recherche ci-dessous (jamais de mémoire).
Verdict : "confirme" (les sources la disent telle quelle, détails compris) ; "contredit" (elles disent autrement, ou un détail
est déformé : mauvais terme, mauvaise date, exagération) ; "introuvable" (rien dans le compte rendu).
Pour "contredit" et "introuvable" : "apres" = la même phrase en {lang_nom}, même ton indigné et parlé, rendue exacte (détail
faux corrigé, détail introuvable retiré — TOUS les détails faux de la phrase à la fois ;
elle se lit À VOIX HAUTE, seule, par quelqu'un qui n'a jamais vu l'ancienne version : jamais « pas quarante », « contrairement à… », ni la phrase
d'origine simplement mise à la négative ; si le raisonnement entier repose sur l'erreur, rends "") ; "" s'il ne reste rien à dire. N'ajoute aucun
fait nouveau.
Réponds en JSON : {{"verdicts": [{{"n": 0, "verdict": "...", "apres": "...", "raison": "courte", "source": "média ou site"}}]}}

COMPTE RENDU DE RECHERCHE :
{recherche[:20000]}

AFFIRMATIONS :
{liste}"""


# « passé inaperçu » : suspense que l'IA ajoute et qu'aucune recherche ne prouve → retiré d'office (le reste de la phrase reste)
INAPERCU = re.compile(r"(?i),?\s+(?:(?:qui\s+(?:est|était)\s+)?(?:totalement |quasiment |presque |largement )?pass[ée]e?s?\s+"
                      r"(?:totalement |quasiment |presque |largement )?inaperçue?s?)(?:\s+à l['’]époque)?(?=[\s,.;:!?…])")


def appliquer(textes: dict, affirmations: list) -> list:
    """Remplace (sur place) les phrases contredites / introuvables, retrouvées EXACTEMENT. Renvoie les corrections faites."""
    faites = []
    for c in affirmations:
        if not isinstance(c, dict) or str(c.get("verdict") or "").lower()[:6] not in ("contre", "introu"):
            continue
        k, avant = str(c.get("cle") or "").strip(), str(c.get("avant") or "").strip()
        apres = " ".join(str(c.get("apres") or "").split())
        m = _motif(avant) if avant else None
        if not m or avant == apres or len(apres) > 2 * len(avant) + 200:
            continue
        for cle in [k] + [x for x in textes if x != k]:           # bloc mal nommé par l'IA : phrase cherchée partout
            t = textes.get(cle) or ""
            trouve = m.search(t)
            if trouve:
                textes[cle] = " ".join((t[:trouve.start()] + apres + t[trouve.end():]).split())
                faites.append({**c, "cle": cle, "avant": avant, "apres": apres})
                break
    return faites


def verifier(textes: dict, source: str, lang_nom: str, llm) -> dict:
    """{"ok": bool, "textes": {...}, "faites": [...], "vues": n}. ok=False : aucune recherche web → textes inchangés."""
    textes = {k: INAPERCU.sub("", v or "") for k, v in textes.items()}
    rate = {"ok": False, "textes": textes, "faites": [], "vues": 0}
    try:
        j = llm.ask_json(_extraire(textes, source, lang_nom), temperature=0.1) or {}
        aff = [c for c in j["affirmations"] if isinstance(c, dict) and c.get("avant")][:40]
    except Exception as e:  # noqa: BLE001 - jamais bloquant (crédits épuisés = BaseException, arrêt net comme ailleurs)
        print(f"   ! liste des affirmations impossible ({str(e)[:90]})")
        return rate
    if not aff:
        return {**rate, "ok": True}
    recherche = chercher_web(_question(aff), llm)
    if not recherche:
        return rate
    for essai in range(2):
        try:
            verdicts = (llm.ask_json(_juger(aff, recherche, lang_nom), temperature=0.1) or {})["verdicts"]
            juges = [{**aff[int(v["n"])], **v} for v in verdicts if 0 <= int(v.get("n", -1)) < len(aff)]
            if juges:
                return {"ok": True, "textes": textes, "faites": appliquer(textes, juges), "vues": len(juges)}
        except Exception as e:  # noqa: BLE001
            print(f"   ! vérification des faits impossible ({str(e)[:90]})")
    return rate


def relire_tx(tx: dict, source: str, lang: dict, llm) -> dict:
    """Vérifie hook, intro, conclusion, annonces et réactions de tx (sur place)."""
    textes = {k: tx.get(k) or "" for k in ("hook", "intro", "conclusion")}
    for i, b in enumerate(tx["blocs"]):
        textes.update({f"annonce{i}": b.get("annonce") or "", f"reaction{i}": b.get("reaction") or ""})
    res = verifier(textes, source, lang["nom"], llm)
    t = res["textes"]
    for k in ("hook", "intro", "conclusion"):
        tx[k] = t[k]
    for i, b in enumerate(tx["blocs"]):
        b["annonce"], b["reaction"] = t[f"annonce{i}"], t[f"reaction{i}"]
    if res["ok"]:
        print(f"   ✅ faits : {res['vues']} affirmation(s) vérifiée(s) sur le web, {len(res['faites'])} corrigée(s) ou retirée(s)")
    else:
        print("   ⚠ faits ajoutés NON vérifiés : signalé en tête du prompteur")
    return res


def rapport(res: dict) -> str:
    L = ["# Vérification des faits ajoutés", ""]
    if not res["ok"]:
        return "\n".join(L + ["⚠ Recherche web indisponible : rien n'a été vérifié."]) + "\n"
    L += [f"{res['vues']} affirmation(s) examinée(s), {len(res['faites'])} corrigée(s) ou retirée(s).", ""]
    for c in res["faites"]:
        L += [f"- **{c.get('verdict')}** — {c.get('raison', '')} ({c.get('source', '')})",
              f"  - avant : {c['avant']}", f"  - après : {c['apres'] or '(supprimé)'}"]
    return "\n".join(L) + "\n"
