"""📊 SONDAGE DU LIVE (28/12/2026) — UN SEUL par live, sur le sujet le plus chaud : ligne « ▶ 📊 Question ? | A | B » tout au début.

L'appli Prompteur publie toute seule le VRAI sondage YouTube dans le chat quand tu commences à lire le chapitre ; il dure
jusqu'à la fin du direct — workflow « sondage-live » de liveYOUTUBE-AUTO.
Rien sur la vidéo. Jamais bloquant : IA indisponible ou réponse douteuse → le chapitre part sans sondage.
Le Journal du NON seulement pour l'instant (pas les scripts arabes). Podcasts compris (27/12/2026) : utiles s'il est lu
en live ; enregistré hors live, les lignes sont ignorées (rien ne part sans direct en cours, Push-overlay ne les lit pas).
"""
from __future__ import annotations

import re

# mots que le Prompteur et la découpe des écrans lisent comme des repères : jamais dans une question de sondage
INTERDITS = re.compile(r"dossier|ouverture|cl[ôo]ture|commentaire|cam[ée]ra seule|war ?room", re.I)
ADO = re.compile(r"\b(likez?|abonnez|partagez|écrivez|tapez|commentez)\b", re.I)


def _plat(s) -> str:
    return " ".join(str(s or "").replace("|", "/").split())


def nettoyer(question, reponses):
    """(question, réponses) propres, ou None si le sondage ne doit pas partir (trop long, mal écrit, risqué)."""
    q = _plat(question).strip(" -–—•")
    if not q:
        return None
    q = re.sub(r"\s*[?？]*\s*$", "", q) + " ?"
    r = [_plat(x).strip(" -–—•.") for x in (reponses if isinstance(reponses, list) else [])]
    r = [x for x in r if x][:4]
    if len(q) > 60 or len(r) < 2 or any(len(x) > 30 for x in r):
        return None
    if INTERDITS.search(q) or ADO.search(q) or any(INTERDITS.search(x) or ADO.search(x) for x in r):
        return None
    if len({x.lower() for x in r}) < len(r):
        return None
    return q, r


def ligne(q: str, r: list[str]) -> str:
    return f"▶ 📊 {q} | " + " | ".join(r)


PROMPT = """Tu écris les SONDAGES YouTube d'un live de la chaîne « {chaine} » (public français adulte, 40 ans et plus, en colère contre le système).
Voici les chapitres du live (titre puis début du texte lu à l'antenne) :

{blocs}

Écris UN SEUL sondage pour TOUT le live (il reste affiché du début à la fin), sur le sujet LE PLUS CHAUD parmi ces chapitres
(celui qui choque et divise le plus) :
- la question oblige le public à PRENDRE POSITION sur ce sujet : tranchée, choc, indignée, en français parlé simple (pas de jargon) ;
- 45 caractères MAXIMUM pour la question (espaces compris), elle finit par « ? » ; exemple de ton : « Dettes, pourquoi aucun politique jugé ? » ;
- 2 à 4 réponses de 25 caractères MAXIMUM chacune, de vraies positions différentes (dont au moins une qui accuse le système, les élites ou les responsables) ; jamais « je ne sais pas », jamais deux réponses qui disent la même chose ;
- parler de « la France », « les Français », jamais « nous » ni « on » pour la France ;
- aucune invitation du type « likez », « abonnez-vous », « écrivez » ;
- ne jamais affirmer qu'une personne nommée a commis un délit qui n'est pas jugé : la question porte sur les responsabilités, le système, ce que les Français acceptent ou refusent ;
- ne jamais utiliser les mots « dossier », « ouverture », « clôture », « commentaire » ;
- rester strictement sur ce que dit ce chapitre (aucun fait inventé).

Réponds en JSON valide uniquement : {{"sondages": [{{"n": numéro du chapitre choisi, "question": "…", "reponses": ["…", "…", "…"]}}]}}"""


def preparer(sections: list[dict], chaine: str, ask_json) -> dict[int, tuple[str, list[str]]]:
    """sections = [{"titre", "kind", "text"(propre)}] → {index de section: (question, réponses)} pour les chapitres."""
    idx = [i for i, s in enumerate(sections) if s.get("kind") == "chapter" and (s.get("text") or "").strip()]
    if not idx:
        return {}
    blocs = "\n\n".join(f"[{n}] « {_plat(sections[i].get('titre'))} »\n" + " ".join(_plat(sections[i]["text"]).split()[:110])
                        for n, i in enumerate(idx, 1))
    j = ask_json(PROMPT.format(chaine=chaine or "Le Journal du NON", blocs=blocs), temperature=0.7)
    res: dict[int, tuple[str, list[str]]] = {}
    for x in (j or {}).get("sondages", []) if isinstance(j, dict) else []:
        try:
            n = int(x.get("n")) - 1
        except (TypeError, ValueError, AttributeError):
            continue
        if not (0 <= n < len(idx)) or idx[n] in res:
            continue
        s = nettoyer(x.get("question"), x.get("reponses"))
        if s:
            res[idx[n]] = s
            break                       # un seul sondage par live
    return res
