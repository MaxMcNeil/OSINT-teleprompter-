"""LE LIVE PENSÉ POUR ÊTRE RECOUPÉ (Shorts + reportages), dès l'écriture du script.

Après l'écriture, UN appel IA « monteur » choisit dans le texte FINAL (celui du prompteur) :
  - des SHORTS : un passage d'un seul tenant (70 à 140 mots, ~30 à 55 s) qui se comprend SEUL, ouvre sur le choc et finit sur
    une chute ; sa 1re phrase peut être réécrite pour être comprise sans le reste (sans aucun fait nouveau) ;
  - des VIDÉOS (reportages) : un chapitre entier, dont les 2 premières phrases servent de DÉBUT de vidéo et une phrase de FIN
    (écrite par l'IA, sans fait nouveau) referme le sujet — elle sert aussi de conclusion au chapitre pendant le live.
Au prompteur, ces passages sont encadrés de lignes « ▶ » (affichées, jamais suivies par la voix) : 🎬 SHORT / 📼 VIDÉO
= À LIRE MOT POUR MOT (l'appli Prompteur les souligne en jaune), pour que le découpage automatique les retrouve.
Sortie decoupe.json : textes exacts + titre, description, hashtags de chaque Short et de chaque vidéo, prêts à publier.

Robustesse : IA indisponible / réponse invalide / passage introuvable → rien n'est marqué (le script reste exactement le même).
DECOUPE=0 : désactivé."""
import json
import os
import re

from . import passages, regle_short

SEP = re.compile(r"(?<=[.!?…؟])(\s+)")
LETTRES = "ABCD"
AR = {"A": "أ", "B": "ب", "C": "ج", "D": "د"}
HORS_SUJET = re.compile(r"^#(تيك_?توك|دويتو|اكسبلور|explore|ترند|trend|fyp|foryou|viral|tiktok|ال?شعب_?الصيني_?ماله_?حل)$", re.I)


def actif():
    return os.getenv("DECOUPE", "1").strip() != "0"


def _phrases(t):
    """[(phrase, séparateur qui suit)] — rejoindre phrase+sep redonne le texte exact (paragraphes compris)."""
    parts = SEP.split(str(t or "").strip())
    out = []
    for k in range(0, len(parts), 2):
        if parts[k].strip():
            out.append([parts[k], parts[k + 1] if k + 1 < len(parts) else ""])
    return out


def _mots(t):
    return len(str(t).split())


# hashtag d'un pays du Golfe sur un sujet qui ne le concerne pas = désabonnements (mesuré) → retiré
PAYS = [(re.compile(r"^#(السعودية|السعوديه|المملكة|saudi|arabiesaoudite)", re.I), re.compile(r"سعود|الرياض|جدة|المملكة|saoudi|saudi|riyad", re.I)),
        (re.compile(r"^#(عمان|سلطنة_?عمان|oman)$", re.I), re.compile(r"عُ?مان|مسقط|oman|mascate", re.I)),
        (re.compile(r"^#(الكويت|koweit|kuwait)$", re.I), re.compile(r"كويت|koweït|koweit|kuwait", re.I)),
        (re.compile(r"^#(الإمارات|الامارات|emirats|uae)", re.I), re.compile(r"إمارات|امارات|دبي|أبو ?ظبي|émirats|emirats|dubai|dubaï|abou ?dhabi", re.I))]
ARABE = re.compile(r"[\u0600-\u06FF]")


def _pertinent(h, texte):
    for r, nom in PAYS:
        if r.match(h):
            return bool(nom.search(texte or ""))
    return True


def _meta(x, texte=""):
    hs = []
    for h in x.get("hashtags") or []:
        h = "#" + re.sub(r"\s+", "_", str(h).lstrip("#").strip())
        if len(h) > 2 and not HORS_SUJET.match(h) and _pertinent(h, texte):
            hs.append(h)
    return {"titre": str(x.get("titre") or "").strip()[:100], "description": str(x.get("description") or "").strip(),
            "hashtags": hs[:6], "tags": [str(t).lstrip("#").strip() for t in (x.get("tags") or []) if str(t).strip()][:12]}


def choisir(sections, code, chaine, ask_json, podcast=False):
    """sections = [{"titre", "kind", "text"(propre)}]. Renvoie {"shorts": [...], "videos": [...]} validé, ou None."""
    if not actif():
        return None
    cand = [i for i, s in enumerate(sections) if s.get("kind") in ("hook", "chapter", "liens", "outro")]
    if not cand:
        return None
    liste = "\n\n".join(f"SECTION {i + 1} — {sections[i].get('kind')} — « {sections[i].get('titre', '')} »\n" +
                        "\n".join(f"  [{k}] {p}" for k, (p, _) in enumerate(_phrases(sections[i]["text"]))) for i in cand)
    golfe = code == "ar"
    langue = "en ARABE parlé très simple, comme le script (jamais littéraire), sans aucune lettre latine" if golfe else ("en français" if code == "fr" else f"dans la langue du script ({code})")
    VID = ("2) VIDÉOS : AUCUNE — cet épisode de podcast EST déjà la vidéo longue → \"videos\": []." if podcast else
           """2) VIDÉOS (reportages 📼 publiés en Première) : c'est le CONTENU qui décide, jamais un nombre fixe — pense à en proposer
   dès qu'une section de type chapter fait un vrai reportage autonome et fort (souvent 1, parfois 2, 0 si rien ne tient seul).
   En live, pendant une vidéo 📼 l'écran disparaît (caméra seule) : préfère une section de 3 à 4 minutes de lecture
   (environ 400 à 560 mots), jamais une section de plus de 5 minutes (≈ 700 mots), et jamais deux vidéos dans des sections voisines.
   "fin" : 1 ou 2 phrases LANGUE qui referment le sujet comme une fin de reportage (bilan + question ouverte au public), SANS fait
   nouveau, sans « likez / abonnez-vous », sans « ce live », sans « nous ».""")
    VID = VID.replace("LANGUE", langue)
    p = f"""Tu es le monteur d'une chaîne YouTube d'actualité (« {chaine} ») : tu prépares les SHORTS et les REPORTAGES qui seront
découpés dans l'enregistrement de ce {"podcast" if podcast else "live"}. Voici le script, section par section, phrase par phrase (numéros entre crochets).
{liste}

1) SHORTS : autant que le CONTENU le mérite, jamais un nombre fixe (24/12/2026) — seulement les passages VRAIMENT choc (au plus un par section) ;
   jamais un passage moyen pour faire du nombre, 0 si rien n'est assez fort ; chacun = phrases CONSÉCUTIVES d'une même section, 60 à 130 mots au
   total (20 à 50 s). UNE seule idée, aucun bonjour ni introduction, jamais d'appel à s'abonner. Il sera ensuite renforcé selon la règle ci-dessous : choisis ce qui s'en approche le plus. Le passage doit se comprendre SEUL (sans le reste {"de l'épisode" if podcast else "du live"}), ouvrir sur le fait le plus choc et finir sur une
   chute forte (chiffre, question, accusation attribuée). Si sa 1re phrase dépend du contexte (« il », « ce pays », « cette
   affaire »), donne "debut_autonome" : la même phrase réécrite pour être comprise seule, SANS AUCUN fait nouveau.
{VID}
{passages.REGLE}
3) Pour chaque Short et chaque vidéo : "titre" (strictement vrai d'après le script : « imposable en totalité » n'est pas « taxé à 100 % » ; provocateur et original, 70 caractères max, {langue}), "description" (2 phrases,
   {langue}), "hashtags" (4 à 6, et pour un Short le titre est une question ou une analyse : pays et sujet RÉELS DU PASSAGE seulement, jamais de tendance hors sujet{" ; un pays du Golfe UNIQUEMENT s'il est concerné par ce passage, et alors dans l'ordre Arabie saoudite, Oman, Koweït, Émirats" if golfe else ""}),
   "tags" (8 à 12 mots-clés de recherche, sans #).
Réponds UNIQUEMENT en JSON : {{"shorts": [{{"section": n, "de": k, "a": k, "debut_autonome": "", "titre": "…", "description": "…",
"hashtags": ["#…"], "tags": ["…"]}}], "videos": [{{"section": n, "fin": "…", "titre": "…", "description": "…", "hashtags": ["#…"], "tags": ["…"]}}]}}"""
    try:
        j = ask_json(p)
    except BaseException as e:       # quota / délai (SystemExit compris) : le script part sans passages marqués
        if type(e).__name__ == "IAPayanteEpuisee":   # crédits payants épuisés : arrêt net
            raise
        if isinstance(e, KeyboardInterrupt):
            raise
        print(f"   ! découpage Shorts/vidéos : IA indisponible ({str(e)[:80]}) → script sans passages marqués")
        return None
    if podcast and isinstance(j, dict):
        j["videos"] = []                    # l'épisode EST la vidéo longue : jamais de 📼 reportage à recouper
    refus = []
    choix = valider(j, sections, refus)
    if refus:           # l'IA corrige ses passages non conformes (une seule fois) ; on ne garde la 2e réponse que si elle est meilleure
        print("   découpe : nouvel essai pour " + " · ".join(refus))
        try:
            j2 = ask_json(p + "\n\nTA RÉPONSE PRÉCÉDENTE A DES SHORTS REFUSÉS, choisis d'autres bornes de phrases : " + " ; ".join(refus))
            if podcast and isinstance(j2, dict):
                j2["videos"] = []
            c2 = valider(j2, sections)
            n1, n2 = (len((c or {}).get("shorts") or []) for c in (choix, c2))
            if n2 > n1:
                choix = {"shorts": c2["shorts"], "videos": (choix or {}).get("videos") or c2["videos"]}
        except (Exception, SystemExit) as e:  # noqa: BLE001 - la 1re réponse reste valable
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   découpe : 2e essai impossible ({str(e)[:60]}), 1re réponse gardée")
    return choix


VIDEO_MOTS_MAX = 700        # ≈ 5 min de lecture : au-delà, trop longtemps sans écran en live (mesuré le 25/12 : 8 min de caméra seule → audience divisée par 2)


def valider(j, sections, refus=None):
    shorts, videos, pris = [], [], set()
    j = j if isinstance(j, dict) else {}
    for s in j.get("shorts") or []:
        try:
            i, de, a = int(s.get("section")) - 1, int(s.get("de")), int(s.get("a"))
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(sections)) or i in pris or sections[i].get("kind") not in ("hook", "chapter", "liens", "outro"):
            continue
        ph = _phrases(sections[i]["text"])
        if not (0 <= de <= a < len(ph)):
            continue
        raison = regle_short.passage_ok(" ".join(p for p, _ in ph[de:a + 1]))
        if raison:
            print(f"   découpe : short écarté (section {i + 1}) : {raison}")
            if refus is not None:
                refus.append(f"section {i + 1}, phrases {de} à {a} : {raison}")
            continue
        pris.add(i)
        debut = str(s.get("debut_autonome") or "").strip()
        if debut and (bool(ARABE.search(debut)) != bool(ARABE.search(ph[de][0])) or _mots(debut) > _mots(ph[de][0]) * 2 + 8):
            debut = ""                                   # autre langue que le script / réécriture délirante
        shorts.append({"i": i, "de": de, "a": a, "debut": debut, "meta": _meta(s, sections[i].get("titre", "") + " " + sections[i]["text"])})
    for v in j.get("videos") or []:
        try:
            i = int(v.get("section")) - 1
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(sections)) or sections[i].get("kind") != "chapter" or any(x["i"] == i for x in videos) or len(videos) >= 3:
            continue
        if len(_phrases(sections[i]["text"])) < 6:
            continue
        if _mots(sections[i]["text"]) > VIDEO_MOTS_MAX:
            print(f"   découpe : vidéo écartée (section {i + 1}) : {_mots(sections[i]['text'])} mots, trop longue sans écran en live")
            continue
        if any(abs(x["i"] - i) == 1 for x in videos):
            continue                                   # deux vidéos voisines = trop longtemps en caméra seule
        fin = str(v.get("fin") or "").strip()
        if fin and bool(ARABE.search(fin)) != bool(ARABE.search(sections[i]["text"])):
            fin = ""
        videos.append({"i": i, "fin": fin, "meta": _meta(v, sections[i].get("titre", "") + " " + sections[i]["text"])})
    return {"shorts": shorts, "videos": videos} if shorts or videos else None


OUVERTURE_MOTS = 200        # ≈ 80 premières secondes d'une vidéo


def _tete(ph, mots_min, phrases_min, stop):
    """Nombre de phrases du début à retravailler (jamais au-delà de stop)."""
    n = k = 0
    while k < stop and (n < mots_min or k < phrases_min):
        n += _mots(ph[k][0])
        k += 1
    return k


def _poser(ph, de, a, texte):
    """Remplace les phrases de..a par un nouveau texte (les paragraphes autour ne bougent pas). Renvoie (liste, nombre de phrases posées)."""
    neuf = _phrases(texte)
    for x in neuf[:-1]:
        x[1] = x[1] or " "
    neuf[-1][1] = ph[a][1]
    return ph[:de] + neuf + ph[a + 1:], len(neuf)


def renforcer(sections, choix, nom_langue, ask_json):
    """PASSAGES FORTS : Shorts, débuts de vidéos et ouvertures de chapitres notés, réécrits s'ils sont mous, jugés (voir passages.py).
    Modifie sections[i]["text"] et choix. Ne change rien si l'IA manque ou si la réécriture n'est pas fidèle ET meilleure."""
    if not passages.actif():
        return 0
    source = "\n\n".join(f"« {s.get('titre', '')} »\n{s['text']}" for s in sections if str(s.get("text") or "").strip())
    S = {x["i"]: x for x in (choix or {}).get("shorts") or []}
    V = {x["i"]: x for x in (choix or {}).get("videos") or []}
    P, items, plan = {}, [], {}
    joint = lambda ph, a, b: "".join(p + q for p, q in ph[a:b]).strip()      # noqa: E731
    for i, sec in enumerate(sections):
        kind = sec.get("kind")
        if kind not in ("hook", "chapter", "liens", "outro") or not str(sec.get("text") or "").strip():
            continue
        ph = P[i] = _phrases(sec["text"])
        s, v = S.get(i), V.get(i)
        stop = len(ph)
        if s:
            if s["debut"]:
                ph[s["de"]][0], s["debut"] = s["debut"], ""
            stop = s["de"]
            items.append({"id": f"SHORT-{i + 1}", "type": "short", "texte": _plat(joint(ph, s["de"], s["a"] + 1)), "titre": s["meta"]["titre"],
                          "avant": joint(ph, 0, s["de"]), "apres": joint(ph, s["a"] + 1, len(ph)), "lieu": sec.get("titre", "")})
        if v:
            k = _tete(ph, OUVERTURE_MOTS, 3, min(stop, len(ph) - 3))
            if k >= 2:
                hors = range(s["de"], s["a"] + 1) if s else ()
                plan[i] = k
                items.append({"id": f"VIDEO-{i + 1}", "type": "video", "texte": joint(ph, 0, k), "apres": joint(ph, k, len(ph)), "titre": v["meta"]["titre"],
                              "fin": v["fin"], "phrases": [(q, ph[q][0]) for q in range(k, len(ph)) if q not in hors], "lieu": sec.get("titre", "")})
        elif kind in ("chapter", "hook"):
            k = _tete(ph, OUVERTURE_MOTS if kind == "hook" else 35, 2, min(stop, len(ph) if kind == "hook" else len(ph) - 2))
            if k >= 1 and not (s and k < 2):
                plan[i] = k
                items.append({"id": f"DOSSIER-{i + 1}" if kind == "chapter" else f"OUVERTURE-{i + 1}", "type": "dossier" if kind == "chapter" else "ouverture",
                              "texte": joint(ph, 0, k), "avant": str(sections[i - 1].get("text") or "") if i else "", "apres": joint(ph, k, len(ph)), "lieu": sec.get("titre", "")})
    R = passages.ameliorer(items, nom_langue, source, ask_json)
    for i, ph in P.items():
        s, v = S.get(i), V.get(i)
        xs, xo = R.get(f"SHORT-{i + 1}"), R.get(f"VIDEO-{i + 1}") or R.get(f"DOSSIER-{i + 1}") or R.get(f"OUVERTURE-{i + 1}")
        if xo:
            for k, t in (xo.get("retouches") or {}).items():
                ph[k][0] = t
        if s and xs and not regle_short.passage_ok(xs["texte"]):
            ph, n = _poser(ph, s["de"], s["a"], _plat(xs["texte"]))
            s["a"] = s["de"] + n - 1
            s["meta"]["titre"] = (xs.get("titre") or s["meta"]["titre"])[:100]
        if xo:
            k = plan[i]
            ph, n = _poser(ph, 0, k - 1, xo["texte"])
            if s:
                s["de"], s["a"] = s["de"] + n - k, s["a"] + n - k
            if v:
                v["fin"] = xo.get("fin") or v["fin"]
                v["meta"]["titre"] = (xo.get("titre") or v["meta"]["titre"])[:100]
        sections[i]["text"] = "".join(p + q for p, q in ph).rstrip()
    return len(R)


def _ligne(code, quoi, x=""):
    if code == "ar":
        return {"S": f"▶ 🎬 مقطع قصير {x} · اقرأ حرفيًا ⬇", "Sf": f"▶ ⏹ نهاية المقطع القصير {x}",
                "VD": f"▶ 📼 فيديو {AR.get(x, x)} · البداية · اقرأ حرفيًا ⬇", "VDf": "▶ ⏹ نهاية بداية الفيديو",
                "VF": f"▶ 📼 فيديو {AR.get(x, x)} · الخاتمة · اقرأ حرفيًا ⬇", "VFf": f"▶ ⏹ نهاية الفيديو {AR.get(x, x)}"}[quoi]
    return {"S": f"▶ 🎬 SHORT {x} · À LIRE MOT POUR MOT ⬇", "Sf": f"▶ ⏹ fin du short {x}",
            "VD": f"▶ 📼 VIDÉO {x} · DÉBUT · À LIRE MOT POUR MOT ⬇", "VDf": "▶ ⏹ fin du début de vidéo",
            "VF": f"▶ 📼 VIDÉO {x} · FIN · À LIRE MOT POUR MOT ⬇", "VFf": f"▶ ⏹ fin de la vidéo {x}"}[quoi]


def _plat(t):
    return " ".join(str(t).split())


def marquer(sections, choix, code):
    """Renvoie (textes du prompteur par section, avec lignes ▶ ; liste decoupe pour decoupe.json).
    sections[i]["text"] est mis à jour (1re phrase de Short réécrite, conclusion de vidéo ajoutée) SANS lignes ▶."""
    textes = [s["text"] for s in sections]
    sortie = {"shorts": [], "videos": []}
    if not choix:
        return textes, sortie
    par = {}
    for s in choix["shorts"]:
        par.setdefault(s["i"], {})["S"] = s
    for v in choix["videos"]:
        par.setdefault(v["i"], {})["V"] = v
    ns = nv = 0
    for i in sorted(par):
        sec = sections[i]
        ph = _phrases(sec["text"])
        s, v = par[i].get("S"), par[i].get("V")
        if s and s["debut"]:
            ph[s["de"]][0] = s["debut"]
        avant = {k: [] for k in range(len(ph))}
        apres = {k: [] for k in range(len(ph))}
        if s:
            ns += 1
            avant[s["de"]].append(_ligne(code, "S", ns))
            apres[s["a"]].append(_ligne(code, "Sf", ns))
        K = None
        if v:
            K = LETTRES[nv]
            nv += 1
            # si le Short du même chapitre commence dès la phrase 0 ou 1, ces phrases sont DÉJÀ à lire mot pour mot :
            # le repère 📼 ne couvre que ce qui précède le Short (jamais de repères imbriqués)
            der = s["de"] - 1 if s and s["de"] < 2 else min(1, len(ph) - 1)
            avant[0].insert(0, _ligne(code, "VD", K))
            if der >= 0:
                apres[der].append(_ligne(code, "VDf"))
            # (27/12/2026) Short dès la 1re phrase : le repère 📼 DÉBUT est quand même posé (juste avant le 🎬) — sans lui,
            # l'écran du live revenait après le Short et restait incrusté dans toute la vidéo (Première).
        lu, prompteur = [], []
        for k, (p, sep) in enumerate(ph):
            lu.append(p + sep)
            for m in avant[k]:
                prompteur.append(f"\n{m}\n")
            prompteur.append(p)
            for m in apres[k]:
                prompteur.append(f"\n{m}\n")
            prompteur.append(sep if not apres[k] else ("\n" if "\n\n" in sep else ""))
        base = "".join(lu).rstrip()
        txt = "".join(prompteur).rstrip()
        if v and v["fin"]:
            base += "\n\n" + v["fin"]
            txt += f"\n\n{_ligne(code, 'VF', K)}\n{v['fin']}\n{_ligne(code, 'VFf', K)}"
        sec["text"] = base
        textes[i] = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]*\n[ \t]*", "\n", txt)).strip()
        if s:
            sortie["shorts"].append({"id": f"S{ns}", "section": i + 1, "titre_section": sec.get("titre", ""),
                                     "texte": _plat(" ".join(p for p, _ in ph[s["de"]:s["a"] + 1])), **s["meta"]})
        if v:
            sortie["videos"].append({"id": f"V{K}", "section": i + 1, "titre_section": sec.get("titre", ""),
                                     "debut": _plat(" ".join(p for p, _ in ph[:2])), "fin": _plat(v["fin"] or ph[-1][0]),
                                     "texte": _plat(base), **v["meta"]})
    return textes, sortie


def ecrire(d, sortie, code, chaine, titre):
    """decoupe.json (toujours) + decoupe.md (si quelque chose est marqué)."""
    from datetime import datetime, timezone
    json.dump({"version": 1, "source": "osint", "lang": code, "titre": titre, "chaine": chaine,
               "run": {"depot": os.getenv("GITHUB_REPOSITORY", ""), "id": os.getenv("GITHUB_RUN_ID", "")},
               "date": datetime.now(timezone.utc).isoformat(), **sortie},
              open(os.path.join(d, "decoupe.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if sortie["shorts"] or sortie["videos"]:
        L = ["# Ce qui sera découpé dans l'enregistrement du live", "",
             "Les passages ci-dessous sont marqués 🎬 / 📼 au prompteur : les lire MOT POUR MOT pour que le découpage automatique les retrouve.", ""]
        for x in sortie["shorts"]:
            L += [f"## 🎬 {x['id']} — {x['titre']}", x["description"], " ".join(x["hashtags"]), "", f"> {x['texte']}", ""]
        for x in sortie["videos"]:
            L += [f"## 📼 {x['id']} — {x['titre']}", x["description"], " ".join(x["hashtags"]), "", f"Début : {x['debut']}", "", f"Fin : {x['fin']}", ""]
        open(os.path.join(d, "decoupe.md"), "w", encoding="utf-8").write("\n".join(L))
