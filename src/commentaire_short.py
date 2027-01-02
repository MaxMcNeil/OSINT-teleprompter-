"""⚡ COMMENTAIRE EN SHORT (28/12/2026) : la même vidéo / le même document, le même style de chaîne et la même structure
(extrait choc → citation célèbre → ta réaction à chaud → « écoutez ça » → ta réaction → question ouverte), en alternance toi / la vidéo, 20 à 55 secondes.
Le Montage lit "format": "short" dans la liste et monte en 9:16. Choix « format = short » du workflow (FORMAT_VIDEO)."""
from __future__ import annotations

import json
import os
import re
import shutil
import time

from . import config, conformite, document, hors_contexte, llm, structure, verif_commentaire
from . import ouverture, passages, regle_short

OUV_MAX, PASSAGE_MAX = 6.0, 9.0   # Short de 20 à 55 s au total, ta voix comprise
PASSAGES_MAX = 1                   # après l'ouverture : 1 à 3 extraits selon le contenu, TOI entre chacun


def actif() -> bool:
    return os.getenv("FORMAT_VIDEO", "").strip().lower().startswith("short")


def raccourcir(x: dict, words: list, maxi: float) -> dict:
    """Extrait ramené à `maxi` secondes : coupé à la dernière fin de phrase qui tient, sinon au dernier mot."""
    if x["end"] - x["start"] <= maxi:
        return x
    mots = [w for w in words if x["start"] - 0.05 <= w["t0"] and w["t1"] <= x["start"] + maxi]
    if not mots:
        return dict(x, end=x["start"] + maxi)
    fins = [i for i, w in enumerate(mots) if str(w["w"]).strip().endswith((".", "!", "?", "…", "؟")) and w["t1"] - x["start"] >= 4]
    if fins:
        mots = mots[: fins[-1] + 1]
    return dict(x, end=mots[-1]["t1"] + 0.15, citation=" ".join(str(w["w"]).strip() for w in mots))


def ecrire(lang: dict, style: str, these: str, source: str, entendu: list, contexte: str, consigne: str = "") -> dict:
    """Textes courts, dans le style de la chaîne. entendu : [citation d'ouverture, extrait 1, extrait 2…]."""
    extraits = entendu[1:]
    n = len(extraits)
    prompt = f"""Tu écris le texte d'un SHORT YouTube (20 à 55 SECONDES, extraits compris) où un commentateur RÉAGIT, en {lang['nom']}, dans le style de sa
chaîne : DU FEU — indignation, alerte, humour noir, ironie glaciale{', satire mordante' if style == 'satirique' else ''}.
LANGAGE COURANT, parlé, comme à des gens chez lui ; jamais le phrasé d'un présentateur de JT ; en arabe : arabe parlé très
simple. Phrases COURTES : 14 mots au plus. Chaque seconde compte : zéro salutation, zéro transition molle.{structure.regles_public(lang['code'])}
PROTECTION : ce qui vient de la source est ATTRIBUÉ (« selon {source} ») ; une accusation est une affirmation de la source, ou une
question ; tu n'inventes aucun fait, aucun chiffre, aucun lien. Jamais « nous / notre / on » pour parler de la France. Jamais
« écrivez X », « likez », « partagez », « abonnez-vous ».
{('Angle : ' + these) if these else ''}{consigne}
Le spectateur entend d'abord : « {entendu[0][:300]} », puis la 1re phrase de ton hook (elle porte le fait le plus dur et se comprend seule), puis une citation célèbre (ajoutée automatiquement, n'en écris pas), puis la suite de ton hook.
{passages.REGLE}
Écris :
- "hook" : 2 phrases, 18 mots au plus : ta réaction à chaud, le fait le plus choc, attribué, et une boucle ouverte ;
{('- "blocs" : EXACTEMENT ' + str(n) + ' objets, un par extrait à venir, dans l’ordre. Le public alterne entre toi et la vidéo : tu dois parler PLUS que les extraits (contenu transformé, pas une rediffusion). Chaque objet : "annonce" (12 mots au plus, donne envie d’entendre CET extrait sans le citer) et "reaction" (18 à 25 mots, APRÈS cet extrait : pourquoi c’est grave, une chose que le spectateur ignorait seulement si elle est certaine, une phrase qui claque ; jamais deux fois la même idée) ;') if n else '- "blocs" : un seul objet, "annonce" vide, "reaction" de 40 à 55 mots : pourquoi c’est grave et une phrase finale qui claque ;'}
- "conclusion" : 18 mots au plus : le verdict, puis une question OUVERTE qui divise et renvoie au début (boucle) ;
- "accroche" : 3 à 6 mots, le titre choc affiché à l'écran ;
- "titre" : titre YouTube, 80 caractères au plus, en question ou analyse (« Pourquoi… ? »), provocateur, fidèle ;
- "description" : 2 ou 3 phrases, puis 4 à 6 hashtags (sujet + noms clés), puis les mots-clés séparés par des virgules (sans écrire le mot « tags ») ;
- "tags" : 12 à 18 mots-clés de recherche, dont les 3 principales villes du ou des pays du sujet ;
- "sujet" : une phrase.
{chr(10).join(f'EXTRAIT {k} : « {x[:300]} »' for k, x in enumerate(extraits, 1))}
SOURCE (pour comprendre ; n'en cite rien d'autre) :
{contexte[:230000]}
Réponds UNIQUEMENT en JSON : {{"sujet": "", "accroche": "", "titre": "", "description": "", "tags": [], "hook": "",
"blocs": [{{"annonce": "", "reaction": ""}}], "conclusion": ""}}"""
    # RÉDACTION CONTRÔLÉE (cahier des charges Short) : chaque règle est vérifiée par le code ; l'IA réécrit ce qui manque
    meilleur, retour = None, ""
    for _ in range(4):
        j = llm.ask_json(prompt + retour, temperature=0.8) or {}
        bl = [x for x in j.get("blocs") or [] if isinstance(x, dict)][:max(1, n)]
        if not (j.get("hook") and j.get("conclusion") and len(bl) == max(1, n)
                and all(x.get("reaction") and (x.get("annonce") or not n) for x in bl)):
            continue
        j["blocs"] = bl
        defauts = regle_short.defauts_commentaire(j)
        if meilleur is None or len(defauts) < meilleur[0]:
            meilleur = (len(defauts), j)
        if not defauts:
            break
        print("   réécriture : " + " · ".join(defauts))
        retour = "\n\nTA RÉPONSE PRÉCÉDENTE NE RESPECTE PAS CES RÈGLES, corrige-les toutes : " + " ; ".join(defauts)
    if meilleur is None:
        raise SystemExit("Short : script non écrit (réponse IA incomplète) — relance.")
    j, bl = meilleur[1], meilleur[1]["blocs"]
    corr = lambda t: hors_contexte.corriger(str(t or ""), lang["code"], llm.ask_json)[0] if t else ""   # noqa: E731
    j["blocs"] = [{"annonce": corr(x.get("annonce")), "reaction": corr(x["reaction"])} for x in bl]
    j.update(hook=corr(j["hook"]), conclusion=corr(j["conclusion"]))
    try:        # 🔥 noté, réécrit s'il est mou, jugé fidèle ; jamais plus long qu'avant
        passages.commentaire(j, " ".join(str(x) for x in entendu) + "\n" + str(contexte or "")[:60000], lang["nom"], llm.ask_json, court=True)
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! passages forts ignorés ({str(e)[:80]})")
    # filet final, sans IA : salutation d'ouverture et appels à s'abonner retirés
    j["hook"] = regle_short.nettoyer(j["hook"]) or j["hook"]
    j["conclusion"] = regle_short.nettoyer(j["conclusion"]) or j["conclusion"]
    j["blocs"] = [{"annonce": x["annonce"], "reaction": regle_short.nettoyer(x["reaction"]) or x["reaction"]} for x in j["blocs"]]
    return j


def finir(j: dict, lang: dict, source_txt: str, video_ou_doc: str, these: str):
    """Faits vérifiés sur le web + citation célèbre. Renvoie (textes de tête, faits)."""
    tx = {"hook": j["hook"], "intro": "", "conclusion": j["conclusion"], "blocs": [dict(x) for x in j["blocs"]]}
    faits = verif_commentaire.relire_tx(tx, source_txt, lang, llm)
    j.update(hook=tx["hook"], conclusion=tx["conclusion"], blocs=tx["blocs"])
    ctx = {"sujet": j.get("sujet") or video_ou_doc, "these": these or "", "lang": lang, "points": [{"intitule": j.get("accroche") or ""}]}
    try:
        cit = structure.citation_text(structure.citation(ctx), lang["code"])
    except Exception as e:  # noqa: BLE001
        print(f"   ! citation d'ouverture impossible ({str(e)[:60]})")
        cit = ""
    return cit, faits


def youtube(j: dict, source: str) -> dict:
    return {"accroche": str(j.get("accroche") or "").strip(" .\"«»")[:60], "titre": str(j.get("titre") or "").strip()[:95],
            "description": str(j.get("description") or "").strip(), "tags": [str(t).strip() for t in j.get("tags") or [] if str(t).strip()],
            "source": source}


def ecrire_dossier(d: str, lignes: list, faits: dict, lang: dict, data: dict, nom_json: str, requete: dict, t0: float) -> None:
    code = lang["code"]
    tete = {"ar": "▶ 🎙 COMMENTAIRE SHORT · اقرأ حتى النهاية : تسجيلك يذهب وحده إلى المونتاج"}.get(
        code, "▶ 🎙 COMMENTAIRE SHORT (20 à 55 secondes) · lis jusqu'au bout : ton enregistrement part tout seul au montage")
    txt, n = conformite.nettoyer("\n".join(lignes).strip() + "\n")
    try:
        from . import charte
        charte.verifier(txt, code, d, genre="commentaire", court=True)   # Short : son propre cahier des charges
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! contrôle charte ignoré ({str(e)[:80]})")
    if n:
        print(f"   conformité : {n} phrase(s) retirée(s) ou raccourcie(s)")
    if not faits["ok"]:
        tete += "\n\n" + verif_commentaire.ALERTE.get(code, verif_commentaire.ALERTE["fr"])
    w = lambda f, c: open(os.path.join(d, f), "w", encoding="utf-8").write(c)   # noqa: E731
    w("script_teleprompter.txt", tete + "\n\n" + txt)
    w("verification.md", verif_commentaire.rapport(faits))
    yt = data["youtube"]
    w("script_annote.md", f"# ⚡ Short : {yt['titre']}\n\nÉcran : **{yt['accroche']}**\n\n{txt}\n## YouTube\n\n{yt['titre']}\n\n{yt['description']}\n")
    data = {**data, "script": txt}      # le texte lu : le montage cale chaque extrait dessus
    w(nom_json, json.dumps(data, ensure_ascii=False, indent=1))
    w("requete.json", json.dumps(requete, ensure_ascii=False))
    mots = len(txt.split())
    msg = f"**⚡ Short commentaire — {yt['titre']}**\n\nScript : {mots} mots à lire ≈ {mots / 150:.1f} min · {round(time.time() - t0)} s"
    print(msg)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(msg + "\n\n" + txt + "\n")


def video(a, out_root, lang, S, words, ouv, ps, info, video_nom, declencheur, traduction, t0, croise=None) -> str:
    ouv = dict(ouv) if croise else raccourcir(ouv, words, OUV_MAX)
    ouv["suite"] = []
    ps = ps[:2] if croise else [raccourcir(x, words, PASSAGE_MAX) for x in ps[:PASSAGES_MAX]]   # croisé : la phrase, puis sa réponse
    if not ps:
        raise SystemExit("Short : aucun passage fort trouvé dans la vidéo.")
    source = f"la chaîne « {info['chaine']} »" if info.get("chaine") else "l'auteur de cette vidéo"
    tout = " ".join(x["text"] for x in S)
    print(f"[3/4] Short : écriture du script ({len(ps)} extrait(s) après l'ouverture)…")
    j = ecrire(lang, a.style, a.these, source, [ouv["citation"]] + [p["citation"] for p in ps], croise["contexte"] if croise else f"Titre : {info.get('titre')}\n{tout}", croise["consigne"] if croise else "")
    cit, faits = finir(j, lang, tout, video_nom, a.these)
    if croise:
        from .croise import a_vous_de_juger
        a_vous_de_juger(ps, j["blocs"], lang["code"])
    dec = declencheur.upper()
    lignes = [x for t in ouverture.choc_puis_citation(j["hook"], cit) for x in (t, "")]      # le fait d'abord, la citation juste après
    for p, bl in zip(ps, j["blocs"]):
        lignes += [bl["annonce"], "", f"🎬 {dec} !", "", f"[ ne pas lire — on entend : « {p['citation'][:320]} » ]", "",
                   bl["reaction"], ""]
    lignes += [j["conclusion"]]
    nom = re.sub(r"[^\w-]+", "-", os.path.splitext(video_nom)[0])[:40].strip("-") or "video"
    d = os.path.join(out_root, time.strftime("%Y-%m-%d_%Hh%M") + f"_commentaire-short-{nom}")
    os.makedirs(d, exist_ok=True)
    champs = ("start", "end", "titre", "citation")
    data = {"version": 1, "format": "short", "video": video_nom, "langue": lang["code"], "declencheur": declencheur,
            "ouverture": {k: ouv[k] for k in champs}, "ouvertures": [{k: ouv[k] for k in (*champs, "source") if k in ouv}],
            "passages": [{"n": i, **{k: p[k] for k in champs}, **({"source": p["source"]} if p.get("source") else {}), "annonce": bl["annonce"]}
                         for i, (p, bl) in enumerate(zip(ps, j["blocs"]), 1)],
            "youtube": youtube(j, str(info.get("chaine") or "")), "transcription": words}
    ecrire_dossier(d, lignes, faits, lang, data, "passages.json",
                   {"mode": "commentaire", "format": "short", "video": video_nom, "duree": 1, "langue": lang["code"]}, t0)
    if traduction:   # la vidéo traduite est déposée dans Drive par le workflow (le Montage coupe là-dedans)
        open(os.path.join(d, "video_traduite.json"), "w", encoding="utf-8").write(
            json.dumps(dict(traduction, fichier_nom=video_nom), ensure_ascii=False, indent=1))
    return d


def doc(a, out_root, lang, D, R, src, nom, travail, tete_cit, fin_cit, t0) -> str:
    court = lambda x: len(str(x.get("lu") or "").split())   # noqa: E731
    ouv = min(R["ouvertures"], key=court)
    autres = [x for x in R["passages"] if x["citation"] != ouv["citation"] and court(x) <= 22]          # 55 s au total
    ps = autres[:PASSAGES_MAX]
    meta = R["meta"]
    source = str(meta.get("source") or "ce document")
    texte = document.texte_pages(D, 20000)
    print("[3/5] Short : écriture du script du Short…")
    j = ecrire(lang, a.style, a.these, source, [ouv["lu"]] + [p["lu"] for p in ps], texte)
    cit, faits = finir(j, lang, texte, nom, a.these)
    T, F = tete_cit.get(lang["code"], tete_cit["fr"]), fin_cit.get(lang["code"], fin_cit["fr"])
    lignes = [T, "", f"« {ouv['lu']} »", "", F, ""]
    lignes += [x for t in ouverture.choc_puis_citation(j["hook"], cit) for x in (t, "")]      # le fait d'abord, la citation juste après
    if ps:
        for p, bl in zip(ps, j["blocs"]):
            lignes += [bl["annonce"], "", T, "", f"« {p['lu']} »", "", F, "", bl["reaction"], ""]
    else:
        lignes += [j["blocs"][0]["reaction"], ""]
    lignes += [j["conclusion"]]
    base = re.sub(r"[^\w-]+", "-", str(meta.get("titre") or os.path.splitext(nom)[0]))[:40].strip("-") or "document"
    d = os.path.join(out_root, time.strftime("%Y-%m-%d_%Hh%M") + f"_commentaire-doc-short-{base}")
    os.makedirs(os.path.join(d, "pages"), exist_ok=True)
    utiles = [ouv] + ps
    pages = []
    from PIL import Image
    for pn in sorted({x["page"] for x in utiles}):
        img = document.exporter_page(D["pages"][pn - 1], travail)
        dst = f"page-{pn:03d}.jpg"
        shutil.copy(img, os.path.join(d, "pages", dst))
        with Image.open(img) as im:
            w, h = im.size
        pages.append({"n": pn, "image": dst, "w": w, "h": h})
    cle = lambda x: {k: x.get(k) for k in ("page", "citation", "lu", "lignes", "titre") if x.get(k) is not None}   # noqa: E731
    data = {"version": 1, "format": "short", "mode": "document", "langue": lang["code"], "langue_document": src,
            "document": {"nom": nom, "fichiers": [os.path.basename(f) for f in a.fichiers_doc],
                         **{k: meta.get(k) or "" for k in ("type", "titre", "source", "date")}, "officiel": bool(meta.get("officiel"))},
            "pages": pages, "ouvertures": [cle(ouv)], "passages": [cle(p) for p in ps], "renvois": [],
            "youtube": youtube(j, source), "dossier": os.path.basename(d)}
    ecrire_dossier(d, lignes, faits, lang, data, "document.json",
                   {"mode": "commentaire-document", "format": "short", "document": nom, "duree": 1, "langue": lang["code"]}, t0)
    return d
