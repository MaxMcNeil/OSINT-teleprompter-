"""LES 90 PREMIÈRES SECONDES (01/01/2027) — règle de la chaîne, tous les textes de prompteur, toutes les langues.

MESURÉ sur « Hôpital public : le scandale du tri des malades » (n° 1 sur 10, 67 h de visionnage) : 40 % partent avant 0:30, les
deux tiers avant 1:35, puis la courbe est presque plate. Le fond plaît : tout se joue dans l'ouverture. Donc, avant 1:30 : des
faits, une promesse, et RIEN d'autre (ni bonjour, ni « bienvenue », ni sommaire, ni contexte).
Même fichier dans OSINT-teleprompter- (src/) et Video-transcriber ; équivalent Push-overlay : scripts/lib/ouverture.mjs.
Jamais bloquant : sans IA ou au moindre doute, le texte d'origine est gardé."""
from __future__ import annotations

import re

DUREE_S = 90
REGLE = """LES 90 PREMIÈRES SECONDES (règle PRIORITAIRE de la chaîne ; mesuré : deux spectateurs sur trois partent avant 1 min 30, ensuite
presque plus personne ne part) :
- TA PREMIÈRE PHRASE tient la promesse du titre et de la miniature : LE fait le plus dur, concret (qui, quoi, combien), tout de suite.
- AVANT 20 SECONDES, une promesse PRÉCISE de ce qui vient plus tard et qui est VRAIMENT dans ce texte (« et le pire, c'est ce que le
  ministère a répondu ») ; jamais une promesse vide (« restez jusqu'au bout ») ni une révélation qui n'arrivera pas.
- JUSQU'À 1 MIN 30 : un fait NOUVEAU toutes les 2 ou 3 phrases, chacun plus grave que le précédent. Qui parle, où, quand : glissé DANS le
  fait, en trois mots. Pas de fait nouveau disponible ? La conséquence concrète pour celui qui regarde. Jamais un fait inventé ou gonflé.
- INTERDIT avant 1 min 30 : bonjour, bienvenue, présenter la chaîne ou la vidéo, sommaire, « aujourd'hui je vais vous parler de »,
  « dans cette vidéo », « pour comprendre », « commençons par », une définition, un rappel historique, une explication de contexte."""

# phrases d'installation : le spectateur attend, donc il part
_INSTALLE = {
    "fr": r"\b(?:bonjour|bonsoir|bienvenue|salut à tous|chers? (?:amis|abonnés))\b|\baujourd'hui,? (?:je|on) (?:vais|va) (?:vous )?(?:parler|voir|revenir|commenter)|"
          r"\b(?:dans cette vidéo|dans ce live),? (?:je|on|vous|nous) (?:vais|va|allez|allons)\b|\b(?:je|on) (?:vais|va) (?:vous )?(?:présenter|parler de|commenter une vidéo)|"
          r"^pour (?:bien )?comprendre\b|\bil faut (?:d'abord )?(?:remonter|revenir)\b|^commençons\b|^avant de (?:commencer|continuer)\b|\bau programme\b|"
          r"^(?:petit )?rappel(?:ons|ez-vous)?\b|^(?:un peu de|remettons|d'abord,? (?:un peu de |le )?)(?: ?le | ?les )?(?:contexte|choses en contexte)|\bla route de ce soir\b",
    "ar": r"السلام عليكم|مرحبا|أهلا|صباح الخير|مساء الخير|في هذا (?:الفيديو|البث)|(?:اليوم|سوف|راح) (?:سنتحدث|نتكلم|أتكلم|أحدثكم|نتحدث)|لكي نفهم|لنبدأ|حتى نفهم|برنامج (?:اليوم|الليلة)",
    "en": r"\b(?:hello|hi everyone|good (?:evening|morning)|welcome)\b|\bin this video\b|\btoday (?:i|we)(?:'re|'m| are| am|'ll| will) (?:going to |gonna )?(?:talk|look)|^to understand\b|^let's (?:start|begin)\b",
    "it": r"\b(?:buongiorno|buonasera|benvenut\w+|ciao a tutti)\b|\bin questo video\b|\boggi (?:vi )?(?:parl\w+|vedremo)|^per capire\b|^(?:cominciamo|partiamo)\b",
    "es": r"\b(?:hola a todos|buenos días|buenas (?:tardes|noches)|bienvenid\w+)\b|\ben este v[ií]deo\b|\bhoy (?:les |os |vamos a )?habl\w+|^para entender\b|^(?:empecemos|comencemos)\b",
    "de": r"\b(?:hallo zusammen|guten (?:tag|abend|morgen)|willkommen)\b|\bin diesem video\b|\bheute (?:sprechen|reden) wir\b|^um das zu verstehen\b|^fangen wir an\b",
}
_PROMESSE = {
    "fr": r"\bpire\b|à la fin|tout à l'heure|dans (?:un instant|quelques (?:minutes|secondes))|vous allez (?:voir|entendre|comprendre|découvrir|tomber)|attendez|gardez (?:ça|bien|ce)|"
          r"pas (?:encore )?(?:fini|tout)\b|plus loin|\bla suite\b|ce (?:que|qu')[^.!?]{3,60}(?:arrive|vient)|et là,? vous|c'est (?:que )?le début|le plus grave",
    "ar": r"الأسوأ|الأخطر|في النهاية|بعد قليل|بعد شوي|سترون|ستسمعون|راح (?:تسمع|تشوف)|انتظروا|استنوا|ليس كل شيء|مو كل شي|لم ينته|ما خلص|تذكروا|احفظوا|هذه (?:فقط |مجرد )?البداية|والقادم",
    "en": r"\bworse\b|\bworst\b|at the end|in a (?:moment|minute|few)|you'll (?:see|hear)|wait\b|keep that|not (?:all|over)|just the (?:start|beginning)|coming up",
    "it": r"\bpeggio\b|\bpeggiore\b|alla fine|tra (?:poco|un attimo)|(?:vedrete|sentirete|capirete)|aspettate|tenete|non è (?:finita|tutto)|solo l'inizio",
    "es": r"\bpeor\b|al final|en un (?:momento|minuto)|(?:van a|vais a) (?:ver|oír|escuchar)|esperen|esperad|no (?:es todo|termina)|solo el (?:principio|comienzo)",
    "de": r"\bschlimm(?:er|ste)|am ende|gleich (?:hören|sehen)|sie werden|warten sie|nicht (?:alles|vorbei)|erst der anfang",
}
# aveu de prudence : indispensable, mais pas dans les 20 premières secondes (il se dit plus loin, une fois)
_AVEU = re.compile(r"aucun moyen de (?:le |la |les )?v[ée]rifier|(?:peux|peut|pu) pas (?:le |la |les )?v[ée]rifier|no way (?:of|to) verif|non posso verificar|nessun modo di verificar|"
                   r"(?:لا|ما) (?:أستطيع|أقدر|يمكنني|أملك|عندي)[^.!?؟]{0,25}(?:التحقق|أتحقق|أتأكد|التأكد)", re.I)
_ATTRIB = re.compile(r"\b(?:selon|d'après|d’après|affirme\w*|raconte\w*|according to|secondo|según|laut)\b|حسب|بحسب|وفق|يقول|على ذمة", re.I)
# ce qui rend une phrase concrète (langues latines) : un chiffre, un nombre, une parole citée, un nom propre hors début de phrase
_NOMBRE = re.compile(r"\d|«|“|\b(?:deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|quinze|vingt|trente|quarante|cinquante|soixante|cents?|mille|millions?|milliards?|moitié|tiers|"
                     r"two|three|four|five|six|seven|eight|nine|ten|hundreds?|thousands?|billions?|half|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|cento|mila|milioni|miliardi|metà)\b", re.I)
_PROPRE = re.compile(r"(?<=[^\W\d_,;'’\-] )(?:[ldLD]['’])?[A-ZÉÈÀÎÔ][\w’'\-]{2,}|\b[A-Z]{2,}\b")
# les êtres humains et la mort frappent aussi sans chiffre (« une femme broie des cachets en cachette pour sauver son mari »)
_HUMAIN = re.compile(r"\b(?:femme|homme|enfant|bébé|mère|père|fille|fils|mari|famille|patient|malade|étudiant|retraité|ouvrier|soldat|otage|victime|mort|meurt|meurent|tué|crève|crever|"
                     r"woman|man|child|baby|mother|father|dead|die|died|killed|donna|uomo|bambin\w|madre|padre|mort[oiae]|uccis\w)e?s?\b", re.I)
# phrase qui s'appuie sur la précédente : elle ne peut pas ouvrir
_DEPEND = re.compile(r"\W*(?:et|mais|donc|or|pourtant|puis|ensuite|alors|ce|cet|cette|ces|cela|ça|c['’]est|il|elle|ils|elles|là|même|résultat|and|but|so|this|that|they|he|she|it|ma|e|quindi|questo|questa)\b", re.I)
_TOT = 50          # mots lus en 20 s
PROMESSE_MOTS = 85          # la promesse doit être tombée avant ~35 s
# promesse posée SANS IA, à partir d'un titre qui existe vraiment plus loin : {0} = ce titre
_PROMET = {"fr": "Et attendez la suite : {0}.", "ar": "وانتظروا ما سيأتي بعد قليل : {0}.", "en": "And wait for what comes next: {0}.",
           "it": "E aspettate il seguito: {0}.", "es": "Y esperen lo que viene: {0}.", "de": "Und warten Sie ab, was gleich kommt: {0}."}
_PHR = re.compile(r"(?<=[.!?…؟])\s+")
_CIT = re.compile(r"«[^»]*»|“[^”]*”")
_MARQ = re.compile(r"\[F\d+\]")


def _code(langue: str) -> str:
    return langue if langue in _INSTALLE else "fr"


def _norm(t: str) -> str:
    return t.replace("’", "'").strip()


def lu(prompteur: str) -> str:
    """Seulement ce qui est lu à voix haute (ni repères, ni « ne pas lire »)."""
    return "\n".join(x for x in str(prompteur).split("————————————")[0].split("\n")
                     if x.strip() and not x.lstrip().startswith(("▶", "#", "[", "🎬", "📄", "📼", "⚠", "WAR ROOM")))


def tete(texte: str, wpm: float = 150, secondes: float = DUREE_S) -> str:
    return " ".join(texte.split()[:max(20, int(wpm * secondes / 60))])


def debut_vague(texte: str, langue: str) -> bool:
    """Les ~45 premiers mots ne contiennent ni chiffre, ni nom, ni parole, ni personne : rien à quoi s'accrocher (langues latines ; en arabe, l'IA juge)."""
    c, out, n = _code(langue), [], 0
    if c in ("ar", "de"):
        return False
    for ph in _PHR.split(" ".join(_MARQ.sub("", str(texte or "")).split())):
        if re.match(r"\s*[«“\"]", ph) or (not out and re.match(r"(?:C'est|C’est|Así|It's|È)\b", ph) and len(ph.split()) < 25):
            continue                                       # citation célèbre et son auteur : ils ne comptent pas comme un fait du sujet
        out.append(ph)
        n += len(ph.split())
        if n >= 45:
            break
    t = " ".join(out)
    return len(t.split()) >= 12 and not (_NOMBRE.search(t) or _PROPRE.search(t) or _HUMAIN.search(t))


def defauts(texte: str, langue: str, wpm: float = 150, promesse: bool = True) -> list:
    """Ce qui fait partir le public dans les 90 premières secondes. [] = ouverture conforme."""
    c, t = _code(langue), _norm(tete(_MARQ.sub("", texte or ""), wpm))
    if len(t.split()) < 20:
        return []
    ko = []
    for ph in _PHR.split(_CIT.sub("«»", t)):
        m = re.search(_INSTALLE[c], ph.strip(" «»\"—-"), re.I)
        if m:
            ko.append(f"phrase d'installation avant 1 min 30 (« {' '.join(ph.split()[:9])}… »)")
    if debut_vague(t, c):
        ko.append("aucun fait concret dans les 20 premières secondes (ni chiffre, ni nom, ni personne)")
    if _AVEU.search(" ".join(t.split()[:_TOT])):
        ko.append("l'aveu « aucun moyen de vérifier » tombe dans les 20 premières secondes")
    if promesse and not re.search(_PROMESSE[c], t, re.I):
        ko.append("aucune promesse précise de ce qui vient plus tard")
    elif promesse and len(t.split()) > PROMESSE_MOTS + 40 and not re.search(_PROMESSE[c], " ".join(t.split()[:PROMESSE_MOTS]), re.I):
        ko.append("la promesse arrive trop tard (après 35 secondes)")
    return ko


def promettre(texte: str, langue: str, titres: list) -> str:
    """Filet sans IA : si aucune promesse ne tombe avant 35 s, en pose une, tirée d'un titre qui vient VRAIMENT plus loin. Jamais un fait inventé."""
    c = _code(langue)
    mots = str(texte or "").split()
    if len(mots) < 8 or re.search(_PROMESSE[c], _norm(" ".join(mots[:PROMESSE_MOTS])), re.I):
        return texte
    deja = _norm(str(texte)).lower()
    titre = next((t for t in (re.sub(r"^(?:chapitre|chapter|الفصل)\s*\d+\s*[:.\-–—]\s*", "", " ".join(str(x or "").split()), flags=re.I).strip(" .…!?:;«»\"") for x in titres or [])
                  if 2 <= len(t.split()) <= 16 and _norm(t).lower() not in deja), "")
    if not titre:
        return texte
    phrase = _PROMET[c].format(titre)
    # posée à la fin d'une phrase, avant ~18 s, jamais avant la fin de la 1re phrase (le choc), jamais au milieu d'une citation
    morceaux, n, ou = re.split(r"(?<=[.!?…؟»])(\s+)", str(texte)), 0, 0
    for k in range(0, len(morceaux), 2):
        n += len(morceaux[k].split())
        avant = "".join(morceaux[:k + 1])
        if avant.count("«") == avant.count("»") and re.search(r"[.!?…؟]\W*$", avant) and (not ou or n <= _TOT):
            ou = k + 1
        if n > _TOT and ou:
            break
    if not ou:
        return str(texte).rstrip() + " " + phrase
    avant, apres = "".join(morceaux[:ou]).rstrip(), "".join(morceaux[ou:])
    return f"{avant} {phrase}{apres}"


def sans_installation(texte: str, langue: str) -> str:
    """Filet sans IA : retire les phrases d'installation, sans jamais vider le texte."""
    c = _code(langue)
    sortie = []
    for para in str(texte or "").split("\n"):
        g = [p for p in _PHR.split(para) if not re.search(_INSTALLE[c], _norm(_CIT.sub("«»", p)).strip(" «»\"—-"), re.I)]
        sortie.append(" ".join(g))
    r = re.sub(r"\n{3,}", "\n\n", "\n".join(sortie)).strip()
    return r if len(r.split()) >= max(8, 0.5 * len(str(texte or "").split())) else texte


def corriger(textes: dict, code: str, nom_langue: str, demander_json, wpm: float = 150, suite: str = "", titres: list | None = None, tours: int = 3) -> tuple:
    """textes = morceaux lus à la suite (ex. hook, intro). UNE OUVERTURE FAIBLE N'EST JAMAIS LIVRÉE (02/01/2027) : réécrite jusqu'à 3 fois, chaque
    essai recontrôlé (même longueur, aucun fait perdu, aucun chiffre ajouté) et gardé seulement s'il est meilleur ; puis un filet sans IA :
    phrases d'installation retirées, promesse tirée d'un des `titres` qui viennent plus loin. Aucun appel à l'IA si l'ouverture est déjà bonne.
    Renvoie (textes, défauts restants)."""
    colle = lambda x: "\n".join(str(x.get(k) or "") for k in textes)   # noqa: E731
    ko = defauts(colle(textes), code, wpm)
    if not ko:
        return textes, []
    chiffres = lambda t: set(re.findall(r"\d+", _MARQ.sub("", t)))     # noqa: E731
    refus = ""
    for essai in range(max(0, tours) if demander_json else 0):
        print(f"   ⏱ 90 premières secondes à reprendre (essai {essai + 1}) : " + " · ".join(ko))
        try:
            j = demander_json(f"""{REGLE}

Voici le début d'un texte lu à voix haute, en {nom_langue}. Défauts à corriger : {' ; '.join(ko)}.
Réécris chaque morceau en {nom_langue} pour respecter la règle, en gardant : les mêmes faits, les attributions (« selon… »), les réserves (« je
n'ai aucun moyen de le vérifier », mais PAS dans les 50 premiers mots), les marqueurs comme [F12], le ton indigné et parlé, et la même longueur
(±15 %). N'ajoute AUCUN fait, AUCUN chiffre.
La promesse s'appuie uniquement sur ce qui vient vraiment ensuite : {str(suite or '(rien de fourni : promets seulement un fait déjà annoncé dans le texte)')[:1500]}
{('Ta proposition précédente a été refusée : ' + refus + '.') if refus else ''}
Textes : {__import__('json').dumps(textes, ensure_ascii=False)}
Réponds UNIQUEMENT en JSON avec les mêmes clés.""", temperature=0.4)
        except Exception as e:  # noqa: BLE001 - jamais bloquant, sauf crédit IA épuisé (la règle : le dire, pas un résultat moyen)
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! réécriture de l'ouverture impossible ({str(e)[:60]}) → filet sans IA")
            break
        if not (isinstance(j, dict) and all(isinstance(j.get(k), str) and j[k].strip() for k in textes if str(textes[k] or "").strip())):
            refus = "réponse incomplète"
            continue
        n = {k: j.get(k) or "" for k in textes}
        a, b = colle(textes), colle(n)
        kn = defauts(b, code, wpm)
        plus = chiffres(b) - chiffres(a) - chiffres(str(suite))
        if not 0.65 <= len(b.split()) / max(1, len(a.split())) <= 1.35:
            refus = f"{len(b.split())} mots au lieu d'environ {len(a.split())}"
        elif plus:
            refus = "chiffre ajouté : " + ", ".join(sorted(plus))
        elif set(_MARQ.findall(b)) != set(_MARQ.findall(a)):
            refus = "marqueurs [F…] perdus ou ajoutés"
        elif _AVEU.search(a) and not _AVEU.search(b):
            refus = "l'aveu « aucun moyen de vérifier » a disparu : garde-le, plus loin dans le texte"
        elif len(kn) >= len(ko):
            refus = "défauts encore là : " + " ; ".join(kn)
        else:
            textes, ko, refus = n, kn, ""
            print("   ⏱ ouverture réécrite")
            if not ko:
                break
    # filet sans IA : ce qui reste est réparé à coup sûr
    textes = {k: sans_installation(v, code) for k, v in textes.items()}
    if debut_vague(colle(textes), code):                     # début creux : la 1re phrase concrète du même texte passe devant
        for k in textes:
            ph = [p for p in _PHR.split(str(textes[k] or "").strip()) if p]
            fort = next((p for p in ph if 6 <= len(p.split()) <= 35 and p.count("«") == p.count("»") and not _DEPEND.match(p)
                         and (_NOMBRE.search(p) or _PROPRE.search(p) or _HUMAIN.search(p))), None)
            if fort:
                ph.remove(fort)
                textes[k] = " ".join(ph)
                un = next(iter(textes))
                textes[un] = (fort + " " + str(textes[un] or "")).strip()
                print("   ⏱ la phrase la plus concrète passe en premier")
                break
    if defauts(colle(textes), code, wpm):
        for k in textes:
            neuf = promettre(textes[k], code, titres or [])
            if neuf != textes[k]:
                textes[k] = neuf
                print("   ⏱ promesse posée d'après ce qui vient vraiment plus loin")
                break
            if len(str(textes[k] or "").split()) >= 8:
                break
    return textes, defauts(colle(textes), code, wpm)


def choc_puis_citation(hook: str, citation: str) -> list:
    """Le FAIT d'abord, la citation célèbre juste après (02/01/2027 : Kafka ou Machiavel en 1re phrase mangeaient les secondes les plus chères).
    Renvoie les paragraphes dans l'ordre de lecture. La 1re phrase dure au plus ~28 mots ; trop courte (« C'est un scandale. ») : la 2e vient avec."""
    hook, citation = str(hook or "").strip(), str(citation or "").strip()
    if not hook or not citation:
        return [x for x in (citation, hook) if x]
    ph = [p for p in _PHR.split(" ".join(hook.split())) if p]
    k = 1
    while k < len(ph) and (len(" ".join(ph[:k]).split()) < 8 or " ".join(ph[:k]).count("«") != " ".join(ph[:k]).count("»")):
        k += 1
    # l'attribution (« selon cette vidéo… ») part AVEC le fait, jamais de l'autre côté de la citation
    if k < len(ph) and not _ATTRIB.search(" ".join(ph[:k])) and _ATTRIB.search(ph[k]) and len(" ".join(ph[:k + 1]).split()) <= 40:
        k += 1
    return [x for x in (" ".join(ph[:k]), citation, " ".join(ph[k:])) if x]


def est_promesse(phrase: str) -> bool:
    return any(re.search(r, _norm(str(phrase)), re.I) for r in _PROMESSE.values())


def titres_a_venir(blocs: list) -> list:
    """Titres des passages qui viennent APRÈS les 90 premières secondes, le dernier d'abord (sinon le dernier passage)."""
    t = [str(b.get("titre") or "").strip() for b in blocs or [] if isinstance(b, dict)]
    return [x for x in (t[3:][::-1] + t[1:3][::-1]) if x]


def commentaire(tx: dict, code: str, nom_langue: str, demander_json, wpm: float = 150) -> list:
    """Commentaire de vidéo ou de document : hook + intro contrôlés et réparés SUR PLACE. demander_json=None : réparation sans IA (après le calage
    du rythme). L'aveu « aucun moyen de vérifier » trop tôt passe au début de la 1re réaction : il reste dans le texte, toujours."""
    B = tx.get("blocs") or []
    if B and str(B[0].get("reaction") or "").strip() and not str(B[0]["reaction"]).lstrip().startswith("["):
        for k in ("hook", "intro"):
            ph = [p for p in _PHR.split(str(tx.get(k) or "").strip()) if p]
            aveux = [p for p in ph if _AVEU.search(p) and p.count("«") == p.count("»")]
            reste_ = [p for p in ph if p not in aveux]
            # jamais un hook vidé ; la phrase part seule : si elle porte aussi le fait, elle reste où elle est
            if aveux and (reste_ or k == "intro") and all(len(p.split()) <= 24 for p in aveux):
                tx[k] = " ".join(reste_)
                if not _AVEU.search(str(B[0]["reaction"])):
                    B[0]["reaction"] = aveux[0] + " " + str(B[0]["reaction"]).lstrip()
                print("   ⏱ « aucun moyen de vérifier » déplacé dans ta 1re réaction")
    neuf, _ = corriger({"hook": tx.get("hook") or "", "intro": tx.get("intro") or ""}, code, nom_langue, demander_json, wpm,
                       " / ".join(f"{b.get('titre') or ''} : {b.get('annonce') or ''}" for b in B), titres_a_venir(B), tours=3)
    tx.update(neuf)
    return defauts("\n".join([str(tx.get("hook") or ""), str(tx.get("intro") or "")]), code, wpm)


def rapport(prompteur: str, langue: str, wpm: float = 150) -> list:
    ko = defauts(lu(prompteur), langue, wpm)
    print("   ⏱ 90 PREMIÈRES SECONDES : " + ("conformes ✅" if not ko else " · ".join(ko)))
    return ko
