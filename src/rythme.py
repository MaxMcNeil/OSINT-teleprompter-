"""RYTHME DU DÉBUT DES COMMENTAIRES (01/01/2027, vidéo, deux vidéos ou document, toutes langues) — règle de la chaîne :
« écoutez ça » n° 1 à 30 s, n° 2 à 1 min, n° 3 à 1 min 30 de TON TEMPS DE PAROLE (extraits et citations lues non comptés).
Mesuré : à 1 min, la moitié du public est déjà partie. L'introduction devient très courte ; le décor passe dans les réactions.
Le script est ajusté à ce rythme : consigne à l'écriture, puis mesure du texte FINAL, réécriture ciblée, et en dernier recours
des phrases retirées (jamais la 1re du hook, ni la dernière d'une réaction, ni la mise à distance)."""
from __future__ import annotations

import json
import re

from .ouverture import est_promesse

PAS_S, TOLERANCE_S, ANNONCE = 30.0, 4.0, 12
_PHR = re.compile(r"(?<=[.!?…؟])\s+")
_GARDE = re.compile(r"v[ée]rifi|authenticit|garantir|إثبات|أتأكد|التحقق|verif|[üu]berpr", re.I)


def nb(t) -> int:
    return len(str(t or "").split())


def cibles(n_passages: int, wpm: float, citation_mots: int) -> dict:
    """Longueurs en mots. seg = mots de parole entre deux extraits (30 s)."""
    seg = round(max(60.0, wpm) / 60 * PAS_S)
    debut = max(24, seg - ANNONCE - citation_mots)          # hook + intro : ce que la citation laisse
    hook = round(debut * 0.6)
    return {"n": min(3, n_passages), "seg": seg, "wpm": max(60.0, wpm), "cit": citation_mots, "hook": hook, "intro": debut - hook,
            "annonce": ANNONCE, "reaction": seg - ANNONCE}


def temps(c: dict, hook, intro, blocs: list) -> list:
    """Ton temps de parole (s) avant chacun des 3 premiers extraits. blocs = [{"annonce", "reaction"}, …]."""
    t, out = c["cit"] + nb(hook) + nb(intro), []
    for b in blocs[:c["n"]]:
        t += nb(b.get("annonce"))
        out.append(t / c["wpm"] * 60)
        t += nb(b.get("reaction"))
    return out


def ligne(ts: list) -> str:
    return "⏱ Rythme (ton temps de parole, extraits non comptés) : " + ", ".join(
        f"extrait {k + 1} à {int(round(t)) // 60}:{int(round(t)) % 60:02d}" for k, t in enumerate(ts))


def adapter_consigne(prompt: str, c: dict, quoi: str = "passage") -> str:
    """Remplace les longueurs habituelles de l'intro par celles du rythme, et ajoute la règle juste avant le format JSON."""
    prompt = re.sub(r'- "hook" : \d+ à \d+ phrases COURTES, ultra-choc', f'- "hook" : 2 ou 3 phrases TRÈS COURTES ({c["hook"]} mots au plus), ULTRA CHOC', prompt)
    prompt = re.sub(r'- "intro" : \d+ à \d+ mots ;', f'- "intro" : 1 ou 2 phrases TRÈS COURTES, {c["intro"]} mots AU PLUS, ULTRA CHOC ;', prompt)
    regle = f"""RYTHME DU DÉBUT (règle PRIORITAIRE de la chaîne : elle l'emporte sur toute autre longueur ou place demandée plus haut) : le {quoi} 1 tombe
à 30 secondes de parole, le 2 à 1 minute, le 3 à 1 minute 30.
- "hook" + "intro" : {c['hook'] + c['intro']} mots AU PLUS à eux deux. Rien que du choc : un fait qui sidère, un deuxième plus grave, la promesse. AUCUN décor,
  aucune question au public, aucune présentation de la vidéo, du document ou des personnes : tout ça passe dans les réactions.
- Attribution dans le hook : trois mots (« selon cette vidéo »). La phrase « je n'ai aucun moyen de le vérifier » se dit dans la réaction 1, une fois.
- "annonce" des {quoi}s 1, 2 et 3 : {c['annonce']} mots AU PLUS.
- "reaction" des {quoi}s 1 et 2 : environ {c['reaction']} mots chacune. La 1 dit aussi, dans un fait, qui parle et d'où ça vient ; la 2 ajoute le contexte qui rend la
  chose plus grave. Le reste du décor (histoire, à qui ça profite) va dans la réaction 3 et les suivantes, qui gardent leur longueur normale.
"""
    return prompt.replace("Réponds UNIQUEMENT en JSON", regle + "Réponds UNIQUEMENT en JSON", 1)


def _parts(c: dict, tx: dict) -> list:
    """[(clé, conteneur, champ, cible, segment)]"""
    b = tx["blocs"]
    P = [("hook", tx, "hook", c["hook"], 0), ("intro", tx, "intro", c["intro"], 0)]
    for k in range(c["n"]):
        P.append((f"annonce{k + 1}", b[k], "annonce", c["annonce"], k))
        if k + 1 < c["n"]:
            P.append((f"reaction{k + 1}", b[k], "reaction", c["reaction"], k + 1))
    return P


def _segments(c: dict, tx: dict) -> list:
    s = [0] * c["n"]
    s[0] = c["cit"]
    for _, o, ch, _, k in _parts(c, tx):
        s[k] += nb(o.get(ch))
    return s


def _ecarts(c: dict, tx: dict) -> list:
    """Segments hors des 30 s (±4 s)."""
    tol = TOLERANCE_S * c["wpm"] / 60
    return [k for k, n in enumerate(_segments(c, tx)) if abs(n - c["seg"]) > tol]


def caler(c: dict, tx: dict, nom_langue: str, demander_json, reference: str = "", tours: int = 2, couper: bool = False) -> list:
    """Met hook, intro, annonces et réactions du début à la bonne longueur (modifie tx). Une réécriture n'est gardée que si elle se rapproche
    de la cible sans chiffre nouveau. couper=True (texte final) : ce qui dépasse encore est retiré phrase par phrase. Renvoie les temps."""
    if not c["n"]:
        return []
    chiffres = lambda t: set(re.findall(r"\d+", str(t)))           # noqa: E731
    for _ in range(tours):
        segs = _ecarts(c, tx)
        dem = {cle: (o, ch, cible) for cle, o, ch, cible, k in _parts(c, tx)
               if k in segs and str(o.get(ch) or "").strip() and not str(o.get(ch)).startswith("[") and abs(nb(o.get(ch)) - cible) > max(3, 0.12 * cible)}
        if not dem:
            break
        try:
            j = demander_json(f"""Remets chaque texte ci-dessous à la longueur indiquée (en mots ; ne dépasse jamais), en {nom_langue}. C'est le début d'une vidéo lue à voix haute.
Pour raccourcir : garde LE fait le plus choquant, supprime le décor et les répétitions, phrases très courtes, la phrase finale claque.
Pour rallonger : développe la conséquence pour les gens ou la question qui dérange, à partir de ce qui est déjà écrit. AUCUN fait, nom ou chiffre nouveau.
Garde le ton indigné et parlé, les attributions (« selon… ») et, s'il y est, l'aveu « aucun moyen de le vérifier ». Aucune étiquette.
Longueurs : {json.dumps({k: v[2] for k, v in dem.items()}, ensure_ascii=False)}
Textes : {json.dumps({k: v[0].get(v[1]) for k, v in dem.items()}, ensure_ascii=False)}
Réponds UNIQUEMENT en JSON avec les mêmes clés.""", temperature=0.3)
        except Exception as e:  # noqa: BLE001 - jamais bloquant, sauf crédit IA épuisé (il faut le dire)
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! rythme : réécriture impossible ({str(e)[:80]})")
            break
        for cle, (o, ch, cible) in dem.items():
            n, a = " ".join(str((j or {}).get(cle) or "").split()) if isinstance(j, dict) else "", str(o.get(ch))
            if n and abs(nb(n) - cible) < abs(nb(a) - cible) and chiffres(n) <= chiffres(a) | chiffres(reference) and not (_GARDE.search(a) and not _GARDE.search(n)):
                o[ch] = n
    if couper:
        tol = TOLERANCE_S * c["wpm"] / 60
        for k in range(c["n"]):
            while _segments(c, tx)[k] - c["seg"] > tol:
                choix = []
                for cle, o, ch, cible, kk in _parts(c, tx):
                    ph = _PHR.split(str(o.get(ch) or "").strip())
                    if kk != k or cle.startswith("annonce") or str(o.get(ch) or "").startswith("["):
                        continue
                    # intro : tout peut partir ; hook : jamais la 1re ; réaction : ni la 1re ni la dernière (elle claque)
                    ids = range(len(ph)) if cle == "intro" else range(1, len(ph)) if cle == "hook" else range(1, len(ph) - 1)
                    promesses = [p for x in ("hook", "intro") for p in _PHR.split(str(tx.get(x) or "")) if est_promesse(p)]
                    for i in ids:
                        if len(promesses) == 1 and ph[i] in promesses and cle in ("hook", "intro"):
                            continue                       # la seule promesse de l'ouverture : jamais coupée
                        if ph[i].strip() and not _GARDE.search(ph[i]):
                            trop = _segments(c, tx)[k] - c["seg"]
                            choix.append(({"intro": 0, "hook": 1}.get(cle, 0), abs(nb(ph[i]) - trop), -i, o, ch, i, ph))
                if not choix:
                    break
                _, _, _, o, ch, i, ph = min(choix, key=lambda x: x[:3])
                o[ch] = " ".join(ph[:i] + ph[i + 1:]).strip()
    return temps(c, tx.get("hook"), tx.get("intro"), tx["blocs"])


def rang_accueil(ps: list, tx: dict | None = None, c: dict | None = None) -> int:
    """« Bienvenue » : après la 3e réaction au plus tôt (jamais dans les 90 premières secondes), jamais entre une phrase et sa réponse."""
    k = min(2, len(ps) - 1)
    if tx and c:                                   # réactions courtes : l'accueil attend que 90 s de TA parole soient vraiment passées
        dits = lambda n: c["cit"] + nb(tx.get("hook")) + nb(tx.get("intro")) + sum(nb(b.get("annonce")) + nb(b.get("reaction")) for b in tx["blocs"][:n + 1])   # noqa: E731
        while k + 1 < len(ps) and dits(k) < c["wpm"] * 1.5:
            k += 1
    while k + 1 < len(ps) and ps[k + 1].get("video") == 2:
        k += 1
    return k
