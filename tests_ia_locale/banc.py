"""Banc d'essai IA LOCALE (Ollama, CPU du runner GitHub, sans quota) sur les 6 petites tâches des workflows.
Sortie : resultats/<modele>.json (réponses brutes, temps, vitesse) + scores calculés là où la bonne réponse est connue."""
import json, os, re, sys, time, urllib.request
M = sys.argv[1]
E = json.load(open("tests_ia_locale/entrees.json"))
os.makedirs("resultats", exist_ok=True)


def ask(prompt, fmt_json=False, n=1200):
    body = {"model": M, "prompt": prompt, "stream": False, "options": {"temperature": 0.3, "num_ctx": 8192, "num_predict": n}}
    if fmt_json:
        body["format"] = "json"
    t = time.time()
    r = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/generate",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=1800).read())
    txt = re.sub(r"<think>.*?</think>", "", r.get("response", ""), flags=re.S).strip()   # R1 : réflexion coupée
    return txt, round(time.time() - t, 1), round(r.get("eval_count", 0) / max(1e-9, r.get("eval_duration", 1) / 1e9), 1)


def js(t):
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}|\[.*\]", t, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except Exception:
            return None


R = {"modele": M, "taches": {}}
# 1. tri des faits
p = ("Tu es analyste pour une chaîne YouTube d'information indignée (thèse : « L'euro numérique est un outil de contrôle avant "
     "d'être une innovation de paiement »). Pour CHAQUE fait, donne importance (1-5), choc (0-5) et pertinence_these "
     "(pour / contre / neutre). Réponds en JSON : {\"faits\": [{\"id\": \"F1\", \"importance\": 4, \"choc\": 2, \"pertinence_these\": \"pour\"}]}\n\n"
     + "\n".join(f"{f['id']} : {f['fact']}" for f in E["t1"]))
t, s, v = ask(p, True, 1500); j = js(t) or {}
L = {x.get("id"): x for x in (j.get("faits") or []) if isinstance(x, dict)}
ref = E["ref1"]; ok_imp = sum(1 for k, x in ref.items() if k in L and abs(int(L[k].get("importance", 0) or 0) - x["importance"]) <= 1)
ok_pt = sum(1 for k, x in ref.items() if k in L and str(L[k].get("pertinence_these", "")).lower() == x["pertinence_these"])
R["taches"]["1_tri_faits"] = {"temps_s": s, "tok_s": v, "json_ok": bool(L), "couverts": len(L), "importance_a_1_pres_vs_gemini": f"{ok_imp}/20",
                              "pertinence_identique_gemini": f"{ok_pt}/20", "reponse": t[:3000]}
# 2. langue / brouillon
p = ("Voici des paragraphes destinés à être LUS À VOIX HAUTE dans une vidéo en français. Pour chacun, dis s'il est utilisable "
     "tel quel : ok = true seulement s'il est entièrement en français ET que c'est du texte à dire au public (pas un raisonnement "
     "d'IA, pas une consigne, pas de passage en anglais). Réponds en JSON : {\"verdicts\": [{\"id\": \"A\", \"ok\": true, \"raison\": \"...\"}]}\n\n"
     + "\n\n".join(f"[{x['id']}] {x['texte']}" for x in E["t2"]))
t, s, v = ask(p, True, 900); j = js(t) or {}
V = {x.get("id"): x.get("ok") for x in (j.get("verdicts") or []) if isinstance(x, dict)}
bons = sum(1 for x in E["t2"] if V.get(x["id"]) is x["ok"])
R["taches"]["2_langue_brouillon"] = {"temps_s": s, "tok_s": v, "json_ok": bool(V), "justes": f"{bons}/8", "reponse": t[:2000]}
# 3. mots-clés / hashtags
p = ("Pour cette vidéo YouTube (chaîne française d'information, ton indigné), donne 15 mots-clés de recherche YouTube (français, "
     "2 à 4 mots chacun, ce que les gens tapent vraiment) et 5 hashtags. JSON : {\"tags\": [...], \"hashtags\": [\"#...\"]}\n\n" + E["t3"])
t, s, v = ask(p, True, 600); j = js(t) or {}
R["taches"]["3_mots_cles"] = {"temps_s": s, "tok_s": v, "json_ok": bool(j.get("tags")), "nb_tags": len(j.get("tags") or []),
                              "nb_hashtags": len(j.get("hashtags") or []), "reponse": t[:1500]}
# 4. choix des passages Shorts
p = ("Tu es monteur YouTube. Dans ces sections d'un podcast, choisis les 2 passages les plus CHOC pour en faire des Shorts de "
     "30 à 50 secondes (≈ 80 à 130 mots), qui se comprennent SEULS. Donne pour chacun la section, la PREMIÈRE et la DERNIÈRE phrase "
     "EXACTES (copiées mot pour mot du texte) et un titre de Short. JSON : {\"shorts\": [{\"section\": 1, \"debut\": \"...\", \"fin\": \"...\", \"titre\": \"...\"}]}\n\n"
     + "\n\n".join(f"SECTION {x['section']} — {x['titre']}\n{x['texte']}" for x in E["t4"]))
t, s, v = ask(p, True, 800); j = js(t) or {}
sh = [x for x in (j.get("shorts") or []) if isinstance(x, dict)]
txt_all = " ".join(x["texte"] for x in E["t4"])
exact = sum(1 for x in sh if x.get("debut") and x["debut"][:40] in txt_all and x.get("fin") and x["fin"][:40] in txt_all)
R["taches"]["4_choix_shorts"] = {"temps_s": s, "tok_s": v, "json_ok": bool(sh), "nb": len(sh), "phrases_exactes": f"{exact}/{len(sh)}", "reponse": t[:2000]}
# 5. cohérence avec les faits
p = ("Compare le TEXTE aux FAITS vérifiés. Liste chaque affirmation du texte qui CONTREDIT les faits ou qui n'y figure pas "
     "(chiffre, date, montant). JSON : {\"erreurs\": [{\"phrase\": \"...\", \"probleme\": \"...\"}]}\n\nFAITS :\n"
     + "\n".join(f"{f['id']} : {f['fact']}" for f in E["t5"]["faits"]) + "\n\nTEXTE :\n" + E["t5"]["texte"])
t, s, v = ask(p, True, 700); j = js(t) or {}
er = " ".join(json.dumps(x, ensure_ascii=False) for x in (j.get("erreurs") or []))
trouve = int("2031" in er) + int("3 000" in er or "3000" in er)
fausses = sum(1 for x in (j.get("erreurs") or []) if isinstance(x, dict) and not re.search(r"2031|3 ?000", json.dumps(x, ensure_ascii=False)))
R["taches"]["5_coherence"] = {"temps_s": s, "tok_s": v, "json_ok": "erreurs" in j, "erreurs_trouvees": f"{trouve}/2",
                              "fausses_alertes": fausses, "reponse": t[:1500]}
# 6. traduction ar / en
out6 = {}
for lg, nom, regle in [("ar", "arabe", "Écris les noms propres et sigles en lettres arabes, jamais en lettres latines (ex. BCE → البنك المركزي الأوروبي)."),
                       ("en", "anglais", "")]:
    p = f"Traduis en {nom} naturel, ton journalistique indigné, sans rien ajouter ni commenter. {regle}\n\n" + "\n\n".join(E["t6"])
    t, s, v = ask(p, False, 1200)
    lat = len(re.findall(r"[A-Za-z]{2,}", t)) if lg == "ar" else None
    out6[lg] = {"temps_s": s, "tok_s": v, "mots_latins_dans_l_arabe": lat, "reponse": t[:2500]}
R["taches"]["6_traduction"] = out6
json.dump(R, open(f"resultats/{M.replace(':', '_').replace('/', '_')}.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: {kk: vv for kk, vv in x.items() if kk != "reponse"} if "reponse" in x else x for k, x in R["taches"].items()}, ensure_ascii=False, indent=1)[:3000])
