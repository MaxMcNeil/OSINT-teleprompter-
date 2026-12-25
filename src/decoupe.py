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
           """2) VIDÉOS : AU MOINS UNE (règle 25/12/2026 : chaque live donne au moins un reportage 📼 publié en Première), plus si le
   CONTENU le mérite (jamais un nombre fixe, 3 au plus) — les sections de type chapter qui font le meilleur reportage autonome
   de plusieurs minutes (le sujet le plus fort, avec un vrai fil).
   "fin" : 1 ou 2 phrases LANGUE qui referment le sujet comme une fin de reportage (bilan + question ouverte au public), SANS fait
   nouveau, sans « likez / abonnez-vous », sans « ce live », sans « nous ».""")
    VID = VID.replace("LANGUE", langue)
    p = f"""Tu es le monteur d'une chaîne YouTube d'actualité (« {chaine} ») : tu prépares les SHORTS et les REPORTAGES qui seront
découpés dans l'enregistrement de ce {"podcast" if podcast else "live"}. Voici le script, section par section, phrase par phrase (numéros entre crochets).
{liste}

1) SHORTS : autant que le CONTENU le mérite, jamais un nombre fixe (24/12/2026) — seulement les passages VRAIMENT choc (au plus un par section) ;
   jamais un passage moyen pour faire du nombre, 0 si rien n'est assez fort ; chacun = phrases CONSÉCUTIVES d'une même section, 70 à 140 mots au
   total (30 à 55 s). Le passage doit se comprendre SEUL (sans le reste {"de l'épisode" if podcast else "du live"}), ouvrir sur le fait le plus choc et finir sur une
   chute forte (chiffre, question, accusation attribuée). Si sa 1re phrase dépend du contexte (« il », « ce pays », « cette
   affaire »), donne "debut_autonome" : la même phrase réécrite pour être comprise seule, SANS AUCUN fait nouveau.
{VID}
3) Pour chaque Short et chaque vidéo : "titre" (provocateur et original, 70 caractères max, {langue}), "description" (2 phrases,
   {langue}), "hashtags" (3 à 6 : pays et sujet RÉELS DU PASSAGE seulement, jamais de tendance hors sujet{" ; un pays du Golfe UNIQUEMENT s'il est concerné par ce passage, et alors dans l'ordre Arabie saoudite, Oman, Koweït, Émirats" if golfe else ""}),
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
        print(f"   ! découpage Shorts/vidéos : IA indisponible ({str(e)[:80]}) → au moins un reportage 📼 choisi sans IA")
        return None if podcast else valider({}, sections, garantir=True)
    if podcast and isinstance(j, dict):
        j["videos"] = []                    # l'épisode EST la vidéo longue : jamais de 📼 reportage à recouper
    return valider(j, sections, garantir=not podcast)


def valider(j, sections, garantir=False):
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
        n = _mots(" ".join(p for p, _ in ph[de:a + 1]))
        if n < 45 or n > 190:
            print(f"   découpe : short écarté (section {i + 1}) : {n} mots")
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
        fin = str(v.get("fin") or "").strip()
        if fin and bool(ARABE.search(fin)) != bool(ARABE.search(sections[i]["text"])):
            fin = ""
        videos.append({"i": i, "fin": fin, "meta": _meta(v, sections[i].get("titre", "") + " " + sections[i]["text"])})
    if garantir and not videos:
        # RÈGLE (25/12/2026) : jamais un live sans reportage 📼 (Première). L'IA n'en a proposé aucun de valable → le chapitre
        # le plus long (de préférence sans Short) est marqué ; sa dernière phrase sert de fin de vidéo (rien n'est ajouté).
        cands = [i for i, sec in enumerate(sections) if sec.get("kind") == "chapter" and len(_phrases(sec["text"])) >= 6]
        if cands:
            i = max(cands, key=lambda k: (k not in pris, _mots(sections[k]["text"])))
            ph = _phrases(sections[i]["text"])
            titre = str(sections[i].get("titre") or "").strip() or ph[0][0][:90]
            videos.append({"i": i, "fin": "", "meta": _meta({"titre": titre, "description": " ".join(p for p, _ in ph[:2])[:300]},
                                                              sections[i].get("titre", "") + " " + sections[i]["text"])})
            print(f"   découpe : reportage 📼 garanti → section {i + 1} « {titre[:60]} »")
    return {"shorts": shorts, "videos": videos} if shorts or videos else None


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
            if der >= 0:
                avant[0].insert(0, _ligne(code, "VD", K))
                apres[der].append(_ligne(code, "VDf"))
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
