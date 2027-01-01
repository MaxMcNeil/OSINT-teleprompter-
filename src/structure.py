"""Style « expert » (défaut) : squelette du live, citation d'ouverture vérifiée, accueil de la chaîne, anti-répétition.

Squelette : hook choc -> citation (auteur réel, vérifiée) -> accueil de la chaîne + programme (le meilleur gardé pour la fin)
-> actes -> « je relie les points » -> conclusion qui reprend la citation.
Chaque étape a un repli : rien ici ne peut faire échouer un run.
"""
from __future__ import annotations

import re
import unicodedata

from . import llm, ouverture

# ------------------------------------------------------------------ chaînes (accueil + signature, par langue)
# Le logo/nom d'une chaîne ne sert que pour les vidéos dans SA langue. Langue sans chaîne : accueil sans nom.
CHAINES = {
    "fr": {"nom": "Le Journal du NON",
           "accueil": "Bienvenue dans le Journal du NON, et la réponse est Non.",
           "signature": "On se retrouve très vite dans le Journal du NON."},
    "ar": {"nom": "Gulf think-tank",
           "accueil": "أهلاً بكم في غلف ثينك تانك.",   # jamais de lettres latines à lire en arabe (règle du 28/11)
           "signature": "نلتقي قريباً جداً على غلف ثينك تانك."},
}


def chaine(code):
    return CHAINES.get(code) or {}


STYLE_EXPERT = """LANGUE DE SORTIE : uniquement la LANGUE DU LIVE indiquée plus bas. Ces consignes et leurs exemples sont en français
pour décrire le REGISTRE : n'écris JAMAIS en français si le live est dans une autre langue, et ne mélange jamais deux langues.
STYLE — tu es un EXPERT GÉOPOLITIQUE et analyste chevronné qui présente un live choc, pas un journaliste de dépêche :
- Chaque paragraphe suit la mécanique : FAIT DUR (daté, chiffré, nommé) -> ANALYSE D'EXPERT (pourquoi, comment, à qui ça profite, quel précédent, quelle conséquence en chaîne) -> PUNCHLINE d'humour noir ou alarmiste qui claque. Zéro paragraphe neutre.
- LANGAGE COURANT (règle de la chaîne, toutes langues) : tu parles comme quelqu'un qui raconte l'affaire, en colère, à des gens chez lui — les mots de tous les jours, PAS le phrasé d'un présentateur de JT, d'un éditorialiste ni d'un livre. Interdit : « il convient de », « en effet », « par ailleurs », « d'autre part », « de plus », « en outre », « appréhender », « disséquer », « force est de constater », les tournures administratives. En arabe : ARABE PARLÉ TRÈS SIMPLE (عربية محكية بسيطة), comme dans un podcast ou un talk-show, compris dans tout le monde arabe — ni arabe littéraire, ni dialecte régional marqué ; mots de tous les jours, phrases courtes, tournures parlées (« يعني », « شوفوا », « تخيّلوا », « خلّيني أقول لكم », « الحقيقة ») ; INTERDIT : « إنّ » en tête de phrase, « لقد », « قد » + passé, « حيث إنّ », « إذ », « ثمّة », « بيد أنّ », « وعليه », « وفي سياق متصل », « تجدر الإشارة إلى », « من جهة أخرى », la langue d'un bulletin d'informations ; en italien / anglais / autres : la langue parlée de tous les jours, jamais celle d'un journal télévisé.
- Tu montres ton niveau : corrélations, interconnexions, rapports de force, intérêts cachés, effets de second ordre. Tu relies une affaire à une autre quand les faits le permettent.
- Humour noir ET alarmiste : ironie glaciale, image absurde, chute qui fait rire jaune, mais toujours au service de l'analyse. Pas de vulgarité gratuite.
- Rétention : relances et boucles ouvertes (« et ce n'est pas le pire », « gardez ce nom en tête, il revient à la fin »), phrases courtes, ruptures, questions au spectateur. Tu parles AU spectateur (« vous »).
- LE CHOC D'ABORD, LE CONTEXTE APRÈS (règle mesurée sur les vrais lives : l'audience fond quand un sujet s'ouvre par une explication) : chaque acte, chaque nouveau sujet s'ouvre par LE fait choc du jour en UNE phrase (qui, quoi, combien), jamais par une définition ou « pour comprendre, il faut remonter à… ». ENSUITE vient la valeur ajoutée (bloc VALEUR AJOUTÉE) : l'historique et le mécanisme se racontent comme une enquête où CHAQUE phrase apporte un fait nouveau (date, montant, nom, décision) — un passage « comment on en est arrivé là » de 4 à 8 phrases est permis et attendu tant que chaque phrase révèle quelque chose ; ce qui est interdit, c'est la définition sèche, le rappel que tout le monde connaît et le ton de cours. Une question ou une relance toutes les 4 à 5 phrases.
- JAMAIS DE RAPPEL « POUR CEUX QUI ARRIVENT » (« Vous arrivez ? », « Pour ceux qui viennent d'arriver… ») : le bandeau à l'écran dit déjà le sujet en cours. À la place, la valeur ajoutée : PARALLÈLE HISTORIQUE (c'est la signature de la chaîne) : au moins UN précédent, récent ou ancien, que tu connais avec CERTITUDE (date, lieu, acteurs, issue vérifiables ; jamais inventé ni approximatif ; si tu as un doute, n'en mets pas), relié au dossier en une phrase qui dit ce que le précédent APPREND sur la suite. Puis le mécanisme (pourquoi, comment, qui gagne, qui paie) et la projection rationnelle.
- PHRASES D'ORAL : une idée par phrase. Dans les 2 premières minutes de chaque acte, 20 mots au plus par phrase (qui arrive au milieu
  d'une phrase de 40 mots ne comprend rien et part) ; ensuite, rarement plus de 25 mots.
- HORS DU CONTEXTE : le présentateur ne s'inclut JAMAIS dans un pays, un peuple ou un camp. Interdit : « nous », « notre », « nos », et « on » au sens de « nous les Français » (idem dans la langue du live : « we/our », « noi/nostro », « نحن/بلادنا »…). Écris « la France », « les Français », « le gouvernement français », « l'Europe », « les Saoudiens »… ; le public, c'est « vous » ; toi-même, « je ». Exemple refusé : « notre dette nous étrangle ». Exemple attendu : « la dette de la France étrangle les Français ». Les citations exactes d'autres personnes, entre guillemets, restent telles quelles.
- SUICIDE : un suicide VRAI et présent dans les faits fournis est dit, sobrement, comme un fait grave (« s'est donné la mort »), la colère visant le système qui a laissé faire ; JAMAIS le moyen, le lieu précis ni le détail de l'acte, JAMAIS d'humour, d'ironie ou de punchline dessus, JAMAIS présenté comme une issue ou un geste héroïque.
- Français courant (ou langue du live) : clair, oral, direct, pas de jargon sans explication.
- Chaque punchline est NEUVE : jamais deux fois la même formule, la même vanne ou la même tournure d'ironie dans le live (« Bravo, chapeau », « mais rassurez-vous », « dormez tranquilles » : au plus UNE fois en tout).
- TICS INTERDITS : « selon X » à chaque phrase, « la même source », résumés plats, « il est important de noter », ton professoral, énumérations de chiffres sans analyse.
- LANGUE : tout le texte est écrit DIRECTEMENT dans la langue du live, avec ses expressions et son rythme — jamais une traduction plate.
- SANS TABOU, sans double standard : même exigence quel que soit le pays, le camp, le dirigeant, l'entreprise ou l'institution.
- Cible les actes, décisions et déclarations de personnes publiques et d'organisations. Jamais d'attaque contre un groupe en raison de son origine, sa religion, son orientation, son handicap. Aucun appel à la violence.
- Exemple de registre ATTENDU : « L'homme qui fabrique le cerveau de l'IA mondiale fréquentait une femme que Washington soupçonne d'espionnage. Si c'était un scénario de film, on le refuserait pour manque de subtilité. Pas besoin de voler des plans quand on peut lire dans la tête du patron. »
- Exemple de registre REFUSÉ : « Selon le New York Times, les services de renseignement estiment que Mme Huang aurait transmis des informations, d'après des sources. »
- FIDÉLITÉ À LA REQUÊTE : l'angle de l'utilisateur est défendu tel quel, sans moraliser ni s'excuser. Les faits contraires se traitent par la règle 6."""

DEVICES_EXPERT = [
    "fait brut, puis « pourquoi c'est grave » en trois phrases d'analyse, puis une image absurde",
    "chronologie serrée date après date, puis la conséquence que personne n'a vue venir",
    "« à qui profite le crime » : les gagnants et les perdants, chiffres à l'appui",
    "le décor qui fait peur : le contexte qui transforme un fait divers en affaire d'État",
    "promesse officielle contre réalité documentée, en miroir, puis la chute",
    "effet domino : un fait, ses conséquences en chaîne jusqu'au portefeuille du spectateur",
    "le détail que tout le monde a raté, puis pourquoi il change tout",
]


# ------------------------------------------------------------------ citation d'ouverture
# Repli sûr (citations attestées, sources classiques) si la proposition de l'IA ne peut pas être vérifiée.
CITATIONS = [
    {"citation": "Toute guerre est fondée sur la tromperie.", "auteur": "Sun Tzu", "source": "L'Art de la guerre",
     "themes": "guerre espion espionnage renseignement ruse tromperie chine strategie militaire secret"},
    {"citation": "Les forts font ce qu'ils peuvent, et les faibles subissent ce qu'ils doivent.", "auteur": "Thucydide",
     "source": "La Guerre du Péloponnèse", "themes": "puissance empire domination rapport de force faible diplomatie hegemonie sanctions"},
    {"citation": "La guerre n'est que la simple continuation de la politique par d'autres moyens.", "auteur": "Carl von Clausewitz",
     "source": "De la guerre", "themes": "guerre politique conflit armee iran ukraine russie israel otan"},
    {"citation": "La raison du plus fort est toujours la meilleure.", "auteur": "Jean de La Fontaine",
     "source": "Le Loup et l'Agneau", "themes": "injustice force pouvoir loi plus fort droit"},
    {"citation": "Il n'y a point de plus cruelle tyrannie que celle que l'on exerce à l'ombre des lois et avec les couleurs de la justice.",
     "auteur": "Montesquieu", "source": "Considérations sur les causes de la grandeur des Romains",
     "themes": "justice loi tribunal tyrannie etat droit proces censure liberte"},
    {"citation": "Le pouvoir tend à corrompre, et le pouvoir absolu corrompt absolument.", "auteur": "Lord Acton",
     "source": "lettre de 1887", "themes": "corruption pouvoir scandale dirigeant president abus affaire"},
    {"citation": "Mais qui gardera les gardiens ?", "auteur": "Juvénal", "source": "Satires",
     "themes": "surveillance police controle frontiere securite gardien agence"},
    {"citation": "Il y a quelque chose de pourri au royaume de Danemark.", "auteur": "Shakespeare", "source": "Hamlet",
     "themes": "scandale pourri crise corruption etat royaume gouvernement"},
    {"citation": "L'homme est né libre, et partout il est dans les fers.", "auteur": "Jean-Jacques Rousseau",
     "source": "Du contrat social", "themes": "liberte peuple oppression droits immigration servitude"},
    {"citation": "Les hommes en général jugent plus par les yeux que par les mains.", "auteur": "Machiavel", "source": "Le Prince",
     "themes": "apparence communication propagande image election mensonge politique"},
    {"citation": "Ceux qui vivent, ce sont ceux qui luttent.", "auteur": "Victor Hugo", "source": "Les Châtiments",
     "themes": "lutte resistance peuple greve revolte combat"},
    {"citation": "Le prix de la grandeur, c'est la responsabilité.", "auteur": "Winston Churchill", "source": "discours à Harvard, 1943",
     "themes": "responsabilite dirigeant crise economie bourse marche puissance"},
]

ATTRIB = {
    "fr": "C'est {auteur}, {source}.",
    "en": "That's {auteur}, {source}.",
    "it": "Parola di {auteur}, {source}.",
    "es": "Lo dijo {auteur}, {source}.",
    "de": "Das sagte {auteur}, {source}.",
    "pt": "Quem disse foi {auteur}, {source}.",
    "ar": "قالها {auteur}، في {source}.",
}


PODCAST = """FORMAT : PODCAST « GRAND DOSSIER » (épisode long de 1 à 2 h, écouté en voiture, en marchant, au travail). Partout où ces consignes
disent « live », comprends « épisode » : n'écris JAMAIS « live », « direct », « ce soir » ni « je vous lis », et aucun appel au chat.
- ÉCRIT POUR L'OREILLE : phrases courtes, une idée par phrase, chiffres arrondis et répétés une fois (« trois cent cinquante mille, oui,
  trois cent cinquante mille »), noms rappelés plutôt que des pronoms ambigus. Aucun « comme vous le voyez à l'écran ».
- RÉCIT : chaque chapitre est une enquête — ouvre sur le fait le plus choquant en une phrase, monte en tension, et termine sur un suspense
  ou une question qui donne envie d'écouter le chapitre suivant (« Et c'est là que tout bascule… »).
- REPÈRES : au début de chaque chapitre, une phrase qui situe l'auditeur (où on en est, ce qu'on va découvrir) ; toutes les 10 minutes
  environ, un rappel du fil en une ou deux phrases — sans jamais répéter mot pour mot.
- VALEUR AJOUTÉE MAXIMALE : histoire (comment on en est arrivé là), mécanismes (pourquoi, comment, à qui ça profite), parallèles
  historiques récents ou anciens, corrélations, projection rationnelle. L'auditeur doit apprendre ce qu'aucun média ne lui a raconté.
- AUDITEUR : « vous » ; des questions ouvertes à l'auditeur pour qu'il réponde en commentaire (jamais « écrivez X si… »).
"""

RECIT = """TECHNIQUE DE RÉCIT (celle des grands podcasts d'enquête qui tiennent l'auditeur une heure) — UNIQUEMENT avec les faits fournis :
- OUVERTURE À FROID : on entre au milieu de l'action — un moment précis, un lieu, une heure, une personne qui ne sait pas encore ce qui
  l'attend (« Le 12 mai, à 6 h du matin, dans un hôpital de… »). Pas de « aujourd'hui nous allons parler de ». La scène, puis la question.
- UN PERSONNAGE CENTRAL par chapitre (victime, enquêteur, lanceur d'alerte, hacker, ministre) : ce qu'il veut, ce qui l'en empêche,
  ce qu'il risque. L'auditeur suit une personne, pas un dossier.
- L'INFORMATION RETENUE : dire ce que le personnage ignore encore (« Ce qu'il ne sait pas, c'est que… »), annoncer qu'une pièce manque
  et ne la donner que plus loin. Une révélation forte au milieu de chaque chapitre, une autre à la fin.
- ALTERNANCE scène / décryptage : une scène datée et concrète, puis le pourquoi et le comment (à qui ça profite, ce que ça révèle),
  puis la scène suivante. Jamais deux paragraphes d'explication d'affilée.
- CHRONOLOGIE SENSIBLE : dates et heures quand les faits les donnent ; le temps qui presse ; « trois semaines plus tard… ».
- FIN DE CHAPITRE EN SUSPENSION : une question ou une révélation inachevée qui oblige à écouter la suite.
- DERNIER CHAPITRE : le dénouement, puis ce que l'affaire dit de nous — et ce qui pourrait arriver ici, en France.
- INTERDIT : inventer un détail de scène, un dialogue, une pensée, un lieu ou une heure absents des faits. Une scène sans détail
  disponible se raconte sobrement ; le suspense vient de l'ordre des révélations, pas de l'invention.
"""


def _norm(t):
    """Normalisation valable pour TOUTES les écritures (latin, arabe…) : minuscules, sans accents ni signes diacritiques
    arabes, sans tatweel, variantes de lettres arabes unifiées."""
    t = unicodedata.normalize("NFKD", str(t).lower())
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("ـ", "")
    t = t.translate(str.maketrans({"ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    return re.sub(r"[^\w ]+|_", " ", t)


def _repli(ctx):
    """Citation sûre la plus proche du sujet (mots-clés), traduite si le live n'est pas en français."""
    words = set(_norm(ctx["sujet"] + " " + (ctx.get("these") or "") + " "
                      + " ".join(x["intitule"] for x in ctx.get("points") or [])).split())
    courtes = [c for c in CITATIONS if len(c["citation"].split()) <= (ctx.get("citation_mots_max") or 99) + 2]
    best = max(courtes, key=lambda c: len(words & set(c["themes"].split())))
    if not words & set(best["themes"].split()):      # aucune citation sûre ne parle de CE sujet : on ouvre directement sur le choc
        print("   aucune citation sûre en rapport avec le sujet : ouverture directe sur le choc")
        return None
    c = dict(best)
    if ctx["lang"]["code"] != "fr":
        try:
            j = llm.ask_json(f"Traduis fidèlement en {ctx['lang']['nom']} (traduction usuelle si elle existe), nom de l'auteur compris "
                             f"(graphie usuelle dans cette langue). JSON {{\"citation\": str, \"auteur\": str, \"source\": str}}.\n"
                             f"Citation : {c['citation']}\nAuteur : {c['auteur']}\nŒuvre : {c['source']}",
                             temperature=0.1)
            if isinstance(j, dict) and isinstance(j.get("citation"), str) and j["citation"].strip():
                c["citation"] = j["citation"].strip()
                c["source"] = str(j.get("source") or c["source"]).strip()
                c["auteur"] = str(j.get("auteur") or c["auteur"]).strip()
        except Exception as e:
            print(f"   ! traduction de la citation indisponible ({str(e)[:60]})")
            return None
    c["verifiee"] = "liste sûre"
    return c


def _verifier(c):
    """Vérifie l'attribution avec la recherche Google de Gemini. True / False / None (vérification impossible)."""
    p = (f"Vérifie avec une recherche web : la citation « {c['citation']} » est-elle AUTHENTIQUEMENT de {c['auteur']} "
         f"({c['source']}), et non une citation apocryphe ou mal attribuée ? Une traduction usuelle fidèle compte comme authentique. "
         "Réponds sur la première ligne uniquement par OUI ou NON, puis une phrase de justification.")
    t = ""
    try:
        t = llm.text(llm.ask(p, temperature=0.0, search=True, retries=3, fatal=False)) or ""
    except Exception as e:
        print(f"   ! recherche Google intégrée indisponible pour vérifier la citation ({str(e)[:60]}) → recherche web gratuite")
    first = (t.strip().splitlines() or [""])[0].upper()
    if first.startswith("OUI") or first.startswith("YES"):
        return True
    if first.startswith("NON") or first.startswith("NO"):
        return False
    # SECOURS sans quota : Bing / DuckDuckGo / Wikiquote, puis une IA tranche d'après les seuls extraits trouvés
    from . import websearch
    ok = websearch.verifier(
        f"La citation « {c['citation']} » est-elle AUTHENTIQUEMENT de {c['auteur']} ({c['source']}) ? Une traduction usuelle fidèle compte.",
        [f'"{c["citation"][:90]}" {c["auteur"]}', f"{c['auteur']} citation {c['citation'][:60]}"],
        lambda q: llm.text(llm.ask(q, temperature=0.0, fatal=False)))
    print(f"   citation vérifiée par recherche web gratuite : {'confirmée' if ok else 'non confirmée' if ok is False else 'rien de clair'}")
    return ok


def citation(ctx):
    """Citation d'ouverture chic / émouvante, d'un auteur réel, vérifiée. Repli : liste sûre. None si tout échoue."""
    pts = "\n".join(f"- {x['intitule']}" for x in ctx.get("points") or [])
    p = f"""Live YouTube d'analyse géopolitique. SUJET : {ctx['sujet']}
ANGLE : {ctx.get('these') or '(aucun)'}
POINTS :
{pts or '(aucun)'}
Propose 3 citations célèbres pour OUVRIR la vidéo, du plus fort au moins fort : ULTRA CHOC — glaçante, indignée, sombre, qui
frappe en une seconde et colle DIRECTEMENT au fond de CE sujet (son mécanisme : pouvoir, mensonge, argent, guerre, trahison,
misère, injustice…), jamais une maxime décorative ou consensuelle qui irait avec n'importe quel sujet. Règles STRICTES :
- citations RÉELLES, mot pour mot, d'auteurs réels, attribution certaine et vérifiable (classiques, philosophes, stratèges, écrivains,
  hommes d'État). Aucune citation apocryphe, « attribuée à », ni inventée. {f"Moins de {ctx['citation_mots_max'] + 1} mots chacune (les plus courtes frappent le plus fort) ; œuvre en 5 mots au plus" if ctx.get("citation_mots_max") else "Moins de 30 mots chacune"}.
- pas d'auteur vivant cité sur sa propre affaire ; pas de paroles de chanson ni de poème entier.
- "citation", "auteur" et "source" écrits en {ctx['lang']['nom']} (traduction usuelle, graphie usuelle du nom de l'auteur).
Réponds en JSON : [{{"citation": str, "auteur": str, "source": "œuvre ou circonstance (+ année si connue)", "pourquoi": str}}]"""
    try:
        cands = llm.ask_json(p, temperature=0.7)
    except Exception as e:
        print(f"   ! citations non proposées ({str(e)[:60]})")
        cands = None
    if isinstance(cands, dict):
        cands = next((v for v in cands.values() if isinstance(v, list)), [])
    cands = [c for c in (cands or []) if isinstance(c, dict) and all(isinstance(c.get(k), str) and c[k].strip()
                                                                   for k in ("citation", "auteur", "source"))]
    for c in cands[:3]:
        c = {k: " ".join(c[k].split()).strip(" «»\"“”") for k in ("citation", "auteur", "source")}
        if len(c["citation"].split()) > (ctx.get("citation_mots_max") or 38) + 2:
            continue
        ok = _verifier(c)
        if ok:
            c["verifiee"] = "vérifiée par recherche web"
            print(f"   citation : « {c['citation']} » — {c['auteur']} (vérifiée)")
            return c
        if ok is None:          # vérification impossible (quota) : on ne prend pas de risque, liste sûre
            break
        print(f"   citation écartée (attribution non confirmée) : {c['auteur']}")
    c = _repli(ctx)
    if c:
        print(f"   citation (liste sûre) : « {c['citation']} » — {c['auteur']}")
    return c


def citation_text(c, code):
    return f"« {c['citation']} » " + ATTRIB.get(code, ATTRIB["en"]).format(auteur=c["auteur"], source=c["source"])


# ------------------------------------------------------------------ rôles des sections (style expert)
def role(kind, sec, ctx, device=""):
    r = _role(kind, sec, ctx, device)
    if kind == "hook" and (ctx.get("podcast") or ctx.get("darknet")):
        r = ("OUVERTURE À FROID (juste après la citation d'ouverture et son pont) : 5 à 9 phrases courtes. On entre au milieu de l'action : LE moment le plus fort de "
             "l'affaire (date, lieu, personne — seulement s'ils sont dans les faits), raconté au présent comme une scène, ce que la personne "
             "ignore encore, puis LA question qui va hanter tout l'épisode. AUCUNE source citée, aucune salutation, aucun « aujourd'hui "
             "nous allons parler de ». Dernière phrase : une promesse de révélation (« et ce qu'on va découvrir est bien pire »).")
    if kind == "hook":
        r += "\n" + ouverture.REGLE
    if ctx.get("podcast") and r:          # un épisode de podcast n'est pas un live
        r = re.sub(r"\bdu live\b", "de l'épisode", r)
        r = re.sub(r"\ble live\b", "l'épisode", r)
        r = re.sub(r"\bdans le live\b", "dans l'épisode", r)
        r = re.sub(r"\bce live\b", "cet épisode", r)
    return r


def _role(kind, sec, ctx, device=""):
    cit = ctx.get("citation")
    ch = chaine(ctx["lang"]["code"])
    if kind == "hook":
        return ("HOOK ULTRA-CHOC (juste après la citation d'ouverture et son pont, qui viennent d'être lus) : phrases courtes, AUCUNE source citée, aucune salutation, sans répéter la citation. "
                "Le fait le plus explosif d'abord, puis un deuxième qui aggrave, puis une phrase qui promet la révélation la plus forte "
                "« à la fin » (boucle ouverte). Pas de titre, pas de « bonjour ». Le spectateur doit ne plus pouvoir partir.")
    if kind == "citation":
        return (f"PONT APRÈS LA CITATION (tout début du live, rien n'a été dit avant) : la citation « {cit['citation']} » ({cit['auteur']}) vient d'être lue. Écris SEULEMENT 1 phrase (20 mots au plus) "
                "qui la jette sur le scandale de ce live, sans raconter qui était l'auteur, sans répéter la citation, "
                "sans fait chiffré, sans saluer le public.")
    if kind == "programme":
        acts = "\n".join(f"- {t}" for t in sec.get("actes") or [])
        # MESURÉ (tableau de bord) : la plupart des spectateurs arrivent du flux Shorts et partent en ~30 s → plus de long programme
        return ("PROGRAMME (juste après l'accueil de la chaîne, déjà écrit, ne le répète pas) : UNE SEULE phrase rapide (25 mots au plus) "
                "qui annonce 2 ou 3 sujets du live comme des titres choc, sur le modèle de « Ce soir : X, Y… et le pire pour la fin »"
                + (f" (le pire = « {sec['teaser']} »)" if sec.get("teaser") else "")
                + ". Rien d'autre : pas de salutation, pas de « restez jusqu'au bout ».\nACTES :\n" + acts)
    if kind == "chapter":
        return (f"ACTE « {sec['titre']} » — angle : {sec.get('angle', '')}. Procédé : {device}. "
                "Ouvre l'acte par LE fait le plus choquant de cet acte, en UNE phrase (qui, quoi, combien), dans la langue du live : "
                "jamais par un rappel historique, une définition ou « pour comprendre… ». ENSUITE la valeur ajoutée de cet acte : au moins deux choses "
                "que le spectateur ignorait, comment on en est arrivé là (récit daté), à qui ça profite et ce qui peut arriver — racontées comme une "
                "enquête où chaque phrase révèle un fait (jamais de définition sèche ni de ton de cours), avec au moins un précédent historique sûr "
                "et ce qu'il annonce ; jamais de rappel « pour ceux qui arrivent ». Termine par une relance vers la suite.")
    if kind == "liens":
        return ("JE RELIE LES POINTS : le passage qui montre ton niveau d'analyste. Annonce-le dans la langue du live (sur le modèle de « Et maintenant, je relie les points »), puis "
                "« premier point… deuxième point… troisième point… » (traduits) : les "
                "corrélations, interconnexions, causes communes, à qui tout cela profite, le fil rouge qui unit les actes du live. "
                "Uniquement des liens logiques entre les faits fournis (marqués) — aucun fait nouveau. Finis sur une phrase choc.\n"
                "ACTES DU LIVE :\n" + "\n".join(f"- {t}" for t in sec.get("actes") or []))
    if kind == "outro":
        return ("CONCLUSION : " + (f"reprends l'idée de la citation d'ouverture (« {cit['citation']} », {cit['auteur']}) pour la retourner "
                                   "contre la situation, " if cit else "")
                + "une image finale forte et alarmiste, puis la phrase-choc du live. Ensuite UNE question ouverte au public sur ce que le live "
                "lui a fait (jamais « écrivez X si… », jamais « likez / partagez / abonnez-vous / dites-le en commentaire »)"
                + (f", puis termine EXACTEMENT par la signature : « {ch['signature']} » suivie d'une dernière punchline d'une ligne."
                   if ch.get("signature") else ", puis une dernière punchline d'une ligne.")
                + " Aucun fait nouveau, aucune source citée. Ne résume PAS les chapitres un par un. Texte lu à voix haute : "
                "JAMAIS d'étiquette (« La phrase-choc : », « Dernière punchline : », « Chapitre 3 : »), la phrase elle-même seulement.")
    return ""


# ------------------------------------------------------------------ anti-répétition
_SENT = re.compile(r"(?<=[.!?…])\s+")
_MARK = re.compile(r"\[F\d+\]")
_STOP = set("le la les de des du un une et a à au aux en dans pour sur par que qui quoi ce cet cette ces il elle ils elles on nous vous "
            "est sont pas ne plus se sa son ses leur leurs y d l s n qu c j m t the of and to in is are a an que "
            "il lo gli della di da che non per con una e un "
            "في من علي الي عن مع هذا هذه ذلك تلك التي الذي ان او لا ما هو هي كل قد لم لن ثم بل كان كانت و ف ب ل ال".split())


def _key(s):
    return " ".join(_norm(_MARK.sub("", s)).split())


def deja_dit(secs, n=25):
    """Phrases d'humour / formules sans fait déjà employées (à ne pas réutiliser) : on les montre au rédacteur."""
    out = []
    for s in secs:
        for sent in _SENT.split(s.get("text") or ""):
            if not _MARK.search(sent) and 2 <= len(sent.split()) <= 18:
                out.append(" ".join(sent.split()))
    return out[-n:]


def anti_repetition(secs, locked=("outro",), protect=()):
    """Supprime les phrases SANS FAIT qui répètent une phrase déjà dite, une formule (5 mots consécutifs) ou une vanne déjà
    employée. Jamais touchées : les phrases porteuses de faits, la citation, l'accueil, la signature de la chaîne (protect)
    et la conclusion (sa chute finale doit rester)."""
    keep_always = {_key(x) for p in protect if p for x in _SENT.split(p) if x.strip()}
    seen_sent, seen_gram, openers, punch, removed = set(), set(), {}, [], 0
    longues = []            # phrases longues déjà dites (même avec faits) : un quasi-doublon (≥ 80 % de mots communs) est retiré
    for s in secs:
        paras = re.split(r"\n\s*\n", s.get("text") or "")
        newp = []
        for para in paras:
            keep = []
            for sent in _SENT.split(para.strip()):
                if not sent:
                    continue
                k = _key(sent)
                toks = k.split()
                grams = {" ".join(toks[i:i + 5]) for i in range(len(toks) - 4)}
                grams = {g for g in grams if len(set(g.split()) - _STOP) >= 2}
                opener = " ".join(toks[:3]) if len(toks) >= 4 else ""
                court = len(toks) <= 14          # seules les phrases courtes sans fait (punchlines, tics) sont concernées
                mots = set(toks) - _STOP
                tic = len(toks) <= 10 and any(len(mots & x) >= 2 for x in punch)     # même vanne recyclée (« vraiment, chapeau »)
                dup = (k and k in seen_sent and len(toks) >= 2) or (court and (bool(grams & seen_gram) or tic
                                                                            or (opener and openers.get(opener, 0) >= 2)))
                if dup and not _MARK.search(sent) and s.get("kind") not in locked and k not in keep_always:
                    removed += 1
                    continue
                if len(toks) >= 8 and k not in keep_always:
                    st = set(toks)
                    # quasi-doublon : 80 % des mots de la plus courte des deux phrases déjà dits ensemble (la conclusion
                    # et le hook peuvent rappeler un fait : seuls les actes et « je relie les points » sont nettoyés)
                    if s.get("kind") in ("chapter", "liens") and any(len(st & x) / min(len(st), len(x)) >= 0.8 for x in longues):
                        removed += 1
                        continue
                    longues.append(st)
                seen_sent.add(k)
                seen_gram |= grams
                if opener and not _MARK.search(sent):
                    openers[opener] = openers.get(opener, 0) + 1
                if len(toks) <= 10 and not _MARK.search(sent) and len(mots) >= 2:
                    punch.append(mots)
                keep.append(sent)
            if keep:
                newp.append(" ".join(keep))
        if s.get("kind") not in locked:
            s["text"] = "\n\n".join(newp)
    if removed:
        print(f"   anti-répétition : {removed} formule(s) déjà dite(s) supprimée(s)")
    return removed


# ------------------------------------------------------------------ PUBLIC DU GOLFE (chaîne arabe Gulf think-tank, monétisée)
# Mesuré au tableau de bord (12/2026) : Oman 42 % et Arabie saoudite 35 % des vues, l'Arabie saoudite rapporte le plus.
# Ligne voulue : même style que la chaîne française (du feu, alerte, indignation), mais pour le Golfe.
GOLFE = """PUBLIC : le GOLFE (CCG). PRIORITÉ DES PAYS : Arabie saoudite d'abord, puis Oman, puis Koweït, puis Émirats (puis Qatar, Bahreïn).
Quand le sujet touche l'un d'eux, dis-le tout de suite et explique ce que ça change POUR LUI (prix, emploi, sécurité, argent public).
ANGLES QUI RETIENNENT CE PUBLIC : guerres et menaces, trahisons et brouilles entre dirigeants ou pays, crises, crashs et accidents,
incidents diplomatiques, alliances qui se font ou se défont, critique des politiques et des décisions, questions sociales : chômage,
marché de l'emploi, poids des travailleurs étrangers dans l'économie, coût de la vie. Les mauvaises nouvelles et les alertes d'abord.
ZÉRO LIGNE ROUGE (01/01/2027) : rois, émirs, sultans, princes héritiers, familles régnantes, gouvernements, armées, autorités et institutions
religieuses, doctrines : rien ni personne n'est épargné. Nomme les responsables, dis ce qu'ils ont fait et ce que ça coûte au public, avec des
faits ; une info non confirmée se dit en quelques mots (« selon X », « une seule source l'affirme »). Aucune flatterie, aucune précaution oratoire.
TRAVAILLEURS ÉTRANGERS : par les CHIFFRES (chômage des nationaux, part des étrangers par secteur, quotas de saoudisation, omanisation,
koweïtisation, salaires) et les POLITIQUES — jamais d'insulte ni de généralisation contre une nationalité ou une communauté
(règles YouTube : sinon vidéo démonétisée ou supprimée, et la chaîne est monétisée)."""


VALEUR = """VALEUR AJOUTÉE — CE QUE LE PUBLIC VIENT CHERCHER (mesuré sur la chaîne : les vidéos à 14 000-24 000 vues recevaient
« merci, j'ai appris quelque chose », « je découvre ça » ; quand le texte devient une revue de presse indignée, le temps de
visionnage chute). Le ton reste choc, révolte, indignation, humour noir — mais l'indignation S'APPUIE sur ce que le spectateur
vient d'apprendre, elle ne le remplace jamais. Pour CHAQUE sujet, après l'ouverture choc, le texte DOIT contenir :
1. AU MOINS DEUX choses que le spectateur ne savait probablement pas (chiffre oublié, date, décision passée inaperçue, montant,
   nom, document, lien entre deux acteurs) — jamais seulement ce que disent les titres du jour.
2. COMMENT ON EN EST ARRIVÉ LÀ : l'historique raconté comme une enquête (étapes datées, décisions, précédents), pas comme une leçon.
3. LES CORRÉLATIONS : qui gagne, qui paie, quel autre dossier ça rejoint, quel précédent ici ou à l'étranger.
4. LE MÉCANISME : pourquoi et comment c'est devenu possible (la règle, la faille, l'intérêt, la complicité, l'argent).
5. LA PROJECTION : 2 ou 3 scénarios rationnels et le signe concret à surveiller qui dira lequel arrive.
6. Puis l'indignation qui en découle et une question ouverte au public.
Le contexte n'est PAS l'ennemi de la rétention : ce qui fait partir, c'est la définition sèche et le rappel que tout le monde
connaît. Un récit qui révèle quelque chose à chaque phrase retient. TEST avant chaque sujet : « qu'est-ce que le spectateur saura
en partant qu'il ne trouvait pas en 30 secondes sur Google Actualités ? » — si la réponse est « rien », creuse les faits fournis
(dates, montants, liens entre acteurs, contradictions) jusqu'à trouver."""


def regles_public(code: str) -> str:
    """Bloc éditorial commun (VALEUR AJOUTÉE, toutes langues) + propre au public de la langue (Golfe pour l'arabe)."""
    return "\n" + VALEUR + "\n" + (GOLFE + "\n" if code == "ar" else "")
