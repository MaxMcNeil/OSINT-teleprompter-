"""COMMENTAIRE CROISÉ DE DEUX VIDÉOS (31/12/2026).

La vidéo 1 est le RÉFÉRENTIEL : on la suit point par point, dans son ordre. Pour chaque point, la vidéo 2 apporte ce qui lui répond :
contradiction (y compris LA MÊME PERSONNE qui se contredit), confirmation, personne mise en cause, victime, preuve, conséquence… C'est l'IA qui comprend le rapport entre les deux.

  1. COMPRENDRE : l'IA lit les deux transcriptions en entier, dit qui parle, de quoi, et quel est le vrai rapport ;
  2. APPARIER   : pour chaque point fort de la vidéo 1, le passage de la vidéo 2 qui lui répond (ou aucun) ;
  3. VÉRIFIER   : chaque paire est rejugée À PART, avec ce qui se dit juste avant et juste après. Le commentateur a choisi les deux
     vidéos EXPRÈS : la 2e n'est JAMAIS laissée de côté (31/12, Fauci). Une « réponse directe » non prouvée devient « même affaire » et le
     script le dit honnêtement ; seul un propos sorti de son contexte est remplacé. Aucune contradiction n'est jamais fabriquée ;
  4. ASSEMBLER  : les extraits choisis (et eux seuls) sont réunis, dans l'ordre du script, dans UN fichier. Pour la suite de la chaîne
     (Montage, sans visage, Short) c'est une vidéo commentée comme une autre : rien à changer, rien qui saute."""
from __future__ import annotations

import json
import os
import re
import subprocess

from . import llm

LIENS = {"se_contredit": "c'est LA MÊME PERSONNE, et elle se contredit", "contredit": "dit le contraire", "confirme": "confirme", "mis_en_cause": "est la personne mise en cause", "victime": "en est la victime",
         "preuve": "en montre la preuve", "consequence": "en montre la conséquence", "explique": "explique pourquoi",
         "responsable": "est le responsable public (ou l'institution) de ce que raconte l'extrait précédent, qui ne le nomme pas forcément",
         "refuse_repondre": "est interrogé sur la même affaire et REFUSE de répondre",
         "meme_affaire": "parle de la même affaire, sans être une réponse directe", "autre": "éclaire ce point"}
JUGER = {"fr": "À vous de juger.", "ar": "والحكم لكم.", "it": "A voi giudicare.", "en": "You be the judge.", "es": "Juzguen ustedes.",
         "de": "Urteilen Sie selbst.", "pt": "Julguem vocês."}
DIRECTS = ("se_contredit", "contredit", "confirme", "preuve", "mis_en_cause", "victime")      # affirmés seulement s'ils sont prouvés
CERTITUDE = 70
LONGUE, LONGUE_VO = 1200.0, 300.0       # au-delà (s) : seuls les extraits choisis partent au Montage (même langue / langue étrangère)
MARGE_AV, MARGE_AP = 2.0, 9.0          # secondes gardées autour de chaque extrait (la vidéo continue sous ta voix)


def _fmt(s):
    return f"{int(s // 60)}:{int(s % 60):02d}"


def _lignes(S):
    return "\n".join(f"[{s['i']}] {_fmt(s['t0'])} ({max(1, round(s['t1'] - s['t0']))}s) {s['text'][:300]}" for s in S)


def _nom(info, defaut):
    return f"chaîne « {info['chaine']} »" if info.get("chaine") else defaut


def _date(info):
    return f", publiée le {info['date']}" if info.get("date") else ""


def _libre(x, pris):
    return not any(min(x["end"], q["end"]) - max(x["start"], q["start"]) > 0 for q in pris)


def _verifier(paires: list, S1, S2, comp: dict) -> list:
    """Chaque paire rejugée seule. Rend [(garde, lien, pourquoi)] ; paire sans réponse → refusée (jamais un lien non vérifié)."""
    if not paires:
        return []

    def autour(S, p):
        return (" ".join(s["text"] for s in S[max(0, p["a"] - 3):p["a"]])[-450:], " ".join(s["text"] for s in S[p["b"] + 1:p["b"] + 4])[:450])
    bl = []
    for k, (p1, p2, lien, pq) in enumerate(paires):
        a1, z1 = autour(S1, p1)
        a2, z2 = autour(S2, p2)
        bl.append(f"PAIRE {k}\n VIDÉO 1 — juste avant : « {a1} »\n  EXTRAIT 1 : « {p1['citation']} »\n  juste après : « {z1} »\n"
                  f" VIDÉO 2 — juste avant : « {a2} »\n  EXTRAIT 2 : « {p2['citation']} »\n  juste après : « {z2} »\n lien proposé : {lien} — {pq}")
    q = f"""Tu es vérificateur dans une rédaction. Des extraits de deux vidéos vont être montés l'un après l'autre : le public verra
les deux face à face. Le commentateur a choisi ces deux vidéos EXPRÈS et expliquera lui-même le rapport : une réponse directe n'est PAS exigée. Le même
dossier, le responsable de la politique dénoncée, une personne interrogée là-dessus qui refuse de répondre : ce sont de VRAIS rapports. Ton travail :
NOMMER le rapport exact, sans l'exagérer. Sers-toi aussi de ce que tout le monde sait (qui dirigeait quelle institution à l'époque).
que leur contenu soit vrai, faux, douteux ou complotiste ne compte PAS et ne baisse pas "certitude" (le commentateur s'en charge en vidéo).
Vidéo 1 : {comp.get('v1')}
Vidéo 2 : {comp.get('v2')}
Pour chaque paire :
- "meme_affaire" : les deux extraits touchent-ils à la même affaire, au même dossier, à la même politique ou aux mêmes responsables ? (false seulement
  si l'un des deux est une digression sans aucun rapport avec le sujet)
- "meme_fait" : parlent-ils en plus du même fait précis, de la même personne ou du même chiffre ?
- "hors_contexte" : true SEULEMENT si ce qui est dit juste avant ou juste après INVERSE le sens d'un des extraits (ironie, citation d'un autre) ;
- "lien" : le VRAI rapport de l'extrait 2 avec l'extrait 1, parmi {list(LIENS)} (corrige celui proposé s'il est faux ; « contredit »
  seulement si les deux affirmations ne peuvent pas être vraies en même temps ; « se_contredit »
  seulement si, EN PLUS, c'est la même personne ; « mis_en_cause » seulement si l'extrait 1 ou la vidéo 1 l'accuse, sinon
  « responsable » ; « refuse_repondre » s'il se tait ou invoque son droit au silence ; à défaut « meme_affaire ») ;
- "meme_personne" : true seulement si le nom ou la fonction dits dans les extraits, les titres ou les présentations PROUVENT que c'est la même
  personne qui parle dans les deux ; une ressemblance ou une supposition = false ;
- "certitude" : 0 à 100 que le "lien" que tu écris est exact ; "pourquoi" : une phrase factuelle qui dit ce qui relie les deux extraits, comme on
  l'expliquerait à quelqu'un (jamais ce qui manque).
{chr(10).join(bl)}
Réponds UNIQUEMENT en JSON : {{"paires": [{{"n": 0, "meme_affaire": true, "meme_fait": true, "meme_personne": false, "hors_contexte": false, "lien": "", "certitude": 0, "pourquoi": ""}}]}}"""
    rep = {}
    for _ in range(2):
        try:
            j = llm.ask_json(q, temperature=0.0) or {}
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! vérification des liens : {str(e)[:80]}")
            j = {}
        for x in j.get("paires") or [] if isinstance(j, dict) else []:
            try:
                rep.setdefault(int(x["n"]), x)
            except (KeyError, TypeError, ValueError):
                pass
        if len(rep) >= len(paires):
            break
    if not rep:                        # l'IA n'a rien vérifié : ni lien non vérifié, ni 2e vidéo oubliée en silence → on relance
        raise SystemExit("IA indisponible : le lien entre les deux vidéos n'a pas pu être vérifié. Rien n'est perdu, relance le prompteur.")
    out = []
    for k, (_, _, lien, pq) in enumerate(paires):
        x = rep.get(k) or {}
        try:
            c = float(x.get("certitude") or 0)
        except (TypeError, ValueError):
            c = 0
        garde = bool(x) and x.get("hors_contexte") is not True and x.get("meme_affaire") is not False
        lien = x.get("lien") if x.get("lien") in LIENS else "meme_affaire"
        if lien == "se_contredit" and x.get("meme_personne") is not True:      # identité non prouvée : jamais « il se contredit »
            lien = "contredit"
        if (lien in DIRECTS and x.get("meme_fait") is not True) or (lien != "autre" and c < CERTITUDE):       # pas prouvé : on ne l'affirme pas, mais on garde l'extrait
            lien = "meme_affaire"
        out.append((garde, lien, str(x.get("pourquoi") or pq)[:240]))
    return out


def choisir(S1, S2, info1, info2, lang, duree_min: float, these: str = "", court: bool = False) -> dict | None:
    """{"comp", "ouvertures": [(vidéo, passage)], "points": [{"p1", "p2"|None, "lien", "pourquoi", "force"}]} ou None."""
    from . import commentaire as C
    n = 1 if court else max(3, min(8, round(duree_min / 2.2)))
    r1: list = []
    r2: list = []
    ok1, ok2 = C.borneur(S1, r1), C.borneur(S2, r2)
    regles = f"""Un extrait = des phrases CONSÉCUTIVES d'UNE vidéo, de {C.P_MIN:.0f} à {C.P_MAX:.0f} secondes au total, compréhensible seul, qui commence au
début d'une phrase et finit à la fin d'une phrase. start / end = NUMÉROS des phrases entre crochets, dans SA vidéo. Jamais une blague, une
transition, une salutation. Aucun extrait ne reprend les phrases d'un autre.
{C.VRAI_FAUX}"""
    corps = f"""
═══ VIDÉO 1 (LE RÉFÉRENTIEL) — titre « {info1.get('titre') or '?'} », {_nom(info1, 'chaîne inconnue')}{_date(info1)}
{_lignes(S1)}

═══ VIDÉO 2 — titre « {info2.get('titre') or '?'} », {_nom(info2, 'chaîne inconnue')}{_date(info2)}
{_lignes(S2)}"""
    prompt = f"""Un commentateur YouTube veut CROISER deux vidéos. La vidéo 1 est le référentiel : il la suit point par point, et montre à chaque fois
ce que la vidéo 2 lui répond. Exemples de rapports possibles : un avocat accuse sous serment, puis la personne qu'il met en cause parle ; un
ministre promet, puis on voit l'inverse ; un témoin raconte, puis un document ou un autre témoin le confirme ; LA MÊME PERSONNE dit une chose dans la vidéo 1 et le contraire dans la vidéo 2. À TOI de comprendre lequel.
IL A CHOISI CES DEUX VIDÉOS EXPRÈS : le rapport EXISTE, même si personne ne cite l'autre. Cherche plus loin que la réponse mot à mot : la vidéo 2 montre
peut-être LE RESPONSABLE de ce que dénonce la vidéo 1 (sers-toi de ce que tout le monde sait : qui dirigeait quoi, à quelle époque), son silence quand on
l'interroge, l'autre versant de la même affaire. Quelqu'un qui refuse de répondre est une réponse très forte.
Lis les DEUX transcriptions en entier avant de répondre. Tout ce que tu écris est en {lang['nom']}.

1. "v1" et "v2" : pour chaque vidéo, 2 phrases : qui parle (nom et fonction SEULEMENT s'ils sont dits ou dans le titre), où, et ce qui est affirmé.
   Demande-toi d'abord : est-ce la même personne dans les deux ? sinon, l'une parle-t-elle de l'autre ? sinon, qu'est-ce qui les relie ?
2. "rapport" : 2 phrases : ce qui relie vraiment les deux vidéos. "fil" : la question que le public veut voir tranchée du début à la fin.
3. "points" : les {n + 2 if not court else 3} points les plus forts de la vidéo 1, DANS L'ORDRE DE LA VIDÉO 1. Pour chacun :
   "v1" : l'extrait de la vidéo 1 qui le dit ; "v2" : l'extrait de la vidéo 2 qui lui répond LE PLUS DIRECTEMENT (même fait, même personne, même
   chiffre, même mécanisme) ; à défaut, l'extrait le plus fort de la vidéo 2 sur la même affaire (responsable, silence, autre versant). null est
   l'exception : AU MOINS DEUX POINTS SUR TROIS ont leur extrait de la vidéo 2 ; "lien" : un mot parmi {list(LIENS)} ; "pourquoi" : en une phrase, ce que l'extrait 2 fait
   à l'extrait 1 ; "force" : 0 à 10, l'effet sur le public quand il entend 1 puis 2.
   N'exagère jamais le rapport : s'il n'est pas direct, écris « responsable », « refuse_repondre » ou « meme_affaire », pas « contredit ». Choisis des
   extraits de la vidéo 2 DIFFÉRENTS et variés.
4. "ouvertures" : pour ouvrir, les moments les PLUS CHOQUANTS de CHAQUE vidéo : 2 de la vidéo 1 ET 2 de la vidéo 2 (les DEUX vidéos obligatoirement), 6 à 12 secondes ;
   {{"video": 1 ou 2}} ; PAS une phrase déjà prise dans "points" ; du plus fort au moins fort dans chaque vidéo ; le premier de chacune doit
   s'entrechoquer avec l'autre. "note" : 0 à 10.
{regles}
{('Angle du commentateur : ' + these) if these else ''}
Réponds UNIQUEMENT en JSON :
{{"v1": "", "v2": "", "rapport": "", "fil": "", "points": [{{"v1": {{"start": n, "end": n, "titre": "3 à 7 mots"}}, "v2": {{"start": n, "end": n, "titre": ""}} ou null,
"lien": "", "pourquoi": "", "force": n}}], "ouvertures": [{{"video": 1, "start": n, "end": n, "titre": "", "note": n}}]}}
{corps}"""
    comp, points, plan = {}, [], {}
    for essai in range(2):
        j = llm.ask_json(prompt, temperature=0.2 if essai == 0 else 0.4) or {}
        if not isinstance(j, dict):
            continue
        comp = {k: str(j.get(k) or "").strip() for k in ("v1", "v2", "rapport", "fil")} if j.get("points") else comp
        pris1: list = []
        points = []
        plan = j
        for x in j.get("points") or []:
            if not isinstance(x, dict):
                continue
            p1 = ok1(x.get("v1") or {})
            if not p1 or not _libre(p1, pris1):
                continue
            pris1.append(p1)
            p2 = ok2(x["v2"]) if isinstance(x.get("v2"), dict) else None
            try:
                force = float(x.get("force") or 0)
            except (TypeError, ValueError):
                force = 0.0
            points.append({"p1": p1, "p2": p2, "lien": x.get("lien") if x.get("lien") in LIENS else "autre",
                           "pourquoi": str(x.get("pourquoi") or "")[:240], "force": force})
        if any(p["p2"] for p in points):
            break
        print(f"   ! aucune paire utilisable (essai {essai + 1}/2 ; refusés : {'; '.join((r1 + r2)[-5:]) or 'aucune proposition'})")
    # un extrait de la vidéo 2 ne sert qu'une fois : à la paire la plus forte
    pris2: list = []
    for p in sorted((p for p in points if p["p2"]), key=lambda p: -p["force"]):
        if _libre(p["p2"], pris2):
            pris2.append(p["p2"])
        else:
            p["p2"] = None

    def juger(lst):
        for p, (g, lien, pq) in zip(lst, _verifier([(p["p1"], p["p2"], p["lien"], p["pourquoi"]) for p in lst], S1, S2, comp)):
            if g:
                p.update(lien=lien, pourquoi=pq, sur=True)
            else:
                print(f"   ✗ rapprochement refusé ({_fmt(p['p1']['start'])} ↔ {_fmt(p['p2']['start'])}) : {pq}")
                p.setdefault("refus", []).append(p["p2"])
                p["p2"] = None
    juger([p for p in points if p["p2"]])
    # points restés sans réponse : une 2e recherche, ciblée ; même vérification sévère
    seuls = [p for p in points if not p["p2"]]
    if seuls and not (court and any(p["p2"] for p in points)):
        dem = "\n".join(f"POINT {k} : « {p['p1']['citation'][:500]} »" + (f" (déjà refusé : {', '.join('[%d-%d]' % (r['a'], r['b']) for r in p['refus'])})" if p.get("refus") else "")
                        for k, p in enumerate(seuls))
        try:
            j = llm.ask_json(f"""Rapport entre deux vidéos : {comp.get('rapport')}
Pour chaque POINT (entendu dans la vidéo 1), cherche dans la transcription de la VIDÉO 2 le meilleur extrait à mettre en face : réponse directe si elle
existe, sinon le responsable, son refus de répondre, ou le moment le plus fort sur la même affaire. Donne UNE réponse par point, toutes différentes.
{regles}
Extraits de la vidéo 2 déjà pris : {', '.join('[%d-%d]' % (q['a'], q['b']) for q in pris2) or 'aucun'}.
{dem}
Réponds en JSON : {{"reponses": [{{"point": n, "start": n, "end": n, "titre": "3 à 7 mots en {lang['nom']}", "lien": "un mot parmi {list(LIENS)}", "pourquoi": "", "force": n}}]}}

VIDÉO 2 :
{_lignes(S2)}""", temperature=0.2) or {}
            nouv = []
            for x in j.get("reponses") or []:
                try:
                    p = seuls[int(x["point"])]
                except (KeyError, TypeError, ValueError, IndexError):
                    continue
                q = ok2(x)
                if q and not p["p2"] and _libre(q, [y["p2"] for y in points if y["p2"]] + (p.get("refus") or [])):
                    p.update(p2=q, lien=x.get("lien") if x.get("lien") in LIENS else "autre", pourquoi=str(x.get("pourquoi") or "")[:240])
                    nouv.append(p)
            juger(nouv)
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! 2e recherche impossible ({str(e)[:80]})")
            for p in seuls:
                if not p.get("sur"):
                    p["p2"] = None
    if not points:                     # réponse vide ou illisible : une panne
        raise SystemExit("IA indisponible : les deux vidéos n'ont pas pu être comparées. Rien n'est perdu, relance le prompteur.")
    # GARANTIE (31/12) : la 2e vidéo est toujours là, sur la moitié des points au moins. S'il en manque : ses moments les plus forts,
    # présentés pour ce qu'ils sont (« même affaire »), jamais comme une réponse directe
    mini = 1 if court else (min(n, len(points)) + 1) // 2
    manque = mini - sum(1 for p in points if p["p2"])
    if manque > 0:
        deja = [q for p in points for q in [p["p2"], *(p.get("refus") or [])] if q]
        forts = []
        try:
            _, forts = C.choisir(S2, lang, manque + 2, (these + " — " if these else "") + "sujet : " + (comp.get("rapport") or comp.get("v1") or ""), une_ouverture=True)
        except SystemExit:
            pass
        forts = [q for q in forts if _libre(q, deja)][:manque]
        vides = sorted((p for p in points if not p["p2"]), key=lambda p: -p["force"])[:len(forts)]
        for p, q in zip(sorted(vides, key=lambda p: p["p1"]["start"]), sorted(forts, key=lambda q: q["start"])):
            p.update(p2=q, lien="meme_affaire", pourquoi="les deux vidéos se complètent : " + (comp.get("rapport") or "même affaire"))
            print(f"   + {_fmt(p['p1']['start'])} : moment fort de la 2e vidéo ({_fmt(q['start'])}) mis en face : au public de juger")
    if not any(p["p2"] for p in points):
        raise SystemExit("2e vidéo : aucun passage utilisable (phrases trop courtes ou inaudibles ?). Relance, ou choisis une autre 2e vidéo.")
    # n points au plus : les paires d'abord (les plus fortes), puis les points seuls les plus forts ; remis dans l'ordre de la vidéo 1
    garde = sorted(points, key=lambda p: (not p["p2"], -p["force"]))[:n]
    if not court:                                          # points seuls : un tiers au plus (le croisement domine)
        np_ = sum(1 for p in garde if p["p2"])
        garde = [p for p in garde if p["p2"]] + [p for p in garde if not p["p2"]][:max(1 if np_ < 3 else 0, np_ // 2)]
    else:
        garde = [p for p in garde if p["p2"]][:1]
    garde.sort(key=lambda p: p["p1"]["start"])
    # ouvertures : jamais un extrait rejoué ensuite ; 30 s au plus ; la 2e / 3e seulement si elle est vraiment forte
    pris = {1: [p["p1"] for p in garde], 2: [p["p2"] for p in garde if p["p2"]]}
    ouv, tot = [], 0.0
    # DEUX VIDÉOS → LE HOOK FAIT ENTENDRE LES DEUX (01/01/2027) : le plus fort de la 1re, puis le plus fort de la 2e ; un 3e s'il est vraiment fort
    def note_(x):
        try:
            return float(x.get("note") or 0)
        except (TypeError, ValueError):
            return 0.0
    cand = sorted([x for x in (plan.get("ouvertures") or [])[:8] if isinstance(x, dict)], key=lambda x: -note_(x))
    if not court:
        for v in (1, 2):
            S_, ok_ = (S1, ok1) if v == 1 else (S2, ok2)
            choix = [o for o in (ok_(x) for x in cand if (2 if str(x.get("video")) == "2" else 1) == v) if o and _libre(o, pris[v])]
            o = next((o for o in choix if o["end"] - o["start"] <= 15), None)
            if not o:                                      # l'IA l'a oubliée (ou déjà prise) : on va chercher le meilleur moment libre de CETTE vidéo
                try:
                    o, reste = C.choisir(S_, lang, 3, these, une_ouverture=True)
                    o = next((y for y in [o] + reste if y and _libre(y, pris[v]) and y["end"] - y["start"] <= 15), None)
                except SystemExit:
                    o = None
            o = o or _libre_dense(S_, pris[v])
            if o:
                ouv.append((v, o))
                pris[v].append(o)
                tot += o["end"] - o["start"]
    for x in cand[:4] if not court or not ouv else []:
        if not isinstance(x, dict):
            continue
        v = 2 if str(x.get("video")) == "2" else 1
        o = (ok1 if v == 1 else ok2)(x)
        try:
            note = float(x.get("note") or 0)
        except (TypeError, ValueError):
            note = 0.0
        if not o or not _libre(o, pris[v]) or (ouv and (note < 8 or tot + o["end"] - o["start"] > C.OUV_MAX_TOTAL)):
            continue
        ouv.append((v, o))
        pris[v].append(o)
        tot += o["end"] - o["start"]
        if len(ouv) == (1 if court else 3):
            break
    if not ouv:                                            # aucune ouverture libre : le meilleur moment de la vidéo 1 encore jamais joué
        try:
            o, reste = C.choisir(S1, lang, 3, these, une_ouverture=True)
            o = next((x for x in [o] + reste if x and _libre(x, pris[1])), None)
        except SystemExit:
            o = None
        if not o and len(garde) > 2:                       # …sinon le point le plus faible devient l'ouverture
            f = min(garde, key=lambda p: (bool(p["p2"]), p["force"]))
            garde.remove(f)
            o = f["p1"]
        if not o:                                          # …sinon la plus longue suite de phrases libres (vidéos très courtes)
            for S, v in ((S1, 1), (S2, 2)):
                for a in range(len(S)):
                    b = a
                    while b + 1 < len(S) and S[b + 1]["t1"] - S[a]["t0"] <= 14:
                        b += 1
                    c = {"a": a, "b": b, "start": S[a]["t0"], "end": S[b]["t1"], "titre": "", "citation": " ".join(x["text"] for x in S[a:b + 1])}
                    if c["end"] - c["start"] >= 4 and _libre(c, pris[v]):
                        ouv = [(v, c)]
                        break
                if ouv:
                    break
        else:
            ouv = [(1, o)]
    if not ouv:
        return None
    return {"comp": comp, "points": garde, "ouvertures": ouv}


def _libre_dense(S: list, pris: list, maxi: float = 12.0) -> dict | None:
    """Sans IA : la suite de phrases libres (4 à 12 s) la plus dense en paroles."""
    best = None
    for a in range(len(S)):
        for b in range(a, len(S)):
            d = S[b]["t1"] - S[a]["t0"]
            if d > maxi:
                break
            c = {"a": a, "b": b, "start": S[a]["t0"], "end": S[b]["t1"], "titre": "", "citation": " ".join(x["text"] for x in S[a:b + 1])}
            if d >= 4 and _libre(c, pris) and (best is None or len(c["citation"]) > len(best["citation"])):
                best = c
    return best


def limiter(plan: dict, cap: float) -> None:
    """Extraits > cap secondes (25 % de ton commentaire, règles YouTube) : le point le plus faible saute EN ENTIER, jamais une moitié de paire."""
    def total():
        return sum(o["end"] - o["start"] for _, o in plan["ouvertures"]) + sum(q["end"] - q["start"] for p in plan["points"] for q in (p["p1"], p["p2"]) if q)
    while total() > cap and len(plan["ouvertures"]) > len({v for v, _ in plan["ouvertures"]}):    # une par vidéo toujours gardée
        k = max(i for i, (v, _) in enumerate(plan["ouvertures"]) if sum(x == v for x, _ in plan["ouvertures"]) > 1)
        plan["ouvertures"].pop(k)
    while total() > cap and len(plan["points"]) > 2:
        f = min(plan["points"], key=lambda p: (bool(p["p2"]), p["force"]))
        plan["points"].remove(f)
        print(f"   point {_fmt(f['p1']['start'])} écarté : trop d'extraits pour la durée de ton commentaire (règles YouTube)")


# ------------------------------------------------------------------ un seul fichier, dans l'ordre du script
def _dims(v):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:stream_side_data=rotation:format=duration:format_tags=comment",
                        "-of", "json", v], capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    st = (j.get("streams") or [{}])[0]
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    rot = next((abs(int(float(x.get("rotation") or 0))) for x in st.get("side_data_list") or [] if "rotation" in x), 0)
    if rot in (90, 270):
        w, h = h, w
    son = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index", "-of", "csv=p=0", v],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    f = j.get("format") or {}
    return {"w": w, "h": h, "dur": float(f.get("duration") or 0), "son": bool(son), "incruste": "sous-titres incrustés" in str((f.get("tags") or {}).get("comment") or "")}


def traduire_extraits(clips: list, v: int, video: str, mots: list, src: str, tgt: str, dossier: str) -> tuple:
    """Vidéo étrangère : SEULS ses extraits sont doublés et sous-titrés (une vidéo d'une heure coûte autant qu'une courte).
    Rend (vidéo des extraits traduits, mots horodatés) ; les extraits sont recalés dessus et « citation » = ce qu'on entend vraiment."""
    from . import commentaire as C, traduction_video
    qs = sorted((q for x, q in clips if x == v), key=lambda q: q["start"])
    brut = os.path.join(dossier, f"extraits{v}.mp4")
    w = monter([(v, q) for q in qs], {v: video}, {v: mots}, brut)
    w = [x for x in w if any(q["start"] - 0.02 <= (x["t0"] + x["t1"]) / 2 <= q["end"] + 0.02 for q in qs)]
    print(f"   🌍 {len(qs)} extrait(s) en « {src} » : traduits (le reste de la vidéo ne sert qu'à choisir)")
    dits: list = []
    video_t, mots_t, _ = traduction_video.traduire(brut, w, src, tgt, C.phrases, C.transcrire, None, dits)
    garde = []
    for k, q in enumerate(qs):
        a, z = q["start"] - 0.6, (qs[k + 1]["start"] if k + 1 < len(qs) else 1e9) - 0.6
        blocs = [d for d in dits if a <= d[0] < z]
        if not blocs:
            raise SystemExit("Traduction incomplète d'un extrait : relance le prompteur (rien n'est perdu).")
        fin = max(d[1] for d in blocs) + 0.4
        m = [x for x in mots_t if a <= (x["t0"] + x["t1"]) / 2 < min(z, fin)]       # Whisper invente parfois des mots dans un silence
        attendus = sum(len(d[2].split()) for d in blocs)
        if len(m) < 0.6 * attendus:                                             # réécoute ratée : le texte dit, réparti sur chaque bloc
            m = []
            for d0, d1, txt in blocs:
                ws = txt.split()
                pas = (d1 - d0) / max(1, len(ws))
                m += [{"w": x, "t0": round(d0 + i * pas, 3), "t1": round(d0 + (i + 1) * pas, 3)} for i, x in enumerate(ws)]
        q.update(start=round(max(0.0, min(m[0]["t0"], blocs[0][0]) - 0.05), 3), end=round(max(m[-1]["t1"], fin - 0.4) + 0.1, 3),
                 citation=" ".join(x["w"] for x in m))
        garde += m
    return video_t, garde


def reunir(video: str, nom: str, mots: list, S: list, ouv: dict, ps: list, lang: dict, etrangere: bool, traduction: dict) -> tuple:
    """UNE vidéo longue : extraits choisis réunis dans un petit fichier (traduits si besoin). Rend (vidéo, nom, mots, phrases)."""
    clips = [(1, q) for q in [ouv, *(ouv.get("suite") or []), *ps]]
    dossier = os.path.dirname(video) or "."
    base = os.path.splitext(os.path.basename(nom))[0]
    src = lang["video"]
    if etrangere:
        video, mots = traduire_extraits(clips, 1, video, mots, src, lang["code"], dossier)
    sortie = os.path.join(dossier, f"{base}__{lang['code'].upper() if etrangere else 'EXTRAITS'}.mp4")
    w = monter(clips, {1: video}, {1: mots}, sortie, "sous-titres incrustés" if etrangere else "")
    traduction.update({"origine": nom, "langue_origine": src, "fichier": sortie, "phrases": 0, "doublage_youtube": False, "extraits": len(clips)})
    if etrangere:
        from . import commentaire as C
        S = C.phrases(w) + S
        lang["video_origine"], lang["video"] = src, lang["code"]
    return sortie, os.path.basename(sortie), w, S


def monter(clips: list, videos: dict, mots: dict, sortie: str, note: str = "") -> list:
    """Écrit `sortie` : ouvertures, puis extraits dans l'ordre du script (avec une marge autour). Recale start / end de chaque extrait sur ce
    fichier et renvoie les mots horodatés du fichier. Même taille, même cadence, même volume pour les deux vidéos."""
    D = {v: _dims(f) for v, f in videos.items()}
    for v, d in D.items():
        if not d["w"] or not d["dur"]:
            raise SystemExit(f"Vidéo {v} illisible : {os.path.basename(videos[v])}")
    d1 = D[min(D)]
    W, H = (720, 1280) if d1["h"] > d1["w"] else (1280, 720)                # la vidéo 1 décide : horizontal ou vertical
    entrees, F, t, nouveaux = [], [], 0.0, []
    for k, (v, q) in enumerate(clips):
        a = max(0.0, q["start"] - MARGE_AV)
        b = min(D[v]["dur"], q["end"] + MARGE_AP)
        n = max(30, round((q["end"] + MARGE_AP - a) * 30))                  # toujours la même marge : fin de vidéo = dernière image tenue
        d = n / 30
        entrees += ["-ss", f"{a:.3f}", "-t", f"{max(0.5, b - a) + 0.2:.3f}", "-i", videos[v]]
        meme = (D[v]["h"] > D[v]["w"]) == (H > W)
        base = f"[{k}:v:0]fps=30,setpts=PTS-STARTPTS,"
        if meme:
            F.append(f"{base}scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1")
        else:                                                              # l'autre sens : image entière, fond flouté d'elle-même
            F.append(f"{base}split[a{k}][b{k}];[a{k}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=24:3,eq=brightness=-0.2[c{k}];"
                     f"[b{k}]scale={W}:{H}:force_original_aspect_ratio=decrease[d{k}];[c{k}][d{k}]overlay=(W-w)/2:(H-h)/2,setsar=1")
        F[-1] += f",tpad=stop_mode=clone:stop_duration={d:.3f},trim=end_frame={n},format=yuv420p[v{k}]"
        F.append((f"[{k}:a:0]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000"
                  if D[v]["son"] else "anullsrc=r=48000:cl=stereo") + f",apad,atrim=end={d:.4f},asetpts=PTS-STARTPTS[s{k}]")
        for w in mots[v]:
            if a <= (w["t0"] + w["t1"]) / 2 < min(b, a + d):
                nouveaux.append(dict(w, t0=round(max(0.0, w["t0"] - a) + t, 3), t1=round(w["t1"] - a + t, 3)))
        q.setdefault("source_start", round(q["start"], 3))
        q.setdefault("source_end", round(q["end"], 3))
        q.update(video=v, start=round(q["start"] - a + t, 3), end=round(q["end"] - a + t, 3))
        t += d
    F.append("".join(f"[v{k}][s{k}]" for k in range(len(clips))) + f"concat=n={len(clips)}:v=1:a=1[v][a]")
    meta = "Extraits réunis" + (" — sous-titres incrustés" if note or any(d["incruste"] for d in D.values()) else "")
    r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *entrees, "-filter_complex", ";".join(F), "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", "60", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                        "-movflags", "+faststart", "-metadata", f"comment={meta}", sortie], capture_output=True, text=True, timeout=7200)
    if r.returncode or not os.path.exists(sortie):
        raise SystemExit(f"Assemblage des deux vidéos impossible : {r.stderr.strip()[-300:]}")
    if abs(_dims(sortie)["dur"] - t) > 0.5:
        raise SystemExit(f"Assemblage des deux vidéos incomplet ({_dims(sortie)['dur']:.1f} s au lieu de {t:.1f} s)")
    return nouveaux


# ------------------------------------------------------------------ ce que l'écriture du script doit savoir
def _a_juger(p) -> bool:
    return p.get("video") == 2 and (p.get("paire") or {}).get("lien") in ("meme_affaire", "autre")


def a_vous_de_juger(ps: list, blocs: list, code: str) -> None:
    """Rapport non prouvé direct : la réaction laisse le public trancher, dans la langue du script (« À vous de juger. »), jamais « même affaire »."""
    f = JUGER.get(code)
    vus = [b for p, b in zip(ps, blocs) if _a_juger(p) and str(b.get("reaction") or "").strip()]
    if not f or not vus or any(f.rstrip(".").lower() in str(b.get("reaction")).lower() for b in blocs):
        return
    vus[-1]["reaction"] = vus[-1]["reaction"].rstrip() + " " + f


def consigne(plan: dict, ps: list, src1: str, src2: str, info1: dict, info2: dict, code: str = "fr") -> str:
    L = []
    for k, p in enumerate(ps, 1):
        if p["video"] == 1:
            L.append(f"  passage {k} = VIDÉO 1 ({src1})" + (f" ; le passage {k + 1} est mis en face : l'annonce et la réaction préparent ce choc, sans le révéler" if k < len(ps) and ps[k]["video"] == 2 else " ; seul"))
        else:
            q = p["paire"]
            L.append(f"  passage {k} = VIDÉO 2 ({src2}) : par rapport au passage {k - 1}, {LIENS[q['lien']]} — {q['pourquoi']}")
    c = plan["comp"]
    meme = any(p["video"] == 2 and p["paire"]["lien"] == "se_contredit" for p in ps)
    return f"""
═══ DEUX VIDÉOS CROISÉES (cette partie passe avant toute consigne contraire) ═══
La vidéo 1 est le fil conducteur ; la vidéo 2 lui répond, point par point.
Vidéo 1 ({src1}{_date(info1)}) : {c.get('v1')}
Vidéo 2 ({src2}{_date(info2)}) : {c.get('v2')}
Ce qui les relie : {c.get('rapport')}
Question que le public veut voir tranchée, posée dans l'une des deux premières réactions et tranchée (ou laissée ouverte honnêtement) à la fin : {c.get('fil')}
Rôle de chaque passage :
{chr(10).join(L)}
- L'intro ne présente PAS les vidéos (trop courte). C'est l'annonce ou la réaction du passage concerné qui le fait, en une phrase simple : qui parle dans chacune, et pourquoi les mettre face à face.
- À l'oral, jamais « vidéo 1 / vidéo 2 » : dis QUI parle (« l'avocat, sous serment », « l'homme qu'il accuse »). Un nom seulement s'il est dit ou dans un titre.
  Si une personne connue est nommée dans un titre ou dans une vidéo, dis son NOM et sa vraie fonction dès le hook ou l'annonce du passage 1, et à sa première apparition (le
  public doit savoir tout de suite qui c'est) ; jamais un titre gonflé (« patron de la santé ») ni une décision qu'il n'a pas prise.
- Ce qu'un élu ou un avocat lui reproche dans une question reste une ACCUSATION (« on l'accuse de… »), jamais un fait. Vouvoie toujours le public.
- Réaction APRÈS un passage de la vidéo 1 suivi d'une réponse : courte ; elle retient LE point précis et lance la question. L'annonce suivante enchaîne
  (« et maintenant, écoutez ce qu'en dit… ») sans dire ce qu'on va entendre.
- Réaction APRÈS le passage de la vidéo 2 : la plus longue ; elle met les deux phrases face à face, mot contre mot, dit ce que ça change, puis ce qui
  reste sans réponse.
- Chaque affirmation est attribuée à la BONNE vidéo : jamais les paroles de l'un dans la bouche de l'autre.
- Une personne mise en cause n'est JAMAIS présentée comme coupable : « celui que l'avocat met en cause », « selon lui… ». Deux versions qui s'opposent :
  « l'un des deux ne dit pas la vérité » ou « ces deux phrases ne vont pas ensemble », jamais « il ment » comme un fait.{chr(10) + "- C'est la MÊME personne dans les deux vidéos : le choc, c'est elle contre elle-même (« ça, c'est lui. Et ça, c'est encore lui. »). Dis laquelle est la plus ancienne SEULEMENT si les dates ci-dessus ou les vidéos le disent." if meme else ""}
- Dis le VRAI rapport, tel qu'il est écrit dans les rôles ci-dessus : pas de fausse contradiction. Rapport indirect ou « responsable » : explique en une phrase
  simple qui est cette personne et pourquoi elle est concernée (« lui, à l'époque, c'est lui qui… »), sans faire croire qu'elle répond à l'autre.{chr(10) + "- Rapport indirect : ne dis JAMAIS « c'est la même affaire » ni « ça n'a pas de lien direct ». Mets les deux phrases face à face et laisse le public trancher : « " + JUGER.get(code, JUGER["fr"]) + " » (cette formule, une ou deux fois au plus dans tout le script ; ailleurs, une question ouverte)." if any(_a_juger(p) for p in ps) else ""}
- « Refuse de répondre » : dis à quelle question, et laisse le silence peser (« il avait une question simple, et il se tait »). Se taire est un droit : c'est
  une question posée au public, jamais un aveu.
"""


def preparer(a, video1: str, nom1: str, words1: list, S1: list, lang: dict, video2: str, nom2: str, langue1: str = "") -> dict | None:
    """Tout le croisement. None = aucun lien solide (le commentaire se fait alors sur la vidéo 1 seule, et c'est dit)."""
    from . import commentaire as C, commentaire_short
    court = commentaire_short.actif()
    print(f"[croisé] 2e vidéo : {nom2}")
    info1 = C.infos_video(nom1)
    so = os.environ.pop("SOURCE_ORIGINE", None)            # la source d'origine donnée ne concerne que la vidéo 1
    info2 = C.infos_video(nom2)
    if so:
        os.environ["SOURCE_ORIGINE"] = so
    v1_langue = C.LANGUE_BRUTE[:]
    w2, code2 = C.transcrire(video2, "auto")
    l2 = (C.LANGUE_BRUTE[0] or code2 or "?")[:2].lower()
    C.LANGUE_BRUTE[:] = v1_langue
    if len(w2) < 20:
        raise SystemExit(f"2e vidéo « {nom2} » : transcription vide ou presque (vidéo sans parole ?). Donne une autre vidéo, ou relance sans 2e vidéo.")
    langue2 = l2 if l2 not in ("?", "") and l2 != lang["code"] and os.getenv("TRADUCTION_AUTO", "oui") != "non" else ""
    S2 = C.phrases(w2)
    print(f"   2e vidéo : {len(S2)} phrases, {_fmt(w2[-1]['t1'])}, « {l2} » — l'IA cherche ce qui relie les deux…")
    plan = choisir(S1, S2, info1, info2, lang, a.duree, a.these, court)
    if not plan:
        return None
    if not court:
        limiter(plan, max(75.0, C.EXTRAITS_MAX_PART * a.duree * 60))
    else:
        cs = commentaire_short
        plan["ouvertures"] = [(v, cs.raccourcir(o, words1 if v == 1 else w2, cs.OUV_MAX)) for v, o in plan["ouvertures"][:1]]
        for p in plan["points"]:
            p["p1"] = cs.raccourcir(p["p1"], words1, cs.PASSAGE_MAX)
            p["p2"] = cs.raccourcir(p["p2"], w2, cs.PASSAGE_MAX)
    propre = lambda t, n: re.sub(r"[^A-Za-z0-9]+", "-", __import__("unicodedata").normalize("NFKD", t).encode("ascii", "ignore").decode()).strip("-")[:n].strip("-")   # noqa: E731
    base = f"croise_{propre(info1.get('titre') or nom1, 26) or 'video'}_face_{propre(info2.get('titre') or nom2, 26) or 'video'}-confrontation"
    sortie = os.path.join(os.path.dirname(video1) or ".", base + ".mp4")
    vids, mots = {1: video1, 2: video2}, {1: words1, 2: w2}
    clips = list(plan["ouvertures"]) + [(v, q) for p in plan["points"] for v, q in ((1, p["p1"]), (2, p["p2"])) if q]
    for v, l in ((1, langue1), (2, langue2)):              # chaque vidéo étrangère : ses extraits (et eux seuls) sont traduits
        if l and any(x == v for x, _ in clips):
            vids[v], mots[v] = traduire_extraits(clips, v, vids[v], mots[v], l, lang["code"], os.path.dirname(video1) or ".")
    words = monter(clips, vids, mots, sortie)
    src1, src2 = _nom(info1, "la première vidéo"), _nom(info2, "la seconde vidéo")
    lab = {1: info1.get("chaine") or info1.get("titre") or "", 2: info2.get("chaine") or info2.get("titre") or ""}
    ps = []
    for p in plan["points"]:
        ps.append(dict(p["p1"], paire=p if p["p2"] else None, source=lab[1][:60]))
        if p["p2"]:
            ps.append(dict(p["p2"], paire=p, source=lab[2][:60]))
    ouvs = [dict(o, source=lab[v][:60]) for v, o in plan["ouvertures"]]
    n = sum(1 for p in plan["points"] if p["p2"])
    print(f"   rapport trouvé : {plan['comp'].get('rapport')}")
    for p in plan["points"]:
        print(f"   • {_fmt(p['p1']['source_start'])} (vidéo 1)" + (f" ↔ {_fmt(p['p2']['source_start'])} (vidéo 2) : {'à vous de juger' if p['lien'] == 'meme_affaire' else p['lien'].replace('_', ' ')} — {p['pourquoi']}" if p["p2"] else " : sans réponse solide dans la vidéo 2"))
    return {"plan": plan, "ps": ps, "ouv": dict(ouvs[0], suite=ouvs[1:]), "words": words, "video": sortie, "nom": os.path.basename(sortie), "paires": n,
            "S": (C.phrases(words) if langue1 or langue2 else []) + S1 + S2, "info": info1, "info2": info2,
            "consigne": consigne(plan, ps, src1, src2, info1, info2, lang["code"]),
            "contexte": f"VIDÉO 1 : {' '.join(s['text'] for s in S1)[:110000]}\n\nVIDÉO 2 : {' '.join(s['text'] for s in S2)[:110000]}"}
