"""Contrôle des PARALLÈLES HISTORIQUES écrits de mémoire (13/12/2026).

Le script du live a le droit de rappeler un précédent NOTOIRE sans marqueur de source (c'est la valeur ajoutée de la chaîne).
Mais rien ne le vérifiait : une IA gratuite peut inventer une affaire, se tromper de date ou plaquer un parallèle hors sujet.
Ici, une seconde IA juge en UN appel chaque phrase historique SANS marqueur [F#] : exacte (date, faits, issue) ET pertinente
(même mécanisme que le sujet) ? Sinon elle est retirée. Les phrases sourcées ([F#]) ne sont jamais touchées.
Garde-fous : jamais plus de 40 % des phrases d'une section ; IA indisponible → seules les phrases avec un chiffre précis
autre qu'une année (le plus risqué) sont retirées, les rappels datés simples restent.
"""
from __future__ import annotations

import datetime
import re

_SPLIT = re.compile(r"(?<=[.!?…؟])\s+")
_AN = re.compile(r"\b(1[0-9]\d\d|20\d\d)\b")
_RAPPEL = re.compile(r"(?i)(souvenez-vous|rappelez-vous|précédent|parallèle|comme en \d|déjà en \d|\bsiècle\b|ricordate|"
                     r"precedente|remember|precedent|tout comme|même mécanique|même scénario)")
_MARQ = re.compile(r"\[F\d+\]")
_CHIFFRE = re.compile(r"\b\d[\d\s.,]*\d\b|\b\d\b")


def _historique(ph: str) -> bool:
    if _MARQ.search(ph) or len(ph.split()) < 6:
        return False
    an = datetime.date.today().year
    vieux = any(int(a) <= an - 2 for a in _AN.findall(ph))
    return vieux or bool(_RAPPEL.search(ph))


def _risque(ph: str) -> bool:
    """chiffre précis autre qu'une année (« 1 400 enfants », « 147 millions ») : le plus exposé à l'invention"""
    return any(re.search(r"[\s.,]", c) or not _AN.fullmatch(c) for c in _CHIFFRE.findall(ph))   # « 1 400 » n'est pas une année


def verifier(textes: dict, sujet: str, ask_json, log=print) -> int:
    """textes : {clé: texte}. Modifie en place, renvoie le nombre de phrases retirées."""
    cand = []
    for k, t in textes.items():
        for i, ph in enumerate(_SPLIT.split(str(t or ""))):
            if _historique(ph):
                cand.append((k, i, ph))
    if not cand:
        return 0
    liste = "\n".join(f"{n}. {ph}" for n, (_, _, ph) in enumerate(cand))
    try:
        j = ask_json(f"""Tu es historien et rédacteur en chef. SUJET du live : {sujet}
Chaque phrase ci-dessous rappelle un événement passé pour éclairer le sujet. Pour chacune, vérifie avec tes connaissances :
1) EXACTE : l'événement a vraiment eu lieu, à la date dite, avec les acteurs, chiffres et l'issue dits (une erreur de date,
   de chiffre ou d'issue = inexacte) ;
2) PERTINENTE : même mécanisme ou même situation que le sujet, qui apprend quelque chose (pas un simple point commun de thème) ;
   jamais une assimilation de personnes actuelles à un coupable historique.
Dans le doute, considère la phrase comme inexacte.
{liste}
Réponds en JSON : {{"retirer": [numéros des phrases inexactes ou hors sujet]}}""", temperature=0.0) or {}
        retirer = {int(x) for x in (j.get("retirer") or []) if str(x).isdigit()}
        mode = "jugé"
    except Exception as e:  # IA indisponible : prudence ciblée
        retirer = {n for n, (_, _, ph) in enumerate(cand) if _risque(ph)}
        mode = f"IA indisponible ({str(e)[:60]}), seuls les chiffres précis retirés"
    par = {}
    for n, (k, i, _) in enumerate(cand):
        if n in retirer:
            par.setdefault(k, set()).add(i)
    total = 0
    for k, idx in par.items():
        ps = _SPLIT.split(str(textes[k] or ""))
        if len(idx) > max(1, int(len(ps) * 0.4)):       # garde-fou : jamais vider une section
            idx = set(sorted(idx)[: max(1, int(len(ps) * 0.4))])
        textes[k] = " ".join(ph for i, ph in enumerate(ps) if i not in idx).strip()
        total += len(idx)
    log(f"   précédents historiques : {len(cand)} phrase(s) contrôlée(s), {total} retirée(s) ({mode})")
    return total
