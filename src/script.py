"""Planification, écriture par chapitres et calage exact sur la durée du live."""
from __future__ import annotations

import os
import re

from . import config, histoire, langue, llm, oral, ouverture, structure

MARK = re.compile(r"\[F\d+\]")

DEVICES = [
    "accumulation de chiffres qui cognent, phrases de plus en plus courtes, puis une chute absurde",
    "promesse officielle contre réalité, en miroir, avec un sarcasme glacial entre les deux",
    "compte à rebours date après date, raconté comme la chronique d'un naufrage annoncé",
    "une seule affaire disséquée en gros plan, ton de polar noir, humour de croque-mort",
    "fausse publicité / faux communiqué officiel parodique, puis le fait brut qui le démolit",
    "question au chat, réponse cinglante, puis une analogie absurde qui fait rire jaune",
    "l'addition posée sur la table, façon ticket de caisse de l'apocalypse",
]

STYLE = """STYLE — tu n'es PAS journaliste, tu es un chroniqueur satirique au vitriol (humour noir, choc, mauvaise foi assumée sur le TON, jamais sur les faits) :
- AGRESSIF ET NOIR D'ABORD. Chaque paragraphe frappe : un fait dur, puis une punchline cynique, une ironie glaciale ou une image absurde qui fait rire jaune. Une vanne ou une pique au moins toutes les 2-3 phrases. Zéro paragraphe neutre.
- Outils : sarcasme, antiphrase (« Bravo. Vraiment, chapeau. »), fausse admiration, analogies grotesques, exagération comique manifeste, faux communiqué officiel parodié, humour de croque-mort, chute qui claque. Vocabulaire cru autorisé quand il sert le propos.
- Tu parles AU spectateur (« toi », « vous »), tu le prends à témoin, tu t'indignes, tu te moques des responsables. Voix incarnée, opinion tranchée, jamais le ton d'une dépêche AFP.
- HORS DU CONTEXTE : le présentateur ne s'inclut JAMAIS dans un pays, un peuple ou un camp. Interdit : « nous », « notre », « nos », et « on » au sens de « nous les Français » (idem dans la langue du live : « we/our », « noi/nostro », « نحن/بلادنا »…). Écris « la France », « les Français », « le gouvernement français », « l'Europe », « les Saoudiens »… ; le public, c'est « vous » ; toi-même, « je ». Exemple refusé : « notre dette nous étrangle ». Exemple attendu : « la dette de la France étrangle les Français ». Les citations exactes d'autres personnes, entre guillemets, restent telles quelles.
- LANGAGE COURANT (règle de la chaîne, toutes langues) : tu parles comme quelqu'un qui raconte l'affaire, en colère, à des gens chez lui — les mots de tous les jours, PAS le phrasé d'un présentateur de JT, d'un éditorialiste ni d'un livre. Interdit : « il convient de », « en effet », « par ailleurs », « d'autre part », « de plus », « en outre », « appréhender », « disséquer », « force est de constater », les tournures administratives. En arabe : ARABE PARLÉ TRÈS SIMPLE (عربية محكية بسيطة), comme dans un podcast ou un talk-show, compris dans tout le monde arabe — ni arabe littéraire, ni dialecte régional marqué ; mots de tous les jours, phrases courtes, tournures parlées (« يعني », « شوفوا », « تخيّلوا », « خلّيني أقول لكم », « الحقيقة ») ; INTERDIT : « إنّ » en tête de phrase, « لقد », « قد » + passé, « حيث إنّ », « إذ », « ثمّة », « بيد أنّ », « وعليه », « وفي سياق متصل », « تجدر الإشارة إلى », « من جهة أخرى », la langue d'un bulletin d'informations ; en italien / anglais / autres : la langue parlée de tous les jours, jamais celle d'un journal télévisé.
- Rythme oral : phrases courtes, ruptures, silences (« ... »), relances. Jamais de pavé monotone ni d'énumération de chiffres sans réaction.
- SUICIDE : un suicide VRAI et présent dans les faits fournis est dit, sobrement, comme un fait grave (« s'est donné la mort »), la colère visant le système qui a laissé faire ; JAMAIS le moyen, le lieu précis ni le détail de l'acte, JAMAIS d'humour, d'ironie ou de punchline dessus, JAMAIS présenté comme une issue ou un geste héroïque.
- LE CHOC D'ABORD (règle mesurée sur les vrais lives) : chaque nouveau sujet s'ouvre par LE fait choc en UNE phrase (qui, quoi, combien), jamais par une définition. ENSUITE la valeur ajoutée (bloc VALEUR AJOUTÉE) : historique, corrélations et mécanisme racontés comme une enquête où chaque phrase révèle un fait (date, montant, nom) — 4 à 8 phrases d'affilée sont permises si chacune apprend quelque chose ; interdits : la définition sèche, le rappel que tout le monde connaît, le ton de cours. Une vanne, une question ou une relance toutes les 4 à 5 phrases.
- JAMAIS DE RAPPEL « POUR CEUX QUI ARRIVENT » (« Vous arrivez ? »…) : le bandeau à l'écran dit déjà le sujet. À la place, la valeur ajoutée : PARALLÈLE HISTORIQUE (c'est la signature de la chaîne) : au moins UN précédent, récent ou ancien, que tu connais avec CERTITUDE (date, lieu, acteurs, issue vérifiables ; jamais inventé ni approximatif ; si tu as un doute, n'en mets pas), relié au dossier en une phrase qui dit ce que le précédent APPREND sur la suite. Puis le mécanisme et la projection.
- TICS INTERDITS : « selon X », « d'après X », « affirme X », « la même source » à chaque phrase ; « ALERTE. » / « Retenez ce chiffre. » / « Relisez cette date. » plus d'une fois par chapitre ; résumés plats ; « il est important de noter » ; ton professoral.
- LANGUE : tout le texte est écrit DIRECTEMENT dans la langue du live (français, arabe, italien, anglais…), avec l'humour noir, les expressions, le rythme et les références propres à cette langue — jamais une traduction plate du français. Les exemples ci-dessous montrent le REGISTRE, pas la langue.
- SANS TABOU : aucun sujet, aucun pays, aucun dirigeant, aucun parti, aucune institution (religieuse, militaire, internationale, financière), aucune célébrité ni entreprise n'est épargné ou ménagé. Même férocité quel que soit le camp, le pays ou le bord politique visé : pas de double standard, pas de traitement de faveur.
- Exemple de registre ATTENDU : « Trente pour cent des engrais du monde coincés dans un détroit. Trente. Mais rassure-toi : à Bruxelles, on a créé un groupe de travail. La famine, elle, n'a pas besoin de groupe de travail. Elle est très autonome. »
- Exemple de registre REFUSÉ : « Selon Rabobank, le blocage paralyse 25 à 30 % des exportations d'engrais, d'après les données publiées. »
- Cible les actes, décisions, déclarations et responsabilités de personnes publiques et d'organisations. Jamais d'attaque contre un groupe en raison de son origine, sa religion, son orientation, son handicap. Aucun appel à la violence. L'ironie sur le DÉCALAGE entre le parcours public et documenté d'une personnalité (origines comprises, si les faits sont sourcés) et ses positions ou promesses est permise : elle vise la personne publique et ses actes, jamais un groupe.
- FIDÉLITÉ À LA REQUÊTE : le live défend l'angle exact de l'utilisateur (sujet + thèse), dans ses termes les plus directs. INTERDIT : minimiser cet angle, moraliser, ajouter des précautions oratoires, s'excuser, ou faire la leçon au public. Les faits contraires se traitent par la règle 6, jamais en désamorçant l'angle."""

TRUTH = """RÈGLES DE VÉRITÉ (non négociables) :
1. Toute affirmation factuelle (chiffre, date, nom, décision, citation) vient UNIQUEMENT des FAITS fournis et est suivie de son marqueur [F12] (plusieurs : [F12][F14]).
2. Aucun fait, chiffre, date ou nom hors de la liste. Interdit de combler avec ta mémoire. SEULE exception, pour raconter
   « comment on en est arrivé là » : les grands repères historiques NOTOIRES (événement public majeur, loi ou crise connue de
   tous, avec son année) peuvent être rappelés sans marqueur — jamais de chiffre précis, de montant ou de citation de mémoire ;
   au moindre doute, abstiens-toi. C'est aussi là qu'entre le PARALLÈLE HISTORIQUE attendu dans chaque acte : un précédent
   NOTOIRE (date, ce qui s'est passé, comment ça a fini) et ce qu'il APPREND sur la suite — la signature de la chaîne.
   La projection varie de forme d'un acte à l'autre (une échéance, ce que le précédent laisse prévoir, qui va payer) : jamais la
   formule « deux scénarios… le signe à surveiller » à chaque acte ; « à mon sens / je pense » rarement, l'avis se dit franchement.
3. SOURCES À L'ORAL — le moins possible : les sources complètes sont dans le commentaire épinglé, PAS dans la voix.
   - Fait établi (statut fait, confirmé, source fiable) : énonce-le CASH, sans « selon » ni nom de média. Le marqueur [F12] suffit.
   - Allégation, opinion, accusation, fait contredit ou non corroboré : attribue-le UNE fois, brièvement, à sa PREMIÈRE apparition (« d'après Le Monde », « c'est l'ONU qui le dit »). Les reprises suivantes du même fait n'ont pas besoin d'être réattribuées, sauf s'il vise une personne privée.
   - Au maximum UNE attribution orale toutes les 4-5 phrases. Jamais « la même source », jamais deux médias dans la même phrase.
   - Tu peux transformer l'attribution en arme (« même l'ONU, pas vraiment un repaire d'agitateurs, s'en inquiète »).
4. Humour, indignation, transitions, analyse, métaphores : pas de marqueur, et c'est là que tu te lâches — mais aucun chiffre ni fait réel nouveau dedans (l'exagération manifestement comique reste permise).
5. Tu peux relier les faits (comparaison, contradiction, conséquence logique) en marquant chaque fait mobilisé.
6. Faits "contre" la thèse : mentionne-les honnêtement en une ou deux phrases, puis réponds avec les autres faits. C'est ce qui rend le live inattaquable.
7. Présomption d'innocence dans les passages FACTUELS : enquête, perquisition, mise en examen, plainte ou soupçon ne sont PAS une condamnation. Écris « enquête », « soupçonné de », « visé par » et non « coupable » ou « condamné » comme un fait. Une personne réellement CONDAMNÉE est nommée pour ce qu'elle est (violeur, escroc, corrompu…), sans « présumé ». Les images, métaphores et punchlines d'humour noir restent autorisées, même sur la justice, tant qu'elles sont manifestement figurées et jamais présentées comme un fait établi."""


# ------------------------------------------------------------------ utilitaires
def clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", MARK.sub("", text)).replace(" ,", ",").replace(" .", ".").strip()


def wc(text: str) -> int:
    return len(clean(text).split())


def score(f) -> int:
    base = f["importance"] * 2 + f["choc"] + (1 if f["pertinence_these"] == "pour" else 0)
    return base - (3 if f.get("verification") == "non_corrobore" else 0)      # fragile ET non confirmé : on le garde, mais moins en avant


def comprehension(ctx) -> str:
    """Ce que la requête veut VRAIMENT démontrer (thèse implicite + raisonnement), surtout utile pour les requêtes longues."""
    c = ctx.get("comprendre") or {}
    rows = []
    if c.get("demontrer"):
        rows.append(f"CE QUE LE LIVE DOIT DÉMONTRER : {c['demontrer']}")
    if c.get("raisonnement"):
        rows.append("RAISONNEMENT DE LA REQUÊTE (à suivre dans cet ordre) : " + " -> ".join(c["raisonnement"]))
    if c.get("cibles"):
        rows.append("RESPONSABLES / CIBLES visés : " + ", ".join(c["cibles"]))
    return "\n".join(rows)


def points_text(ctx) -> str:
    pts = ctx.get("points") or []
    return "\n".join(f"- {x['id']} : {x['intitule']}" for x in pts)


def facts_text(facts) -> str:
    return "\n".join(
        f"[{f['id']}] ({f['type']}, importance {f['importance']}/5, {f['statut']}, fiabilité {f['fiabilite']}, "
        f"{f['pertinence_these'].upper()}{', point ' + f['point'] if f.get('point') else ''}) {f['fact']}"
        + (f" — affirmé par : {f['attribution']}" if f.get("attribution") else "")
        + {"indisponible": " — ⚠ non vérifié : attribue-le UNE fois, brièvement",
           "non_corrobore": " — ⚠ non corroboré : attribue-le UNE fois, brièvement",
           "contredit": " — ⚠ CONTREDIT par une autre source : présente le fait ET la contradiction",
           "confirme": " — confirmé par une source indépendante"}.get(f.get("verification"), "")
        for f in facts)


def select_facts(facts, words, point_ids=()):
    cap = max(6, int(words / config.WORDS_PER_FACT))
    ranked = sorted(facts, key=score, reverse=True)
    chosen = ranked[:cap]
    ids = {f["id"] for f in chosen}
    # un fait d'importance maximale n'est jamais sacrifié (dans la limite de +20 %)
    extra = [f for f in ranked[cap:] if f["importance"] == 5][: max(1, cap // 5)]
    chosen += extra
    ids |= {f["id"] for f in extra}
    for pid in point_ids:        # chaque point de la requête garde au moins ses 3 meilleurs faits
        mine = [f for f in ranked if f.get("point") == pid]
        for f in mine[:3]:
            if f["id"] not in ids:
                chosen.append(f)
                ids.add(f["id"])
    unused = [f for f in ranked if f["id"] not in ids]
    return chosen, unused


# ------------------------------------------------------------------ plan
REVUE = ("MODE REVUE DE PRESSE : chaque point correspond à un titre d'actualité. Consacre AU MOINS un chapitre (« acte ») à CHAQUE titre, "
         "puis ordonne les actes pour que l'un éclaire le suivant (espionnage -> politique -> argent -> conséquences pour le public…).")
ORDRE = ("ORDRE DE RÉTENTION : le premier acte est le plus explosif ; les actes les plus forts (les plus explosifs ET ceux qui touchent "
         "directement le public du live : son pays, son argent, sa vie) occupent la PREMIÈRE MOITIÉ du live, là où la plateforme pousse le "
         "plus de spectateurs ; jamais deux actes d'explication à la suite. La révélation promise en ouverture arrive à la fin, mais comme "
         "une bombe finale qui s'ouvre sur le choc, jamais comme un nouveau dossier qui démarre par une explication. "
         "Les sujets qui demandent de l'explication (budget, fiscalité, santé, droit, procédure) ne sont JAMAIS le premier acte, sauf "
         "s'ils s'ouvrent sur un fait humain ou chiffré qui choque à lui seul (mesuré sur la chaîne : ils ne gardent que 6 % du public).")


# LIVES LONGS (mesuré le 19/12/2026 : l'audience montait encore à 40 min ; YouTube pousse le live tant qu'il dure)
VAGUES = """DEUX VAGUES (live d'environ une heure) : le chapitre le plus CHOC ouvre le live (les 45 premières minutes portent les deux plus
forts) ; puis une 2e VAGUE : le 3e chapitre le plus choc, une révélation NOUVELLE et non une redite, placé vers les deux tiers du live ;
le DERNIER chapitre est une RÉSERVE : un vrai dossier complet et autonome, que le présentateur ne lira que si l'audience monte encore.
Ajoute au JSON : "vague": index (0 = premier) du chapitre de la 2e vague, "reserve": true si le dernier chapitre est la réserve."""


def plan(ctx, chosen, words):
    expert = ctx.get("style", "expert") != "satirique"
    n_ch = max(1, min(40, round(words / 700)))
    if ctx.get("titres"):
        n_ch = max(n_ch, len(ctx.get("points") or []))
    listing = "\n".join(f"{f['id']} | imp {f['importance']} | choc {f['choc']} | {f['pertinence_these']} | {f['fact'][:180]}"
                        for f in chosen)
    p = f"""Tu es rédacteur en chef d'un live YouTube d'investigation. SUJET : {ctx['sujet']}
THÈSE : {ctx['these'] or '(aucune)'}{structure.regles_public(ctx["lang"]["code"])}
{comprehension(ctx)}
{('POINTS DE LA REQUÊTE : ils DOIVENT TOUS être traités. Chaque point a au moins un chapitre qui lui est consacré (ou une partie clairement identifiable), et le titre_live doit refléter la requête sans l\'édulcorer :' + chr(10) + points_text(ctx)) if ctx.get('points') else ''}
Construis le conducteur : {n_ch} chapitre(s) (davantage si nécessaire pour couvrir tous les points), chacun avec un ANGLE distinct (pas de redite, pas de hors-sujet),
dans un ordre qui SUIT LE RAISONNEMENT de la requête (cause -> mécanisme -> conséquences -> responsables -> chute), en faisant monter la tension.
Chaque angle doit être une idée-force {'d\'analyste (« Pékin n\'a même pas besoin de gagner : il attend que l\'Occident se paralyse »)' if expert else 'satirique (« Bruxelles organise la pénurie avec un tableur »)'}, pas une simple rubrique (pas « Les importations »). Répartis TOUS les faits ci-dessous (chacun dans un seul chapitre),
en regroupant ceux qui se répondent.{chr(10) + REVUE if ctx.get('titres') else ''}{chr(10) + ORDRE if expert else ''}
Réponds en JSON : {{"titre_live": str, "teaser": str, "chapitres": [{{"titre": str, "angle": str, "points": ["P1"], "fact_ids": ["F1","F2"]}}]}}
("teaser" : une phrase qui annonce, sans la dévoiler, la révélation du DERNIER chapitre, pour garder le public jusqu'au bout.){chr(10) + VAGUES if (not ctx.get('podcast') and float(ctx.get('duree') or 0) >= 45 and n_ch >= 5) else ''}

FAITS :
{listing}"""
    try:
        j = llm.ask_json(p, temperature=0.5)
    except RuntimeError as e:
        print(f"   ! plan indisponible ({str(e)[:80]}) : plan par défaut")
        j = None
    j = j if isinstance(j, dict) else {}
    valid = {f["id"] for f in chosen}
    chapters, used = [], set()
    for c in j.get("chapitres") if isinstance(j.get("chapitres"), list) else []:
        if not isinstance(c, dict) or not isinstance(c.get("fact_ids"), list):
            continue
        ids = [i for i in c["fact_ids"] if isinstance(i, str) and i in valid and i not in used]
        used |= set(ids)
        if ids:
            chapters.append({"titre": str(c.get("titre") or "Chapitre"), "angle": str(c.get("angle") or ""), "fact_ids": ids,
                             "points": [x for x in c.get("points", []) if isinstance(x, str)] if isinstance(c.get("points"), list) else []})
    if not chapters:
        chapters = [{"titre": "Le dossier", "angle": "vue d'ensemble", "fact_ids": []}]
    leftovers = [f["id"] for f in chosen if f["id"] not in used]
    for k, i in enumerate(leftovers):
        chapters[k % len(chapters)]["fact_ids"].append(i)
    ctx["teaser"] = " ".join(str(j.get("teaser") or "").split())[:300]
    if not ctx.get("podcast") and float(ctx.get("duree") or 0) >= 45 and len(chapters) >= 5:
        v = j.get("vague")
        if isinstance(v, int) and 1 <= v < len(chapters):
            chapters[v]["marque"] = "▶ 🌊 2e VAGUE : le gros dossier de la 2e partie — monte le ton, c'est là que YouTube amène le plus de monde"
        if j.get("reserve") is True:
            chapters[-1]["marque"] = "▶ 🔋 RÉSERVE : lis ce chapitre SEULEMENT si le nombre de spectateurs monte encore — sinon passe à la conclusion"
    titre = j.get("titre_live")
    return (titre.strip() if isinstance(titre, str) and titre.strip() else ctx["sujet"]), chapters


# ------------------------------------------------------------------ écriture
SAME_SRC = re.compile(r",?\s*(?:(?:selon|d'après|d’après|affirme)\s+la\s+même\s+source(?:\s+non\s+confirmée)?"
                      r"|according\s+to\s+the\s+same\s+source|secondo\s+la\s+stessa\s+fonte"
                      r"|(?:وفقا|وفقاً|حسب|بحسب)\s+(?:لـ\s*)?(?:ال)?(?:نفس\s+المصدر|المصدر\s+نفسه))", re.I)


def _tidy(text, allowed):
    text = re.sub(r"\b(?:Selon|D'après|D’après|According\s+to|Secondo)\s+(?:la|the)\s+(?:même|same|stessa)\s+(?:source|fonte)(?:\s+non\s+confirmée)?\s*,\s*(\w)",
                  lambda m: m.group(1).upper(), text)
    text = SAME_SRC.sub("", text)
    text = re.sub(r"^\s*#+\s.*$", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M).replace("**", "").replace("__", "")
    text = re.sub(r"\[(F\d+)\]", lambda m: m.group(0) if m.group(1) in allowed else "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")


# Fuites de l'IA dans le texte à lire : raisonnement à voix haute (modèles « qui réfléchissent » : comptage de mots,
# « Paragraph 1: », « Let's… »), consignes recopiées, refus, demandes de texte. Constaté le 16/12/2026 : 8 000 mots de
# raisonnement dans une section de 45 mots (puis le calage avait coupé les vrais chapitres à sa place).
META = re.compile(
    r"\b(?:Paragraph|Paragraphe|Sentence|Phrase)\s*\d\s*[:(]|\bLet['’]s\b|\bWe need to\b|\bI need to\b|\bCount\s*:|"
    r"\b\w+\(\d+\)\s+\w+\(\d+\)|\bmots? (?:est|sont) nécessaires?\b|\bil (?:ne )?(?:nous )?reste (?:que )?\d+ mots\b|"
    r"\b(?:total|compte|décompte) de \d+ mots\b|\bword count\b|\bnombre de mots\b|"
    r"Traduis ce paragraphe|Veuillez fournir (?:le|un|ce) (?:paragraphe|texte)|Impossible de fournir la traduction|Réponds uniquement|texte source n.a pas été fourni|"
    r"French translation|keep markers|^\s*(?:Je suis désolé|Désolé, (?:je|mais)|I['’]m sorry|Sorry,)|\bAs an AI\b|\ben tant qu.IA\b|"
    r"Voici (?:la traduction|le paragraphe traduit|le texte (?:réécrit|traduit|demandé|corrigé))|\bHere is the\b|"
    r"\bLONGUEUR\s*:|tolérance ±|\b(?:FAITS À UTILISER|DÉJÀ TRAITÉ|RAPPEL FINAL)\b", re.I | re.M)


# raisonnement EN FRANÇAIS (vu le 17/12 : « Nous devons produire un texte… », « L'utilisateur demande… », « F79 dit… »)
META_FR = re.compile(
    r"\bNous devons (?:produire|écrire|rédiger|inclure|éviter|traiter|nous limiter|respecter|suivre|utiliser|ajouter)\b|"
    r"\bL['’]utilisateur (?:demande|veut|souhaite|a demandé)\b|\bune question de l['’]utilisateur\b|"
    r"\b(?:les|des|aux) consignes\b.{0,40}\b(?:demandent|disent|suivre|imposent)|\bDoit suivre les consignes\b|"
    r"\bmarqueurs?\b.{0,30}\b(?:fait|faits|\[F)|\b(?:F\d{1,3}|P\d)\s+(?:dit|indique|mentionne|parle|précise)\b|"
    r"\benviron \d+ mots\b|\b\d+ mots (?:max|maximum|environ)\b|\bfait dur\b.{0,20}->|->\s*analyse d['’]expert|"
    r"\bpodcast \W?Grand Dossier\W?\s*(?:,|:|acte)|\bl['’]acte [«\"]", re.I)


def garde_fou(out, budget, titre="", court=False):
    """Retire les paragraphes de raisonnement / consignes / refus, puis ramène une réponse démesurée à sa longueur
    (au-delà de 2× la demande, ce n'est plus le texte demandé : on garde les premières phrases)."""
    paras = [x for x in re.split(r"\n\s*\n", out or "") if x.strip()]
    bons, n_rm = [], 0
    for x in paras:
        if not META.search(x) and not META_FR.search(x):
            bons.append(x)
        elif wc(x) <= 80:            # paragraphe court qui fuit : retiré entier
            n_rm += 1
        else:                        # long paragraphe : seules les phrases fautives partent
            if len(META_FR.findall(x)) >= 2:     # paragraphe de raisonnement : entier
                n_rm += 1
                continue
            ph = [y for y in SENT_SPLIT.split(x.strip()) if y and not META.search(y) and not META_FR.search(y)]
            n_rm += 1
            if ph:
                bons.append(" ".join(ph))
    if n_rm:
        print(f"   ! {titre} : {n_rm} paragraphe(s) avec raisonnement / consigne de l'IA nettoyé(s)")
    out = "\n\n".join(bons)
    n = wc(out)
    # au-delà de 2× (sections fixes courtes : citation, accueil) ou de 3× (chapitres : un texte riche peut déborder,
    # c'est voulu) ce n'est plus le texte demandé mais une IA qui boucle
    if budget and n > (max(budget * 2, budget + 150) if court else max(budget * 3, budget + 400)):
        garde, cpt = [], 0
        for para in re.split(r"\n\s*\n", out):
            phr = []
            for ph in SENT_SPLIT.split(para.strip()):
                if cpt >= budget * 1.15:
                    break
                phr.append(ph)
                cpt += wc(ph)
            if phr:
                garde.append(" ".join(phr))
            if cpt >= budget * 1.15:
                break
        out = "\n\n".join(garde)
        print(f"   ! {titre} : {n} mots pour {budget} demandés (réponse hors de contrôle) → ramenée à {wc(out)} mots")
    return out


def write_section(ctx, sec, budget, facts_by_id, prev_tail="", done_titles=(), extra_ids=(), device="", said=(), prio_gemini=False):
    ids = list(sec["fact_ids"]) + list(extra_ids)
    sel = [facts_by_id[i] for i in ids if i in facts_by_id]
    kind = sec["kind"]
    expert = ctx.get("style", "expert") != "satirique"
    role = structure.role(kind, sec, ctx, device) if expert else {
        "hook": "OUVERTURE : les 20 premières secondes décident de tout. Aucune source citée ici. Commence par le fait le plus violent suivi d'une punchline noire, puis annonce l'angle EXACT "
                "de la requête presque mot pour mot, avec un fait dur pour CHAQUE personne ou point en jeu, et promets ce que le live va démontrer. "
                "Aucune phrase qui relativise ou détourne l'angle. Puis lance le premier chapitre.",
        "chapter": f"CHAPITRE « {sec['titre']} » — angle : {sec.get('angle', '')}. Procédé de rythme : {device}.",
        "outro": "CONCLUSION : rappelle en rafale, SANS citer aucune source, les chiffres les plus lourds (un par personne ou point), reviens à l'angle exact de la requête, "
                 "chute la plus noire et la plus drôle du live, phrase de sortie mémorable, puis UNE question finale OUVERTE au public (jamais « abonnez-vous / partagez / likez », jamais « tapez 1 / écrivez X si… »). Pas de nouveau fait hors liste.",
    }[kind]
    extras = []
    if said:
        extras.append("FORMULES ET PUNCHLINES DÉJÀ UTILISÉES DANS CE LIVE (interdit de les reprendre, même reformulées : invente du neuf) : "
                      + " | ".join(said))
    if ctx["interactions"] and kind == "chapter":
        extras.append("Intègre une question OUVERTE au public, naturelle, sans casser le rythme (jamais de vote « tapez 1 / tapez 2 », jamais « écrivez X si… », jamais « likez / abonnez-vous »).")
    if not ctx["defense"]:
        extras.append("Ignore la règle 6 : ne développe pas les faits 'contre'.")
    current = sec.get("text")
    mode = ""
    if current:
        mode = (f"\nTEXTE ACTUEL (à retravailler) :\n{current}\n\nRéécris-le pour atteindre la longueur demandée. "
                "Pour RACCOURCIR : supprime d'abord redites, digressions et faits d'importance ≤3, jamais ceux d'importance 5. "
                "Pour ALLONGER : ajoute les faits supplémentaires fournis, puis approfondis mécanismes, conséquences et comparaisons "
                "entre faits existants. Jamais de hors-sujet ni de remplissage.")
    fil = ""
    if ctx.get("points"):
        fil = ("\nFIL DE LA REQUÊTE (le live doit honorer chacun de ces points, sans rien inventer ni édulcorer"
               + (f" ; ce chapitre porte surtout sur : {', '.join(sec['points'])}" if sec.get("points") else "") + ") :\n"
               + points_text(ctx) + "\n")
    p = f"""{structure.STYLE_EXPERT if expert else STYLE}
{structure.PODCAST if ctx.get("podcast") else ""}
{structure.RECIT if (ctx.get("podcast") or ctx.get("darknet")) else ""}
{darknet_consigne(ctx)}
{notebooklm_consigne(ctx)}
{structure.regles_public(ctx["lang"]["code"])}
{TRUTH}

SUJET DU LIVE : {ctx['sujet']}{fil}
THÈSE : {ctx['these'] or '(aucune)'}
{comprehension(ctx)}
LANGUE DU LIVE : {ctx['lang']['nom']} — écris TOUT le texte en {ctx['lang']['nom']} (les faits fournis peuvent être dans une autre langue : traduis-les fidèlement, chiffres et noms intacts).
{role}
{' '.join(extras)}

LONGUEUR : environ {budget} mots. C'est un repère, pas un couperet : si le sujet l'exige vraiment pour être compris
(mécanisme, précédent, démonstration), tu peux aller jusqu'à {round(budget * 1.3)} mots ; jamais de remplissage pour atteindre
le chiffre, jamais une idée amputée pour tenir dedans. Texte parlé continu à lire au téléprompteur, paragraphes courts,
sans titre, sans liste, sans indication de scène.
DÉJÀ TRAITÉ (ne pas répéter) : {', '.join(done_titles) or 'rien'}
FIN DU PASSAGE PRÉCÉDENT (enchaîne naturellement) : {prev_tail[-350:] or '(début du live)'}

FAITS À UTILISER :
{facts_text(sel) or '(aucun fait spécifique : reprends et mets en perspective ceux déjà cités)'}
{mode}
RAPPEL FINAL — LANGUE : écris TOUT le texte en {ctx['lang']['nom']} et UNIQUEMENT en {ctx['lang']['nom']} (consignes et exemples ci-dessus = registre, pas langue).
Écris maintenant le texte, rien d'autre."""
    from . import relais
    relais.PLAFOND_MOTS = int(budget * 2.5) + 150 if budget else 0
    try:
        # écriture des chapitres : Gemini d'abord (les relais gratuits inventent des faits sur les longs textes) —
        # relais seulement si Gemini est épuisé ; variable ECRITURE_GEMINI=non pour revenir aux relais d'abord
        out = garde_fou(_tidy(llm.text(llm.ask(p, temperature=0.95, gemini_d_abord=prio_gemini and os.getenv("ECRITURE_GEMINI", "oui") != "non")), set(ids)), budget, sec.get("titre", ""), sec.get("kind") in ("citation", "programme"))
    finally:
        relais.PLAFOND_MOTS = 0
    if not current and len(out.split()) < max(8, budget * 0.25):      # réponse vide / bloquée / tronquée : un second essai
        out2 = garde_fou(_tidy(llm.text(llm.ask(p, temperature=1.0)), set(ids)), budget, sec.get("titre", ""), sec.get("kind") in ("citation", "programme"))
        if len(out2.split()) > len(out.split()):
            out = out2
    # OUVERTURE « EXPOSÉ NEUTRE » (24/12/2026, live KSA : hook et accueil sortis en exposé équilibré de plateau — « بينما يرى باحثون…
    # يؤكد مسؤولون آخرون », 600 mots au lieu de 6 phrases choc) : sur un sujet sensible l'IA « se protège » en équilibrant. Détecté
    # sans IA (marqueurs de faux équilibre, ou réponse démesurée), l'ouverture est réécrite UNE fois avec la consigne explicite ;
    # si elle reste neutre, la meilleure des deux (la moins équilibrée) est gardée et c'est signalé dans le journal.
    if kind in ("hook", "programme") and (_neutre(out) or wc(out) > max(budget * 2.5, budget + 120)):
        p2 = p + ("\n\nTA VERSION PRÉCÉDENTE ÉTAIT UN EXPOSÉ NEUTRE ET ÉQUILIBRÉ (« d'un côté… de l'autre », « des analystes estiment… »,"
                  " « en revanche, les autorités affirment… ») ET TROP LONGUE : c'est INTERDIT ici. La chaîne PREND POSITION : "
                  "les faits les plus durs, dits sans détour, en phrases courtes et parlées, sans aucune source citée, sans contrepartie. "
                  f"{'Des phrases courtes, un fait dur dans chacune,' if kind == 'hook' else 'UNE phrase'} et rien d'autre.")
        out2 = garde_fou(_tidy(llm.text(llm.ask(p2, temperature=0.9)), set(ids)), budget, sec.get("titre", ""), kind == "programme")
        if out2.strip() and (_neutre(out2) <= _neutre(out)):
            out = out2
        if _neutre(out):
            # (27/12/2026, NotebookLM « austérité » : hook lu = 200 mots d'exposé « selon diverses enquêtes… de leur côté, le
            # gouvernement… ») : jamais d'ouverture tiède à l'antenne. 1) on retire les phrases d'équilibre ; 2) s'il ne reste
            # pas assez, une 3e écriture SANS la matière (seulement l'angle du live) ; 3) sinon on garde ce qui reste.
            garde = [ph for ph in re.split(r"(?<=[.!?…])\s+", out) if ph.strip() and not _neutre(ph)]
            try:     # 3e écriture SANS la matière (seulement le sujet et l'angle) : c'est la matière équilibrée qui contamine
                p3 = (f"Écris en {ctx['lang']['nom']} {'3 à 6 phrases courtes' if kind == 'hook' else 'UNE phrase'} d'ouverture de live, "
                      f"parlées, choc, indignées, qui PRENNENT POSITION (jamais « d'un côté… de l'autre », jamais « selon diverses "
                      f"enquêtes », aucune source citée, aucun contrepoint) sur ce sujet : {ctx.get('sujet', '')}. Angle : "
                      f"{ctx.get('these', '')}. N'invente aucun chiffre. Rien d'autre que le texte.")
                out3 = garde_fou(_tidy(llm.text(llm.ask(p3, temperature=0.8)), set(ids)), budget, sec.get("titre", ""), kind == "programme")
            except Exception as e:  # noqa: BLE001
                if type(e).__name__ == "IAPayanteEpuisee":
                    raise
                out3 = ""
            if out3.strip() and not _neutre(out3):
                out = out3
                print(f"   {sec.get('titre', '')} : ouverture neutre remplacée par une ouverture qui prend position")
            elif len(garde) >= 2 and wc(" ".join(garde)) >= 20:
                out = " ".join(garde)
                print(f"   {sec.get('titre', '')} : phrases d'exposé neutre retirées de l'ouverture")
            if _neutre(out):
                print(f"   ! {sec.get('titre', '')} : ouverture encore neutre après réécriture — relis-la avant le live")
    return garde_fou(controle_langue(ctx, out, p, set(ids)), budget, sec.get("titre", ""), sec.get("kind") in ("citation", "programme"))


# marqueurs de faux équilibre (français / arabe) : un exposé « les uns disent… les autres affirment… »
_NEUTRE = re.compile(r"d'un côté|de l'autre côté|d'un autre côté|en revanche, (les autorités|le gouvernement)|certains analystes|"
                     r"بينما يرى|في المقابل|وفي المقابل|من جهة أخرى|يؤكد مسؤولون|تتفاوت القراءات|يرى باحثون|يرى منتقدون|"
                     r"على الصعيد|ويُنظر إلى|بينما تعتبره", re.I)


# formules de « plateau prudent » qui n'ont rien à faire dans une ouverture (27/12/2026)
_PRUDENT = re.compile(r"selon diverses enquêtes|font l'objet de vives controverses|de leur côté, (les|le)|les détracteurs|les partisans de|"
                      r"selon cette perspective|pour les critiques de|les représentants du gouvernement", re.I)


def _neutre(t):
    return len(_NEUTRE.findall(t or "")) + len(_PRUDENT.findall(t or ""))


def _traducteur(ctx):
    nom = ctx["lang"]["nom"]

    def traduire(par):
        q = (f"Traduis ce paragraphe de script parlé en {nom}, fidèlement, avec le même ton et le même rythme oral. "
             "Garde EXACTEMENT les marqueurs de source comme [F12], les chiffres et les noms propres. "
             f"Réponds uniquement par le paragraphe traduit, en {nom}.\n\n{par}")
        t = llm.text(llm.ask(q, temperature=0.2, fatal=False)).strip()
        # refus, consigne recopiée, « veuillez fournir le texte », traduction 2× plus longue : pas une traduction → paragraphe retiré
        if not t or META.search(t) or wc(t) > wc(par) * 2 + 20:
            return ""
        return t
    return traduire


def controle_langue(ctx, out, prompt, allowed):
    """Un passage écrit dans une autre langue que celle du live : réécriture (2 essais), puis traduction des
    paragraphes fautifs, puis retrait en dernier recours. Jamais de script en deux langues."""
    code, nom = ctx["lang"]["code"], ctx["lang"]["nom"]
    bad = langue.mauvais(out, code)
    for essai in range(2):
        if not bad:
            return out
        print(f"   ! langue : {len(bad)} paragraphe(s) hors {nom} -> réécriture ({essai + 1}/2)")
        try:
            out2 = _tidy(llm.text(llm.ask(prompt + f"\n\nATTENTION : ta réponse précédente contenait des paragraphes dans une "
                                                    f"autre langue. Cette fois, CHAQUE phrase en {nom}, sans exception.",
                                          temperature=0.7)), allowed)
        except (SystemExit, RuntimeError) as e:
            print(f"   ! réécriture impossible ({str(e)[:80]})")
            break
        bad2 = langue.mauvais(out2, code)
        if len(out2.split()) >= len(out.split()) * 0.6 and len(bad2) < len(bad):
            out, bad = out2, bad2
    if bad:
        out, tr, rm = langue.corriger(out, code, nom, _traducteur(ctx))
        out = _tidy(out, allowed)
        ctx.setdefault("langue_corrections", [0, 0])
        ctx["langue_corrections"][0] += tr
        ctx["langue_corrections"][1] += rm
        print(f"   langue : {tr} paragraphe(s) traduit(s), {rm} retiré(s)")
    return out


ATTR_MID = re.compile(r",\s*(selon|d'après|d’après|affirme|affirment|rapporte|according\s+to|says|reports|secondo|stando\s+a|riporta)\s+((?:l[ae']\s?|les\s)?[A-ZÉÈÀ][\w.’'\- ]{1,40}?)(?=\s*(?:\[F\d+\])*\s*[,.;!?…])")
ATTR_HEAD = re.compile(r"(^|(?<=[.!?…]\s))(Selon|D'après|D’après|According\s+to|Secondo|Stando\s+a)\s+((?:l[ae']\s?|les\s)?[A-ZÉÈÀ][\w.’'\- ]{1,40}?),\s*(\w)")


ATTR_AR = re.compile(r"[،,]?\s*(?:وفقاً|وفقا|بحسب|حسب|نقلاً\s+عن|نقلا\s+عن)\s+(?:لـ\s*)?([^\s،,.!؟\[]+(?:\s+[^\s،,.!؟\[]+)?)")


def dedup_attributions(secs):
    """Une même source n'est nommée à voix haute qu'une fois dans tout le live : les reprises suivantes sont supprimées."""
    seen = set()

    def key(name):
        return re.sub(r"^(l[ae']\s?|les\s)", "", name.strip().lower())

    def mid(m):
        k = key(m.group(2))
        if k in seen:
            return ""
        seen.add(k)
        return m.group(0)

    def head(m):
        k = key(m.group(3))
        if k in seen:
            return m.group(1) + m.group(4).upper()
        seen.add(k)
        return m.group(0)

    n0 = sum(len(ATTR_MID.findall(x["text"])) + len(ATTR_HEAD.findall(x["text"])) for x in secs)
    for sec in secs:
        t = sec["text"]
        out, pos = [], 0
        for m in sorted(list(ATTR_MID.finditer(t)) + list(ATTR_HEAD.finditer(t)), key=lambda m: m.start()):
            if m.start() < pos:
                continue
            out.append(t[pos:m.start()])
            out.append(mid(m) if m.re is ATTR_MID else head(m))
            pos = m.end()
        out.append(t[pos:])
        sec["text"] = re.sub(r"[ \t]{2,}", " ", "".join(out))
    seen_ar = set()

    def ar(m):
        k = m.group(1)
        if k in seen_ar:
            return ""
        seen_ar.add(k)
        return m.group(0)
    for sec in secs:
        sec["text"] = ATTR_AR.sub(ar, sec["text"])
    n1 = sum(len(ATTR_MID.findall(x["text"])) + len(ATTR_HEAD.findall(x["text"])) for x in secs)
    if n0 != n1:
        print(f"   citations orales répétées supprimées : {n0} -> {n1}")


# ------------------------------------------------------------------ orchestration
def generate(ctx, facts, words):
    by_id = {f["id"]: f for f in facts}
    expert = ctx.get("style", "expert") != "satirique"
    chosen, unused = select_facts(facts, words, [x["id"] for x in ctx.get("points") or []])
    print(f"   {len(chosen)} faits retenus pour {words} mots ({len(unused)} en réserve) — style {'expert' if expert else 'satirique'}")
    rep = ctx.get("reprise_sections") or {}
    sauver = ctx.get("sauver_sections") or (lambda etat: None)
    if rep.get("chapters"):                       # reprise : même plan, mêmes faits, rien n'est réécrit inutilement
        titre, chapters = rep.get("titre", ""), [dict(c) for c in rep["chapters"]]
        chapters = [c for c in chapters if all(i in by_id for i in c.get("fact_ids", []))] or chapters
        print(f"   plan repris ({len(chapters)} chapitres)")
    else:
        titre, chapters = plan(ctx, chosen, words)
    etat = {"titre": titre, "chapters": [{k: v for k, v in c.items() if k != "text"} for c in chapters],
            "citation": rep.get("citation"), "textes": dict(rep.get("textes") or {})}
    sauver(etat)

    top = sorted(chosen, key=score, reverse=True)[:5]
    best = sorted(chosen, key=score, reverse=True)
    per_point = [next((f for f in best if f.get("point") == x["id"]), None) for x in ctx.get("points") or []]
    per_point = [f["id"] for f in per_point if f]
    hook_ids = list(dict.fromkeys(per_point + [f["id"] for f in top[:2]]))[:6]       # un fait dur par point dans l'ouverture
    outro_ids = list(dict.fromkeys(per_point + [f["id"] for f in top[:3]]))[:6]

    fixed = 0          # mots écrits à l'identique (citation, accueil) : décomptés du budget
    pre, post = [], []
    if expert:
        cit = None
        cit = etat.get("citation")
        if not cit:
            try:
                cit = structure.citation(ctx)
            except Exception as e:                      # jamais bloquant : le live part sans citation
                print(f"   ! citation d'ouverture indisponible ({str(e)[:80]})")
        ctx["citation"] = etat["citation"] = cit
        sauver(etat)
        accueil = structure.chaine(ctx["lang"]["code"]).get("accueil", "")
        fixed = (len(structure.citation_text(cit, ctx["lang"]["code"]).split()) if cit else 0) + len(accueil.split())
        actes = [c["titre"] for c in chapters]
        # sections fixes plafonnées en mots : sur un long format (podcast 1 h 30), 6 % de conclusion = 800 mots → l'IA
        # remplissait en résumant tous les chapitres ; les mots libérés vont aux chapitres (le fond)
        # (27/12/2026) ORDRE DES LIVES ÉCRITS EN CHAT, partout : la CITATION d'abord (+ son pont), puis le hook choc, puis l'accueil
        pre = [{"kind": "citation", "titre": "Citation", "fact_ids": [], "budget": 20}] if cit else []
        pre.append({"kind": "hook", "titre": "Hook", "fact_ids": hook_ids[:5 if words >= 1500 else 3],
                    # assez long pour tenir jusqu'à 1 min 30 avec des FAITS : l'accueil et le programme ne tombent plus avant
                    "budget": min(350, max(35, round(words * 0.035), min(180, round(words * 0.1))))})
        pre.append({"kind": "programme", "titre": "Accueil et programme", "fact_ids": [], "budget": 30,   # 1 phrase (mesuré : le public swipe)
                    "actes": actes, "teaser": ctx.get("teaser", ""), "accueil": accueil})
        if len(chapters) > 1 or ctx.get("titres"):
            post.append({"kind": "liens", "titre": "Je relie les points", "fact_ids": per_point or [f["id"] for f in top[:4]],
                         "budget": min(600, max(70, round(words * 0.08))), "actes": actes})
        fin = "Le mot de la fin" if any(re.match(r"\s*conclu", c["titre"], re.I) for c in chapters) else "Conclusion"
        post.append({"kind": "outro", "titre": fin, "fact_ids": [], "budget": min(300, max(60, round(words * 0.06)))})
    else:
        pre = [{"kind": "hook", "titre": "Ouverture", "fact_ids": hook_ids, "budget": min(350, max(45, round(words * 0.05)))}]
        post = [{"kind": "outro", "titre": "Conclusion", "fact_ids": outro_ids, "budget": min(300, max(55, round(words * 0.07)))}]

    body = max(80, words - fixed - sum(x["budget"] for x in pre + post))
    for c in chapters:
        c["kind"] = "chapter"
        c["weight"] = sum(score(by_id[i]) for i in c["fact_ids"]) + 1
    tot = sum(c["weight"] for c in chapters)
    for c in chapters:
        c["budget"] = round(body * c["weight"] / tot)
    secs = pre + chapters + post
    devices = structure.DEVICES_EXPERT if expert else DEVICES

    tail, titles = "", []
    for k, s in enumerate(secs):
        cle = f"{k}:{s['kind']}:{s['titre']}"
        deja = garde_fou(etat["textes"].get(cle) or "", 0, s["titre"]) if (etat["textes"].get(cle) or "").strip() else ""
        if deja and s["kind"] != "chapter" and wc(deja) > s["budget"] * 2.5 + 100:
            print(f"   à réécrire : {s['titre']} ({wc(deja)} mots pour {s['budget']} : hors format)")
            deja = ""
        if deja and s["kind"] == "chapter" and wc(deja) < s["budget"] * 0.5:
            print(f"   à réécrire : {s['titre']} ({wc(deja)} mots propres sur {s['budget']} : le reste était du brouillon d'IA)")
            deja = ""
        if deja:                                                # déjà écrite (et propre) lors d'un run précédent
            s["text"] = etat["textes"][cle] = deja
            print(f"   déjà écrite : {s['titre']} ({wc(s['text'])} mots)")
            tail = clean(s["text"])
            titles.append(s["titre"])
            continue
        print(f"   écriture : {s['titre']} ({s['budget']} mots)")
        try:
            s["text"] = write_section(ctx, s, s["budget"], by_id, tail, titles,
                                      device=devices[k % len(devices)], said=structure.deja_dit(secs[:k]), prio_gemini=True)
            if s.get("kind") in ("chapter", "hook", "liens"):
                s["text"] = oral.finition_orale(oral.phrases_courtes(s["text"]), max_tics=2)
            if s.get("kind") == "hook" and wc(s["text"]) >= 20:      # ⏱ règle des 90 premières secondes, vérifiée
                s["text"] = ouverture.corriger({"hook": s["text"]}, ctx["lang"]["code"], ctx["lang"]["nom"], llm.ask_json,
                                               suite=" / ".join([str(ctx.get("teaser") or "")] + [c["titre"] for c in chapters]),
                                               titres=[c["titre"] for c in chapters[2:] + chapters[1:2]])[0]["hook"]
        except (SystemExit, RuntimeError) as e:     # quota/délai : on garde ce qui est déjà écrit
            print(f"   ! écriture interrompue ({str(e)[:110]}) : {len(secs) - k} section(s) non écrite(s)")
            for rest in secs[k:]:
                rest.setdefault("text", "")
            break
        if s["kind"] == "citation":                 # la citation est posée mot pour mot, l'IA n'écrit que le pont
            s["text"] = structure.citation_text(ctx["citation"], ctx["lang"]["code"]) + "\n\n" + s["text"]
        if s["kind"] == "programme" and s.get("accueil"):
            s["text"] = s["accueil"] + " " + s["text"]
        if (s.get("text") or "").strip():
            etat["textes"][cle] = s["text"]
            sauver(etat)
        tail = clean(s["text"])
        titles.append(s["titre"])
    for s in secs:             # citation / accueil écrits même si l'IA a échoué sur leur section
        if s["kind"] == "citation" and not s.get("text", "").strip() and ctx.get("citation"):
            s["text"] = structure.citation_text(ctx["citation"], ctx["lang"]["code"])
        if s["kind"] == "programme" and not s.get("text", "").strip() and s.get("accueil"):
            s["text"] = s["accueil"]
    secs = [s for s in secs if s.get("text", "").strip()]
    if not any(s["kind"] == "chapter" for s in secs):
        raise SystemExit("Aucune section n'a pu être écrite (quota ou délai) : les faits et sources restent dans donnees.json.")

    ch = structure.chaine(ctx["lang"]["code"])
    protect = (ch.get("accueil"), ch.get("signature"),
               structure.citation_text(ctx["citation"], ctx["lang"]["code"]) if ctx.get("citation") else "")
    dedup_attributions(secs)
    structure.anti_repetition(secs, protect=protect)
    for passe in range(2):          # le calage peut réintroduire une formule : on nettoie, et on recale une fois si ça a trop raccourci
        try:
            fit(ctx, secs, words, by_id, unused)
        except (SystemExit, RuntimeError) as e:
            print(f"   ! calage final interrompu ({str(e)[:100]}) : on garde le texte déjà écrit")
            break
        dedup_attributions(secs)
        structure.anti_repetition(secs, protect=protect)
        if sum(wc(s["text"]) for s in secs) >= words * 0.95:
            break
    # PARALLÈLES HISTORIQUES écrits de mémoire : exacts et pertinents, sinon retirés (une 2e IA juge ; les faits [F#] intacts)
    hist = {i: sec["text"] for i, sec in enumerate(secs) if sec["kind"] in ("chapter", "hook", "liens", "outro")}
    if hist:
        histoire.verifier(hist, titre or ctx.get("these") or "", llm.ask_json)
        for i, t in hist.items():
            secs[i]["text"] = t
    # contrôle final de la langue sur tout le script (citation et accueil compris) : rien ne passe
    code, nom = ctx["lang"]["code"], ctx["lang"]["nom"]
    for sec in secs:
        if langue.mauvais(sec["text"], code):
            sec["text"], tr, rm = langue.corriger(sec["text"], code, nom, _traducteur(ctx))
            ctx.setdefault("langue_corrections", [0, 0])
            ctx["langue_corrections"][0] += tr
            ctx["langue_corrections"][1] += rm
            print(f"   ! langue (contrôle final, {sec['titre']}) : {tr} traduit(s), {rm} retiré(s)")
    return titre, secs




def _sentence_value(sent, by_id):
    ids = re.findall(r"\[(F\d+)\]", sent)
    vals = [score(by_id[i]) for i in ids if i in by_id]
    return max(vals) if vals else 4        # phrase sans fait (humour, transition) : valeur moyenne


# début de phrase qui s'appuie sur la précédente (la retirer rendrait la suivante incompréhensible)
SUITE = re.compile(r"\s*(?:\[F\d+\]\s*)*[«\"“]?\s*(?:Et|Mais|Donc|Or|Pourtant|Puis|Ensuite|Alors|Ainsi|Ce|Cet|Cette|Ces|Cela|Ça|C['’]est|"
                   r"Il|Elle|Ils|Elles|Lui|Leur|Leurs|Celui|Celle|Ceux|Autrement dit|En clair|Résultat|Conséquence|Bref|Même|Sauf|"
                   r"And|But|So|This|That|These|It|They|He|She|Ma|E|Quindi|Questo|Questa|Così|و|لكن|هذا|هذه|ف)\b", re.I)


def _trim(secs, target, by_id, tol):
    """Raccourcit SANS appel LLM : retire d'abord les phrases de moindre valeur (jamais l'ouverture ni la conclusion)."""
    floor = target * (1 - tol)
    for sec in secs:            # une section hors chapitre démesurée (ouverture, citation…) est ramenée AVANT de toucher aux chapitres
        if sec["kind"] != "chapter" and sec.get("budget") and wc(sec["text"]) > max(sec["budget"] * 2.5, sec["budget"] + 200):
            sec["text"] = garde_fou(sec["text"], sec["budget"], sec.get("titre", ""))
    total = sum(wc(s["text"]) for s in secs)
    cands = []
    for si, sec in enumerate(secs):
        if sec["kind"] != "chapter":
            continue
        txt = re.sub(r"([.!?…])\s*((?:\[F\d+\])+)", r" \2\1", sec["text"])
        paras = [[x for x in SENT_SPLIT.split(p.strip()) if x] for p in re.split(r"\n\s*\n", txt) if p.strip()]
        sec["_paras"] = paras
        for pi, para in enumerate(paras):
            for k, sent in enumerate(para):
                cands.append((_sentence_value(sent, by_id), -wc(sent), si, pi, k))
    removed = set()
    for val, negw, si, pi, k in sorted(cands):
        w = -negw
        if total - w < floor:
            continue
        # couper intelligemment, jamais au prix du sens : on ne retire que l'accessoire (valeur ≤ 6 sur 16 : fait secondaire,
        # transition, redite ; jamais un fait important ou choc) et jamais une
        # phrase dont la suivante dépend (« Et… », « Ce… », « Donc… ») ; si ça ne suffit pas, le podcast / live dure plus longtemps
        if val > 6:
            continue
        para = secs[si]["_paras"][pi]
        if k + 1 < len(para) and SUITE.match(para[k + 1]):
            continue
        if total <= target * (1 + tol / 2):
            break
        removed.add((si, pi, k))
        total -= w
    for si, sec in enumerate(secs):
        if "_paras" not in sec:
            continue
        paras = [[x for k, x in enumerate(para) if (si, pi, k) not in removed] for pi, para in enumerate(sec["_paras"])]
        sec["text"] = "\n\n".join(" ".join(p) for p in paras if p)
        del sec["_paras"]
    return total


def fit(ctx, secs, target, by_id, unused, tol=0.03, rounds=5):
    """Cale le texte sur la durée. Trop long : coupe l'accessoire (sans LLM). Trop court : étoffe par du fond.
    Une réécriture n'est gardée que si elle rapproche vraiment de la cible."""
    for r in range(rounds):
        total = sum(wc(s["text"]) for s in secs)
        diff = target - total
        print(f"   calage {r + 1}: {total}/{target} mots")
        if abs(diff) <= target * tol:
            return
        body = [s for s in secs if s["kind"] == "chapter"] or secs
        if diff < 0:
            now = _trim(secs, target, by_id, tol)
            reste = sum(wc(s['text']) for s in secs)
            print(f"   coupe de l'accessoire seulement : {total} -> {reste} mots")
            if reste > target * (1 + tol):
                print(f"   le fond demande plus de temps : {reste - target} mots de plus que prévu "
                      f"(≈ +{(reste - target) / config.WPM:.0f} min) gardés plutôt que de couper dans le sens")
            return
        if not unused:
            # plus aucun fait inutilisé : on N'ÉTIRE PAS le texte (étirer sans matière = remplissage, et les IA inventent
            # alors des faits) — le podcast / live dure simplement moins que prévu
            print(f"   matière épuisée : {total} mots gardés tels quels (≈ {total / config.WPM:.0f} min), sans remplissage")
            return
        tw = sum(s.get("weight", 1) for s in body)
        for s in body:
            if not unused:
                break
            share = round(diff * s.get("weight", 1) / tw)
            share = min(share, len(unused) * config.WORDS_PER_FACT)   # on n'ajoute que ce que de NOUVEAUX faits justifient
            if share < 20:
                continue
            want = wc(s["text"]) + share
            n_extra = min(len(unused), max(0, share // config.WORDS_PER_FACT))
            extra = [unused.pop(0) for _ in range(n_extra)]
            for f in extra:
                by_id[f["id"]] = f
            old = s["text"]
            new = write_section(ctx, s, want, by_id, extra_ids=[f["id"] for f in extra],
                                said=structure.deja_dit([x for x in secs if x is not s], 30))
            if abs(wc(new) - want) < abs(wc(old) - want):
                s["text"] = new
                s["fact_ids"] = s["fact_ids"] + [f["id"] for f in extra]
            else:
                print("   réécriture écartée (elle s'éloignait de la cible)")


def notebooklm_consigne(ctx):
    if not ctx.get("notebooklm"):
        return ""
    from . import notebooklm
    return notebooklm.consigne(ctx)


def darknet_consigne(ctx):
    dn = ctx.get("darknet")
    if not dn:
        return ""
    from . import darknet
    return darknet.CONSIGNE.format(n=dn.get("n"), titre=dn.get("titre", ""))
