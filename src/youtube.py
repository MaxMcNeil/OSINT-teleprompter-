"""description.txt : titres provocateurs + description YouTube optimisée, tags ET hashtags inclus dans la description.
Une seule requête IA ; en cas d'échec, une version sans IA est écrite quand même (jamais de run cassé)."""
from __future__ import annotations

import os
import re
from collections import Counter

from . import langue, llm, script, structure

MENTION = {
    "fr": ("Les accusations évoquées sont rapportées par la presse et n'ont pas valeur de condamnation. Toute personne citée "
           "bénéficie de la présomption d'innocence et d'un droit de réponse."),
    "en": ("Allegations mentioned are reported by the press and are not proven. Everyone named is presumed innocent "
           "and has a right of reply."),
    "it": ("Le accuse citate sono riportate dalla stampa e non costituiscono condanna. Ogni persona citata gode della "
           "presunzione di innocenza e del diritto di replica."),
    "ar": "الاتهامات المذكورة نقلتها وسائل الإعلام ولا تُعدّ إدانة. كل شخص مذكور يتمتع بقرينة البراءة وبحق الرد.",
}
LIB = {
    "fr": {"sources": "Sources", "decouvrir": "Dans ce live :", "abonne": "Abonnez-vous pour ne rater aucune analyse.",
           "titres": "TITRES (au choix)", "desc": "DESCRIPTION (tags et hashtags inclus, à coller telle quelle)"},
    "en": {"sources": "Sources", "decouvrir": "In this live:", "abonne": "Subscribe so you never miss an analysis.",
           "titres": "TITLES (pick one)", "desc": "DESCRIPTION (tags and hashtags included, paste as is)"},
    "it": {"sources": "Fonti", "decouvrir": "In questa live:", "abonne": "Iscriviti per non perdere nessuna analisi.",
           "titres": "TITOLI (a scelta)", "desc": "DESCRIZIONE (tag e hashtag inclusi, da incollare così)"},
    "ar": {"sources": "المصادر", "decouvrir": "في هذا البث:", "abonne": "اشترك حتى لا يفوتك أي تحليل.",
           "titres": "العناوين (اختر واحداً)", "desc": "الوصف (الوسوم والهاشتاغات مدرجة، انسخه كما هو)"},
}


POST: dict = {}     # rempli par build() : post Communauté
POUCE = re.compile(r"\b(likez|liker|partagez|abonnez|like|share|subscribe|metti like|condividi|écrivez\s+\S+\s+si)\b", re.I)
AVANT = {
    "fr": ("🔴 EN DIRECT DANS 1 HEURE", "Ce que personne ne vous dit : ", "Ce soir :", "Activez la cloche 🔔 pour être prévenu dès le lancement."),
    "en": ("🔴 LIVE IN 1 HOUR", "What nobody tells you: ", "Tonight:", "Turn on the bell 🔔 to be notified when we go live."),
    "it": ("🔴 IN DIRETTA TRA 1 ORA", "Quello che nessuno vi dice: ", "Stasera:", "Attivate la campanella 🔔 per essere avvisati all'inizio."),
    "ar": ("🔴 بث مباشر بعد ساعة", "ما لا يقوله لكم أحد: ", "الليلة:", "فعّلوا الجرس 🔔 حتى لا يفوتكم البث."),
}


POST_PODCAST = [False]
AVANT_PODCAST = {"fr": "🎙️ NOUVEL ÉPISODE DANS 1 HEURE", "en": "🎙️ NEW EPISODE IN 1 HOUR", "it": "🎙️ NUOVO EPISODIO TRA 1 ORA",
                 "ar": "🎙️ حلقة جديدة بعد ساعة"}


def post_avant():
    """post-communaute.txt : à publier ~1 h avant le live (l'API YouTube ne permet pas de publier un post Communauté)."""
    if not POST:
        return ""
    h, fait, soir, cloche = AVANT.get(POST["code"], AVANT["en"])
    if POST_PODCAST[0]:
        h = AVANT_PODCAST.get(POST["code"], AVANT_PODCAST["en"])
        soir = {"fr": "Au programme :", "en": "In this episode:", "it": "In questo episodio:", "ar": "في هذه الحلقة:"}.get(POST["code"], "In this episode:")
        cloche = {"fr": "Activez la cloche 🔔 pour être prévenu à la sortie.", "en": "Turn on the bell 🔔 to be notified when it drops.",
                  "it": "Attivate la campanella 🔔 per essere avvisati all'uscita.", "ar": "فعّلوا الجرس 🔔 ليصلكم إشعار عند النشر."}.get(POST["code"], cloche)
    out = [h, "", POST.get("choc") or POST.get("titre", ""), ""]
    if POST.get("accroche") and POST.get("accroche") != POST.get("titre"):
        out += [POST["accroche"], ""]
    if POST.get("teaser"):
        out += [fait + POST["teaser"], ""]
    if POST.get("decouvrir"):
        out += [soir] + [f"▶ {x}" for x in POST["decouvrir"]] + [""]
    out += [cloche]
    return "\n".join(out) + "\n"


def _publishers(secs, facts, sources, n=7):
    """Médias réellement cités dans le script, du plus cité au moins cité."""
    fb = {f["id"]: f for f in facts}
    sb = {s.id: s for s in sources}
    c = Counter()
    for sec in secs:
        for i in re.findall(r"\[(F\d+)\]", sec.get("text") or ""):
            s = sb.get(fb.get(i, {}).get("source_id"))
            pub = (s.publisher or "").strip() if s else ""
            # jamais Wikipédia (aussi « ويكيبيديا / ويكيميديا ») ni ta matière NotebookLM comme « source » publique
            if pub and len(pub) < 60 and not re.search(r"google|wiki|wikimedia|ويكي|notebooklm|ta matière", pub, re.I) \
                    and not (s and (s.meta or {}).get("notebooklm")):
                c[pub] += 1
    return [p for p, _ in c.most_common(n)]


def _hashtag(t):
    t = re.sub(r"[^\w]", "", "".join(w[:1].upper() + w[1:] for w in str(t).split()))
    return "#" + t if 2 <= len(t) <= 40 else ""


def _sans_ia(ctx, titre, pubs):
    mots = [x["intitule"] for x in ctx.get("points") or []]
    tags = list(dict.fromkeys([ctx.get("court") or ""] + [w for w in re.findall(r"\b[A-ZÉ][\w\-]{2,}\b", " ".join(mots + [titre]))]))
    return {"titres": [titre], "accroche": titre, "decouvrir": mots[:6], "tags": [t for t in tags if t][:25],
            "hashtags": [_hashtag(t) for t in tags[:12] if _hashtag(t)]}


def build(ctx, titre, secs, facts, sources):
    code = ctx["lang"]["code"]
    lib = LIB.get(code, LIB["en"])
    ch = structure.chaine(code)
    pubs = _publishers(secs, facts, sources)
    debut = script.clean("\n\n".join(s["text"] for s in secs[:3]))[:1500]
    pts = "\n".join(f"- {x['intitule']}" for x in ctx.get("points") or [])
    p = ("FORMAT : PODCAST « grand dossier » (épisode long publié en Première). N'écris JAMAIS « live », « direct » ni « en ce moment » : "
         "c'est un épisode. Le titre promet une révélation ou une enquête.\n" if ctx.get("podcast") else "") + f"""Tu es expert YouTube (CTR, SEO, rétention). Live : « {titre} ». Langue : {ctx['lang']['nom']} (TOUT en {ctx['lang']['nom']}).
Chaîne : {ch.get('nom') or '(sans nom)'}.
POINTS DU LIVE :
{pts or '- ' + ctx['sujet'][:300]}
DÉBUT DU SCRIPT :
{debut}

Produis en JSON :
- "titres" : 4 titres YouTube PROVOCATEURS et ORIGINAUX, courts (45 à 70 caractères), qui donnent envie de cliquer sans mentir :
  images fortes, mots qui frappent, tension. Toute accusation non prouvée est posée en QUESTION (« ? ») ou attribuée, jamais affirmée.
  Pas de MAJUSCULES intégrales, pas d'emoji, pas de « CHOC » ni « INCROYABLE ». Jamais « nous / notre / nos / on » (le public, c'est
  « vous », le pays, c'est « la France ») ; jamais un titre tiède ou neutre (« vers la fin de… ? », « fabrique-t-on… ? ») : un fait
  ou un nom qui frappe, puis la tension.
- "accroche" : 2 à 3 phrases (les lignes visibles avant « Plus ») qui reprennent le hook du live, avec le même feu et le fait le plus dur
  d'abord ; jamais « selon plusieurs observateurs », jamais d'exposé équilibré ; les accusations restent attribuées à leur source.
- "decouvrir" : 4 à 6 lignes courtes « ce que vous allez découvrir » (une par affaire / révélation).
- "tags" : 25 à 35 tags de recherche (noms propres, affaires, thèmes, requêtes que les gens tapent CETTE SEMAINE sur ces sujets), sans « # ».
- "hashtags" : 10 à 15 hashtags tendance et précis (avec « # », sans espace), du plus spécifique au plus large.
- "choc" : pour le POST COMMUNAUTÉ publié 1 h avant le live, UNE question choc qui dérange (8 à 16 mots), tirée du live ;
  jamais « écrivez X si… », jamais « likez / partagez » ; toute accusation non prouvée reste une question.
- "teaser" : UN fait marquant et peu connu tiré du DÉBUT DU SCRIPT (1 phrase, 25 mots max, avec un chiffre ou une date s'il y en a un) :
  la valeur ajoutée qui donne envie de venir ; seulement ce que dit le script.
Format : {{"titres": [str], "accroche": str, "decouvrir": [str], "tags": [str], "hashtags": [str], "choc": str, "teaser": str}}"""
    j = None
    try:
        j = llm.ask_json(p, temperature=0.8)
    except Exception as e:
        print(f"   ! description par IA indisponible ({str(e)[:80]}) : version simple")
    base = _sans_ia(ctx, titre, pubs)
    if isinstance(j, dict):
        for k in base:
            v = j.get(k)
            if k == "accroche" and isinstance(v, str) and v.strip():
                base[k] = " ".join(v.split())
            elif k != "accroche" and isinstance(v, list):
                vals = [" ".join(x.split()) for x in v if isinstance(x, str) and x.strip()]
                if vals:
                    base[k] = vals
    if not langue.paragraphe_ok(base["accroche"], code):       # accroche dans une autre langue : on la traduit
        try:
            t = llm.text(llm.ask(f"Traduis en {ctx['lang']['nom']}, rien d'autre :\n{base['accroche']}", temperature=0.2, fatal=False))
            if t and langue.paragraphe_ok(t, code):
                base["accroche"] = " ".join(t.split())
        except Exception:
            pass
    titres = list(dict.fromkeys(t.strip() for t in base["titres"] if 10 <= len(t.strip()) <= 100))[:4] or [titre]
    tags = list(dict.fromkeys(t.strip(" #,") for t in base["tags"] if t.strip(" #,")))
    if ch.get("nom") and ch["nom"] not in tags:
        tags.append(ch["nom"])
    # le champ « tags » de YouTube Studio est limité à 500 caractères : on garde ce qui tient
    tags_ok, n = [], 0
    for t in tags:
        if n + len(t) + 2 > 490:
            break
        tags_ok.append(t)
        n += len(t) + 2
    hashtags = list(dict.fromkeys(h if h.startswith("#") else _hashtag(h) for h in base["hashtags"]))
    hashtags = [h for h in hashtags if re.fullmatch(r"#[\w]{2,40}", h)][:15]
    if ch.get("nom") and _hashtag(ch["nom"]) and _hashtag(ch["nom"]) not in hashtags:
        hashtags.append(_hashtag(ch["nom"]))

    # post Communauté (1 h avant le live) : matière gardée pour post_avant(), contrôlée dans la langue du live
    def _ok(x):
        x = " ".join(str(x or "").split())
        return x if x and len(x) <= 220 and langue.paragraphe_ok(x, code) and not POUCE.search(x) else ""
    POST.clear()
    POST_PODCAST[0] = bool(ctx.get("podcast"))
    POST.update({"code": code, "titre": titres[0], "accroche": base["accroche"], "decouvrir": base["decouvrir"][:5],
                 "choc": _ok(j.get("choc")) if isinstance(j, dict) else "", "teaser": _ok(j.get("teaser")) if isinstance(j, dict) else ""})
    desc = [base["accroche"]]
    # (27/12/2026, standard des paquets écrits en chat) : la question ouverte du live juste sous l'accroche, puis les chapitres ;
    # la liste « Dans ce live : ▸ … » ne sert plus que s'il n'y a pas assez de chapitres
    q_ = POST.get("choc") or ""
    if q_ and not ctx.get("podcast") and code == "fr":
        desc += [q_ + " Dites-le dans le chat."]
    desc += [""]
    if base["decouvrir"] and len([x for x in secs if x.get("titre")]) < 5:
        epi = {"fr": "Dans cet épisode :", "en": "In this episode:", "it": "In questo episodio:", "ar": "في هذه الحلقة:"}
        lab = epi.get(code, lib["decouvrir"]) if ctx.get("podcast") else lib["decouvrir"]   # 🎙️ podcast : jamais « Dans ce live »
        desc += [lab] + [f"▸ {x}" for x in base["decouvrir"][:6]] + [""]
    # 📑 chapitres horodatés (règle du 23/12/2026, live ET podcast) : estimés d'après la longueur lue ; le replay les recale
    #    ensuite sur ta vraie voix. Hook, citation et accueil fondus dans le 1er chapitre (00:00).
    wpm = float(os.getenv("WPM_PODCAST") or 145) if ctx.get("podcast") else float(ctx.get("wpm") or os.getenv("WPM") or 150)
    t, ch_ = 0.0, []
    for s_ in secs:
        tit = re.sub(r"^(chapitre|chapter|الفصل)\s*\d+\s*[:.\-–—]\s*", "", str(s_.get("titre") or ""), flags=re.I).strip()[:80]
        if tit and not (ch_ and re.match(r"^(hook|citation|accueil|intro)", tit, re.I)):
            if not ch_ and re.match(r"^(hook|citation|accueil|intro)", tit, re.I):
                tit = titres[0] if titres else tit
            ch_.append((f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}" if t >= 3600 else f"{int(t // 60):02d}:{int(t % 60):02d}") + f" {tit}")
        t += len(script.clean(s_.get("text") or "").split()) / wpm * 60
    if len(ch_) >= 3:
        desc += ch_ + [""]
    if pubs:
        desc += [f"{lib['sources']} : " + ", ".join(pubs) + "."]
    # (24/12/2026) plus de « Abonnez-vous… / اشترك… » : règle de la chaîne, jamais d'invites de ce genre
    desc += [MENTION.get(code, MENTION["en"]), "", ", ".join(tags_ok), "", " ".join(hashtags)]
    texte = "\n".join(desc).strip()
    try:      # référencement commun (seo.py, règle du 23/12/2026) : mots internes retirés, 3 villes du pays, chapitres valides
        from . import seo
        texte, _, notes = seo.optimiser(titres[0] if titres else "", texte, tags_ok, code)
        if notes:
            print("   référencement : " + " · ".join(notes))
    except Exception as e:  # noqa: BLE001
        print(f"   ! référencement ignoré ({str(e)[:60]})")
    # 📋 UN SEUL BLOC à copier (règle du 09/12/2026) : le meilleur titre, puis la description (tags et hashtags inclus),
    #    sans étiquette ni liste de titres au choix
    return "\n".join([titres[0] if titres else titre, "", texte, ""])
