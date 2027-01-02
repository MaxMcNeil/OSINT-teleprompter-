"""📄 MODE « DOCUMENT À COMMENTER » (27/12/2026) : ton script pour commenter un PDF ou une photo (rapport, loi, article de
presse, courrier, étude, capture…) — même style, même qualité et mêmes règles que le commentaire d'une vidéo.

Étapes :
  1. le document est LU (src/document.py) : texte ligne par ligne + position de chaque ligne sur sa page ;
  2. l'IA choisit l'OUVERTURE CHOC (le passage le plus fort, 1 ou 2) et les PASSAGES à citer, dans l'ordre du document ;
     chaque passage est VÉRIFIÉ ici, sans IA : il existe mot pour mot dans le document (sinon écarté), et c'est le texte
     EXACT du document qui est gardé (jamais une reformulation de l'IA) ;
  3. document dans une autre langue que ton script : chaque citation est TRADUITE fidèlement (tu lis la traduction ; à
     l'écran, l'original surligné + la traduction en gros sous-titres) ;
  4. l'IA écrit ton hook, ton décor, pour chaque passage ton ANNONCE et ta RÉACTION, puis ton verdict ;
  5. RENVOIS : chaque fois que ton texte cite un élément précis du document (chiffre, article de loi, nom, date), le
     Montage montre CET élément du document à ce moment-là (cerclé, zoomé) — vérifié des deux côtés ;
  6. sorties : script_teleprompter.txt (citations encadrées « ▶ 📄 … ▶ ⏹ » à lire mot pour mot), script_annote.md,
     document.json (citations, renvois, pages, positions) + pages/ (images des pages utilisées) que le Montage utilise.
     Ton enregistrement part ensuite tout seul au montage, comme un commentaire de vidéo (rien à lancer)."""
from __future__ import annotations

import json
import os
import re
import shutil
import time

from . import commentaire as C
from . import config, document, hors_contexte, llm, oral, ouverture, rythme, structure, verif_commentaire

MOTS_MIN, MOTS_MAX = 10, 75          # une citation : assez longue pour avoir du sens, assez courte pour rester percutante
TETE_CITATION = {"fr": "▶ 📄 À LIRE MOT POUR MOT ⬇ (le document s'affiche en grand, surligné au fil de ta voix)",
                 "ar": "▶ 📄 اقرأ حرفيًا ⬇ (الوثيقة تظهر على الشاشة)",
                 "en": "▶ 📄 READ WORD FOR WORD ⬇ (the document fills the screen)",
                 "it": "▶ 📄 DA LEGGERE PAROLA PER PAROLA ⬇ (il documento appare a tutto schermo)"}
FIN_CITATION = {"fr": "▶ ⏹ fin de la citation", "ar": "▶ ⏹ نهاية الاقتباس", "en": "▶ ⏹ end of quote", "it": "▶ ⏹ fine della citazione"}
ATTRIB_DOC = {"fr": "Si ce que dit ce document est vrai, ", "en": "If what this document says is true, ",
              "it": "Se quello che dice questo documento è vero, ", "ar": "إذا كان ما تقوله هذه الوثيقة صحيحًا، "}


def _mots(t) -> int:
    return len(str(t or "").split())


# ------------------------------------------------------------------ choix des passages
def choisir(D: dict, lang: dict, n_voulu: int, these: str = "") -> dict:
    texte = document.texte_pages(D)
    prompt = f"""Voici un DOCUMENT (rapport, loi, article de presse, courrier, étude… — à toi de le dire), page par page.
Un commentateur YouTube va le commenter en vidéo, style indigné et analytique. Il LIRA lui-même les passages cités à l'écran.
1. "meta" : {{"type": "nature exacte du document (ex. rapport de la Cour des comptes, projet de loi, article du Monde, courrier
   administratif…)", "titre": "son titre tel qu'écrit", "source": "qui l'a publié / écrit (organisme, média, auteur) — chaîne vide
   si le document ne le dit pas", "date": "sa date si elle est écrite, sinon chaîne vide", "langue": "code ISO à 2 lettres",
   "officiel": true si c'est un document public d'une institution ou d'un média identifié, false si l'origine est incertaine}}
2. "sujet" : le sujet réel du document, en une phrase (en {lang['nom']}).
3. "ouvertures" : 1 ou 2 passages ULTRA CHOC (le plus fort d'abord) pour ouvrir la vidéo : un chiffre qui sidère, un aveu, une
   décision révoltante, une phrase qui glace — {MOTS_MIN} à 45 mots chacun.
4. "passages" : environ {n_voulu} passages FORTS à citer et commenter, dans l'ORDRE du document, sur le sujet (jamais une
   formule administrative creuse, un sommaire, un en-tête) ; {MOTS_MIN} à {MOTS_MAX} mots chacun ; chacun dit une chose
   différente ; pour chacun un "titre" de 3 à 7 mots en {lang['nom']} qui dit EXACTEMENT ce que dit le passage.
Les citations sont recopiées MOT POUR MOT dans la langue du document (aucune correction, aucune coupe au milieu, aucun « … »),
avec le numéro de leur page. Les ouvertures ne reprennent pas un passage.
{('Angle du commentateur : ' + these) if these else ''}
Réponds en JSON : {{"meta": {{...}}, "sujet": "...", "ouvertures": [{{"page": 1, "citation": "..."}}],
"passages": [{{"page": 3, "citation": "...", "titre": "..."}}]}}

DOCUMENT :
{texte}"""
    meilleur = None
    for essai in range(3):
        try:
            j = llm.ask_json(prompt, temperature=0.4 if essai == 0 else 0.2) or {}
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! choix des passages impossible ({str(e)[:90]})")
            continue
        if not isinstance(j, dict):
            continue
        res = _verifier(D, j)
        if not meilleur or len(res["passages"]) + len(res["ouvertures"]) > len(meilleur["passages"]) + len(meilleur["ouvertures"]):
            meilleur = res
        if len(res["passages"]) >= max(3, n_voulu * 0.6) and res["ouvertures"]:
            break
        print(f"   ! {len(res['passages'])} passage(s) retrouvé(s) mot pour mot sur ~{n_voulu} : nouvel essai")
    if not meilleur or not meilleur["passages"]:
        raise SystemExit("Aucun passage du document retrouvé mot pour mot (document illisible, ou IA indisponible).")
    if not meilleur["ouvertures"]:
        meilleur["ouvertures"] = [meilleur["passages"].pop(0)] if len(meilleur["passages"]) > 1 else [dict(meilleur["passages"][0])]
    return meilleur


def _verifier(D: dict, j: dict) -> dict:
    """Garde seulement les citations retrouvées MOT POUR MOT dans le document (texte EXACT du document gardé)."""
    def un(x, ouverture=False):
        if not isinstance(x, dict):
            return None
        cit = " ".join(str(x.get("citation") or "").split()).strip(" «»\"“”")
        try:
            pg = int(x.get("page") or 0) or None
        except (TypeError, ValueError):
            pg = None
        if not (MOTS_MIN - 2 <= _mots(cit) <= MOTS_MAX + 10):
            return None
        loc = document.localiser(D, cit, pg)
        if not loc:
            print(f"   citation écartée (introuvable mot pour mot dans le document) : « {cit[:70]}… »")
            return None
        return {"page": loc["page"], "citation": loc["texte"], "lignes": loc["lignes"], "score": loc["score"],
                "titre": " ".join(str(x.get("titre") or "").split())[:70]}
    ouv = [o for o in (un(x, True) for x in (j.get("ouvertures") or [])[:2]) if o]
    ps = [p for p in (un(x) for x in (j.get("passages") or [])) if p]
    vus, propres = set(), []
    for p in ouv + ps:                                   # jamais deux fois le même passage (ni chevauchement)
        cle = (p["page"], tuple(l["i"] for l in p["lignes"]))
        if any(p["page"] == v[0] and set(cle[1]) & set(v[1]) for v in vus):
            continue
        vus.add(cle)
        propres.append(p)
    ouv = [p for p in propres if p in ouv]
    ps = sorted([p for p in propres if p not in ouv], key=lambda p: (p["page"], p["lignes"][0]["i"]))
    meta = j.get("meta") if isinstance(j.get("meta"), dict) else {}
    return {"meta": meta, "sujet": str(j.get("sujet") or ""), "ouvertures": ouv, "passages": ps}


# ------------------------------------------------------------------ traduction des citations
def traduire(items: list, src: str, lang: dict) -> None:
    """Ajoute "lu" (le texte que tu lis) à chaque citation : la citation elle-même, ou sa traduction fidèle."""
    if not src or src == lang["code"]:
        for x in items:
            x["lu"] = x["citation"]
        return
    liste = "\n".join(f"[{k}] {x['citation']}" for k, x in enumerate(items))
    j = {}
    for essai in range(2):
        try:
            j = llm.ask_json(f"""Traduis FIDÈLEMENT chaque citation en {lang['nom']} (langue d'origine : {src}) : même sens, même force,
mêmes chiffres, aucun ajout ni coupe ; une langue claire qui se lit à voix haute{(' — en arabe : arabe simple et clair, compris partout' if lang['code'] == 'ar' else '')}.
{liste}
Réponds en JSON : {{"traductions": [{{"k": 0, "t": "..."}}]}}""", temperature=0.1) or {}
            break
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! traduction des citations : {str(e)[:80]}")
    tr = {}
    for x in (j.get("traductions") or []) if isinstance(j, dict) else []:
        try:
            tr[int(x.get("k"))] = " ".join(str(x.get("t") or "").split())
        except (TypeError, ValueError, AttributeError):
            pass
    for k, x in enumerate(items):
        x["lu"] = tr.get(k) or ""
        if not x["lu"]:
            raise SystemExit("Traduction des citations incomplète : relance le prompteur (rien d'approximatif n'est écrit).")


# ------------------------------------------------------------------ écriture
def ecrire(lang: dict, style: str, these: str, R: dict, mots_cible: int, wpm: float, citation_mots: int, texte_doc: str) -> dict:
    meta, ouv, ps = R["meta"], R["ouvertures"], R["passages"]
    nature = meta.get("type") or "ce document"
    src = (f"{nature} ({meta['source']})" if meta.get("source") else nature)
    officiel = bool(meta.get("officiel"))
    per = min(220, max(45, int(mots_cible * 0.8 / max(1, len(ps)))))
    liste = "\n".join(f"[{k + 1}] (p. {p['page']}) « {p['lu'][:600]} »" for k, p in enumerate(ps))
    prot = (f"""PROTECTION (obligatoire, sans tiédir le ton) : tout ce qui vient du document est ATTRIBUÉ (« selon {src} », « ce
{nature} écrit noir sur blanc… », « d'après ce document… ») ; le document est public et identifié : ses chiffres se citent comme
les siens, pas comme les tiens. Ton analyse, tes hypothèses et le pire scénario sont présentés comme TON analyse (« mon analyse,
et c'est une analyse… »), jamais comme un fait du document."""
            if officiel else
            """PROTECTION (obligatoire, sans tiédir le ton) : l'origine de ce document n'est pas certaine : la réaction du passage 1 le dit UNE fois
clairement (« un document dont je ne peux pas garantir l'authenticité », formulé à ta façon) ; ensuite tout est ATTRIBUÉ (« selon
ce document », jamais répété comme un tic) ; une accusation contre une personne nommée PAS condamnée reste celle du document ; une personne
CONDAMNÉE est nommée pour ce qu'elle est. Ta colère vise le système ET les responsables, par leur nom.""")
    prompt = f"""Tu écris le texte de prompteur d'un commentateur YouTube qui COMMENTE UN DOCUMENT (langue : {lang['nom']}), dans le
style de sa chaîne : DU FEU — indignation, alerte, humour noir, ironie glaciale{(', satire mordante' if style == 'satirique' else ', regard d’expert qui démonte')} ;
LANGAGE COURANT : les mots de tous les jours, comme quelqu'un qui raconte ça, en colère, à des gens chez lui — jamais le phrasé d'un présentateur de JT ni d'un livre (« il convient de », « en effet », « par ailleurs », « en outre » interdits) ; en arabe : ARABE PARLÉ TRÈS SIMPLE (عربية محكية بسيطة), comme dans un podcast ou un talk-show, compris dans tout le monde arabe — ni arabe littéraire, ni dialecte régional marqué ; phrases courtes, tournures parlées ; INTERDIT : « إنّ » en tête de phrase, « لقد », « قد » + passé, « حيث إنّ », « ثمّة », « بيد أنّ », « وعليه », « تجدر الإشارة إلى », la langue d'un bulletin d'informations.
jamais un texte tiède qui répète la version officielle.{structure.regles_public(lang["code"])}
DOCUMENT COMMENTÉ : {nature} — « {meta.get('titre') or '?'} »{(', ' + meta['source']) if meta.get('source') else ''}{(', ' + meta['date']) if meta.get('date') else ''}.
SUJET : {R.get('sujet') or 'déduis-le du document'} — écris-le dans "sujet". Tout le script parle de CE sujet.
Le spectateur vient de te voir LIRE l'ouverture choc, tirée du document, affichée en grand : « {" » / « ".join(o['lu'][:300] for o in ouv)} ».
À l'écran, à chaque citation, le document s'affiche en grand et le passage est surligné pendant que tu le lis : tu peux dire
« regardez », « c'est écrit là, noir sur blanc », « lisez avec moi » — c'est vrai à l'image.
{prot}
N'invente aucun fait, aucun chiffre, aucune conséquence que le document ou un fait public avéré ne dit pas : « à qui ça profite »
devient une QUESTION, jamais une affirmation.
ORDRE DE LECTURE : la 1re phrase de ton hook est lue juste après l'ouverture ; une citation célèbre ultra choc vient après elle (ajoutée
automatiquement, n'en écris pas d'autre) ; puis le reste de ton hook. Donc la 1re phrase se comprend SEULE et porte LE fait le plus dur
(qui, quoi, combien, 25 mots au plus), et la 2e peut rebondir sur la citation.
TON DE LA CHAÎNE (toutes langues) : ultra noir, critique, anxiogène — un « black assessment » : ce que ce document révèle vraiment,
ce qu'il annonce, ce qu'il cache entre les lignes, le pire scénario PLAUSIBLE présenté comme une hypothèse. Le NON de la chaîne :
on refuse la version officielle confortable.
VALEUR AJOUTÉE (c'est elle qui fait garder les gens jusqu'au bout) : chaque réaction apporte au moins UNE chose que le spectateur
ne savait pas et qui n'est PAS dans le passage : le CONTEXTE (qui a écrit ça, pourquoi maintenant, quels intérêts), les CONNEXIONS
avec d'autres faits publics avérés, l'HISTOIRE datée qui y a mené, ce que veut dire ce jargon en vrai pour les gens, ce que
le document NE dit PAS. Jamais une paraphrase du document.
{('Angle du commentateur : ' + these) if these else ''}
REGISTRE : chaque réaction enchaîne ce qu'on vient de lire -> pourquoi c'est grave (contradiction, chiffre qui ne colle pas,
précédent, question qui dérange) -> une phrase finale qui claque (humour noir ou alarme), à l'oral, SANS étiquette. Un précédent
historique seulement s'il éclaire VRAIMENT ce sujet : n'importe quelle affaire RÉELLE, de tout pays et de toute époque, dont tu es CERTAIN (nom, date, issue) ;
les moins connues valent mieux que les mêmes toujours citées ; chaque rappel est vérifié ensuite. N'invente JAMAIS une affaire ; dans le doute, une question à la place. Zéro phrase neutre.
{ouverture.REGLE}
Écris :
- "hook" : 3 à 5 phrases COURTES, ultra-choc : ta réaction à chaud à l'ouverture, sur le SUJET, attribuée au document, et une
  promesse PRÉCISE de ce qui vient plus loin dans le document (sans le dévoiler) ; aucune salutation ;
- "intro" : 60 à 140 mots ; sa PREMIÈRE phrase est le fait le plus choquant du document (attribué) ; ENSUITE un fait nouveau par phrase,
  avec ce qu'est ce document (qui, quand) glissé dedans en quelques mots, et pourquoi le spectateur doit s'en soucier ; termine
  par une question ouverte au public ;
- pour CHAQUE passage numéroté ci-dessous, dans l'ordre :
  - "annonce" : 15 à 45 mots, à l'oral, qui préparent la citation (où c'est dans le document, ce qu'il faut guetter) et donnent
    envie de la lire ; NE cite PAS le passage ; n'écris JAMAIS « le premier passage / extrait » ni aucun numéro de passage ;
  - "reaction" : environ {per} mots juste après l'avoir lu : ouvre par ce qui choque, le contexte vient après en 2 phrases
    d'affilée au plus ; phrases d'oral, une idée par phrase, 20 mots au plus dans les premières phrases ; dans au moins une
    réaction sur deux, un précédent historique SÛR et ce qu'il apprend sur la suite ;
- "conclusion" : 80 à 140 mots, le verdict qui découle de tout ce qui précède, une dernière punchline, puis une question
  OUVERTE au public (jamais « écrivez X si… », jamais « likez / partagez / abonnez-vous / dans les commentaires »).
Un suicide que le document rapporte se dit sobrement, attribué ; jamais le moyen ni le détail, jamais d'humour dessus.
{hors_contexte.REGLE}
Réponds UNIQUEMENT en JSON : {{"sujet": "...", "hook": "...", "intro": "...", "blocs": [{{"n": 1, "annonce": "...", "reaction": "..."}}], "conclusion": "..."}}

PASSAGES (tels que tu les liras) :
{liste}

DOCUMENT (extrait, pour comprendre le sujet ; ne le cite pas au-delà des passages) :
{texte_doc[:6000]}"""
    cib = rythme.cibles(len(ps), wpm, citation_mots)      # ⏱ citations du document à 30 s, 1 min, 1 min 30 de ta parole
    prompt = rythme.adapter_consigne(prompt, cib)
    j = {}

    def normal(r):
        if isinstance(r, list):
            r = {"blocs": r}
        if not isinstance(r, dict):
            return {}
        r = {C._cle(k): v for k, v in r.items()}
        bl = r.get("blocs") or r.get("passages") or []
        if isinstance(bl, dict):
            bl = [dict(v, n=v.get("n") or k) if isinstance(v, dict) else v for k, v in bl.items()]
        r["blocs"] = [{C._cle(k): v for k, v in b.items()} for b in bl if isinstance(b, dict)]
        return r

    def bons(r):
        return sum(1 for b in (r.get("blocs") or []) if b.get("reaction") and b.get("annonce") and not C.NUMEROTE.search(str(b["annonce"])))
    for essai in range(3):
        r = normal(llm.ask_json(prompt, temperature=0.6 if essai == 0 else 0.4))
        if (bons(r), bool(r.get("intro"))) > (bons(j), bool(j.get("intro"))):
            j = r
        if bons(r) >= len(ps) and r.get("intro"):
            break
        print(f"   ! réponse incomplète ({bons(r)}/{len(ps)} blocs) : nouvel essai" if essai < 2 else "   ! blocs manquants : à improviser (marqués)")

    def _n(b):
        try:
            return int(b.get("n") or 0)
        except (TypeError, ValueError):
            return 0
    blocs = {_n(b): b for b in j.get("blocs") or []}
    clean = lambda t: C.LABELS.sub("", " ".join(str(t or "").split())).strip()  # noqa: E731
    ref = texte_doc

    def sur(t):
        return C._oral_fr(t) if lang["code"] == "fr" else t
    out = {"sujet": str(j.get("sujet") or R.get("sujet") or ""),
           "hook": sur(C.sansQuemande(clean(j.get("hook")))),
           "intro": sur(C.sansQuemande(clean(j.get("intro")))),
           "conclusion": sur(C.sansQuemande(clean(j.get("conclusion")))),
           "blocs": []}
    for k in range(len(ps)):
        b = blocs.get(k + 1) or {}
        ann = clean(b.get("annonce"))
        if C.NUMEROTE.search(ann):
            ann = ""
        out["blocs"].append({"annonce": ann or (ps[k].get("titre") or "") + ".",
                             "reaction": oral.finition_orale(oral.phrases_courtes(sur(clean(b.get("reaction"))))) or "[ ta réaction, librement ]"})
    if not officiel and not re.search(r"(?i)(authenticit|v[ée]rifi|garantir)", out["intro"]) and lang["code"] == "fr":
        r1 = out["blocs"][0]["reaction"]
        if not r1.startswith("[") and not re.search(r"(?i)(authenticit|v[ée]rifi|garantir)", r1):     # dite dans la réaction 1 : l'intro est trop courte
            ph_ = re.split(r"(?<=[.!?…])\s+", r1, maxsplit=1)
            out["blocs"][0]["reaction"] = " ".join([ph_[0], "Ce document, je peux pas garantir son authenticité."] + ph_[1:]).strip()
    # précédents de la liste sûre mal employés : vérifiés en un appel (comme le commentaire de vidéo)
    textes = {"hook": out["hook"], "intro": out["intro"], "conclusion": out["conclusion"],
              **{f"r{k}": b["reaction"] for k, b in enumerate(out["blocs"])}}
    npj = C.precedentsJustes(textes, out["sujet"] or str(meta.get("titre") or ""), ref)
    if npj:
        for k in ("hook", "intro", "conclusion"):
            out[k] = textes[k]
        for k, b in enumerate(out["blocs"]):
            b["reaction"] = textes[f"r{k}"]
        print(f"   {npj} rapprochement(s) avec une affaire passée retiré(s) : inexact ou hors sujet")
    if lang["code"] in ATTRIB_DOC and not officiel:     # accusation forte non attribuée → conditionnel « si ce document dit vrai »
        n = 0
        for k in ("hook", "intro", "conclusion"):
            out[k], m = _attribuer(out[k], lang["code"]); n += m
        for b in out["blocs"]:
            b["reaction"], m = _attribuer(b["reaction"], lang["code"]); n += m
        if n:
            print(f"   {n} accusation(s) forte(s) remise(s) au conditionnel (« si ce que dit ce document est vrai »)")
    return out


def _attribuer(t: str, code: str) -> tuple[str, int]:
    out, n = [], 0
    for ph in re.split(r"(?<=[.!?…])\s+", str(t or "")):
        if C._ACCUSE.search(ph) and not C._ATTRIB.search(ph) and not re.search(r"(?i)document|rapport|texte|papier|écrit", ph) \
                and not ph.lstrip().startswith(("«", '"', "[")):
            ph, n = ATTRIB_DOC[code] + ph[:1].lower() + ph[1:], n + 1
        out.append(ph)
    return " ".join(out), n


# ------------------------------------------------------------------ renvois : « quand je parle de X, X du document s'affiche »
def renvois(D: dict, tx: dict, R: dict, lang: dict) -> list:
    """Éléments précis du document que ton texte mentionne (chiffre, article, nom, date) : {"dit": mots exacts de ton script,
    "page", "extrait", "lignes"} — vérifiés dans ton script ET dans le document. Jamais sur une citation (déjà affichée)."""
    parle = "\n".join([tx["hook"], tx["intro"]] + [b["annonce"] + " " + b["reaction"] for b in tx["blocs"]] + [tx["conclusion"]])
    try:
        j = llm.ask_json(f"""Voici le texte d'un commentateur (en {lang['nom']}) et le document qu'il commente.
Repère les moments où le commentateur MENTIONNE un élément PRÉCIS et VISUEL du document — un chiffre, un montant, un pourcentage,
un article de loi, un nom, une date, une phrase-clé — qu'on peut montrer à l'écran à cet instant (6 à 14 moments, les plus forts,
répartis sur tout le texte ; jamais deux fois le même élément).
Pour chacun : "dit" = 2 à 8 mots COPIÉS EXACTEMENT du texte du commentateur (là où il en parle) ; "page" ; "extrait" = 2 à 20 mots
COPIÉS EXACTEMENT du document (dans sa langue), qui montrent cet élément.
Réponds en JSON : {{"renvois": [{{"dit": "...", "page": 2, "extrait": "..."}}]}}

TEXTE DU COMMENTATEUR :
{parle[:9000]}

DOCUMENT :
{document.texte_pages(D, 60000)}""", temperature=0.2) or {}
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "IAPayanteEpuisee":
            raise
        print(f"   ! renvois au document non préparés ({str(e)[:80]})")
        return []
    pn = " ".join(document.norm_tokens(parle))
    out, vus = [], set()
    for x in (j.get("renvois") or []) if isinstance(j, dict) else []:
        if not isinstance(x, dict):
            continue
        dit, ext = " ".join(str(x.get("dit") or "").split()), " ".join(str(x.get("extrait") or "").split())
        dn = " ".join(document.norm_tokens(dit))
        if not (2 <= len(dn.split()) <= 10) or dn not in pn:
            continue
        try:
            pg = int(x.get("page") or 0) or None
        except (TypeError, ValueError):
            pg = None
        loc = document.localiser(D, ext, pg, seuil=0.9) if len(document.norm_tokens(ext)) >= 2 else None
        if not loc and len(document.norm_tokens(ext)) < 3 and pg:          # chiffre court : cherché tel quel sur la page
            loc = _court(D, ext, pg)
        if not loc:
            continue
        cle = (loc["page"], tuple(l["i"] for l in loc["lignes"]))
        if cle in vus:
            continue
        vus.add(cle)
        out.append({"dit": dit, "page": loc["page"], "extrait": loc["texte"], "lignes": loc["lignes"]})
    print(f"   {len(out)} renvoi(s) au document (« quand tu parles de X, X s'affiche ») vérifié(s)")
    return out[:16]


def _court(D: dict, ext: str, page: int) -> dict | None:
    """Élément très court (« 3 631 », « 117 % ») : retrouvé sur sa page, position proportionnelle dans la ligne."""
    cible = " ".join(document.norm_tokens(ext))
    if not cible or page < 1 or page > len(D["pages"]):
        return None
    p = D["pages"][page - 1]
    for li, ln in enumerate(p["lignes"]):
        toks = document.norm_tokens(ln["t"])
        s = " ".join(toks)
        k = s.find(cible)
        if k < 0 or (k and s[k - 1] != " "):
            continue
        a = s[:k].count(" ") if k else 0
        b = a + len(cible.split())
        x0, y0, x1, y1 = ln["b"]
        n = max(1, len(toks))
        return {"page": p["n"], "texte": " ".join(ln["t"].split()[a:b]) or ext, "score": 1.0,
                "lignes": [{"i": li, "b": [round(x0 + (x1 - x0) * a / n, 4), y0, round(x0 + (x1 - x0) * b / n, 4), y1]}]}
    return None


# ------------------------------------------------------------------ point d'entrée
def run(a, fichiers: list[str], nom: str, out_root: str) -> str:
    t0 = time.time()
    print(f"[1/5] Document à commenter : {nom} ({len(fichiers)} fichier(s))")
    travail = os.path.join(os.getenv("RUNNER_TEMP", "/tmp"), "document-pages")
    shutil.rmtree(travail, ignore_errors=True)
    D = document.charger(fichiers, travail)
    nb_car = sum(len(x["t"]) for p in D["pages"] for x in p["lignes"])
    if nb_car < 120:
        raise SystemExit("Document illisible ou presque vide (aucun texte lu) : photo floue, trop sombre, ou PDF image sans texte ?")
    print(f"   {D['nb_pages']} page(s), {nb_car} caractères lus ({D['ocr']} page(s) lue(s) par Gemini)")
    if (a.langue or "auto").lower() == "auto":
        a.langue = "fr"
    lang = dict(config.lang_cfg(a.langue, ""))
    n = max(3, min(12, round(a.duree / 1.8)))
    print(f"[2/5] Choix de l'ouverture choc et de ~{n} passages…")
    R = choisir(D, lang, n, a.these)
    src = (str(R["meta"].get("langue") or D.get("langue") or "")[:2].lower()) or lang["code"]
    print(f"   document : {R['meta'].get('type') or '?'} — « {str(R['meta'].get('titre') or '?')[:90]} » "
          f"({R['meta'].get('source') or 'source non écrite'}) · langue « {src} » → ton script en {lang['nom']}")
    print(f"   {len(R['ouvertures'])} ouverture(s) choc, {len(R['passages'])} passage(s) vérifié(s) mot pour mot")
    traduire(R["ouvertures"] + R["passages"], src, lang)
    from . import commentaire_short as court
    if court.actif():       # ⚡ SHORT : une citation choc (+ une seconde), script d'une minute, montage 9:16
        a.fichiers_doc = fichiers
        return court.doc(a, out_root, lang, D, R, src, nom, travail, TETE_CITATION, FIN_CITATION, t0)
    print("[3/5] Écriture de ton hook, de tes annonces et réactions…")
    ch = structure.chaine(lang["code"])
    ctx = {"sujet": R.get("sujet") or R["meta"].get("titre") or nom, "these": a.these or "", "lang": lang,
           "points": [{"intitule": p.get("titre") or ""} for p in R["passages"]], "citation_mots_max": 14}
    try:
        cit = structure.citation(ctx)
    except Exception as e:  # noqa: BLE001
        print(f"   ! citation d'ouverture impossible ({str(e)[:60]})")
        cit = None
    cit_txt = structure.citation_text(cit, lang["code"]) if cit else ""
    tx = ecrire(lang, a.style, a.these, R, round(a.duree * a.wpm), a.wpm, len(cit_txt.split()),
                document.texte_pages(D, 20000))
    reste = 0
    for o, k in [(tx, "hook"), (tx, "intro"), (tx, "conclusion")] + [(b, x) for b in tx["blocs"] for x in ("annonce", "reaction")]:
        if o.get(k):
            o[k], r = hors_contexte.corriger(o[k], lang["code"], llm.ask_json)
            reste += r
    if reste:
        print(f"   ! {reste} « nous / notre / nos » restant(s) dans tes phrases — relis-les")
    from . import passages               # 🔥 hook, réactions et conclusion notés, réécrits s'ils sont mous (01/01/2027)
    try:
        passages.commentaire(tx, document.texte_pages(D, 20000), lang["nom"], llm.ask_json)
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! passages forts ignorés ({str(e)[:80]})")
    faits = verif_commentaire.relire_tx(tx, document.texte_pages(D, 20000), lang, llm)
    for p_, b_ in zip(R["passages"], tx["blocs"]):
        b_.setdefault("titre", p_.get("titre") or "")
    ouverture.commentaire(tx, lang["code"], lang["nom"], llm.ask_json, a.wpm)      # ⏱ jamais d'ouverture faible
    cib = rythme.cibles(len(R["passages"]), a.wpm, len(cit_txt.split()))
    ts = rythme.caler(cib, tx, lang["nom"], llm.ask_json, document.texte_pages(D, 20000), tours=1, couper=True)      # texte FINAL
    if ouverture.defauts(f"{tx.get('hook') or ''}\n{tx.get('intro') or ''}", lang["code"], a.wpm):      # le calage a pu couper la promesse
        ouverture.commentaire(tx, lang["code"], lang["nom"], None, a.wpm)
        ts = rythme.temps(cib, tx.get("hook"), tx.get("intro"), tx["blocs"])
    print("   " + rythme.ligne(ts))
    print("[4/5] Renvois au document (ce que tu cites s'affiche)…")
    RV = renvois(D, tx, R, lang)
    code = lang["code"]
    T, F = TETE_CITATION.get(code, TETE_CITATION["fr"]), FIN_CITATION.get(code, FIN_CITATION["fr"])
    q = lambda t: f"« {t} »" if code != "ar" else f"« {t} »"     # noqa: E731
    L = []
    for o in R["ouvertures"]:
        L += [T, "", q(o["lu"]), "", F, ""]
    tete = ouverture.choc_puis_citation(tx["hook"], cit_txt)      # le fait d'abord, la citation juste après
    L += [x for t in tete if t for x in (t, "")] + [tx["intro"], ""]
    meta = R["meta"]
    ann = [f"# Commentaire du document : {meta.get('titre') or nom}", "",
           f"*{meta.get('type') or 'document'}{(' — ' + meta['source']) if meta.get('source') else ''}{(' — ' + meta['date']) if meta.get('date') else ''} · langue {src}*", ""]
    for k, o in enumerate(R["ouvertures"]):
        ann += [f"**OUVERTURE CHOC {k + 1}** (p. {o['page']}) : « {o['citation']} »" + (f"\n> *{o['lu']}*" if o["lu"] != o["citation"] else ""), ""]
    ann += ["## Hook, citation", "", *[t for t in tete if t], "", "## Décor", "", tx["intro"], ""]
    for k, (p, b) in enumerate(zip(R["passages"], tx["blocs"])):
        L += [b["annonce"], "", T, "", q(p["lu"]), "", F, "", b["reaction"], ""] + ([ch["accueil"], ""] if k == rythme.rang_accueil(R["passages"], tx, cib) and ch.get("accueil") else [])   # accueil après la 3e réaction
        ann += [f"## {k + 1}. {p.get('titre') or 'Passage'} (p. {p['page']})", "", b["annonce"], "",
                f"> 📄 « {p['citation']} »" + (f"\n>\n> *{p['lu']}*" if p["lu"] != p["citation"] else ""), "", b["reaction"], ""]
    L += [tx["conclusion"]] + (["", ch["signature"]] if ch.get("signature") else [])
    ann += ["## Conclusion", "", tx["conclusion"]]
    if RV:
        ann += ["", "## Renvois au document (affichés quand tu en parles)", ""] + [f"- « {r['dit']} » → p. {r['page']} : « {r['extrait']} »" for r in RV]
    txt = "\n".join(L).strip() + "\n"
    if txt.count(T) != len(R["ouvertures"]) + len(R["passages"]) or txt.count(F) != txt.count(T):
        raise SystemExit("Contrôle : citations mal encadrées dans le script — script refusé.")
    base = re.sub(r"[^\w-]+", "-", str(meta.get("titre") or os.path.splitext(nom)[0]))[:40].strip("-") or "document"
    d = os.path.join(out_root, time.strftime("%Y-%m-%d_%Hh%M") + f"_commentaire-doc-{base}")
    os.makedirs(os.path.join(d, "pages"), exist_ok=True)
    tete_l = {"ar": "▶ 🎙 COMMENTAIRE · اقرأ حتى النهاية : تسجيلك يذهب وحده إلى المونتاج"}.get(
        code, "▶ 🎙 COMMENTAIRE · lis jusqu'au bout : ton enregistrement (caméra du téléphone) part tout seul au montage")
    from . import conformite                     # ✅ conformité finale (27/12/2026) : jamais d'invitation d'ado
    txt, n_conf = conformite.nettoyer(txt)
    try:
        from . import charte
        charte.verifier(txt, code, d, genre="commentaire")
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! contrôle charte ignoré ({str(e)[:80]})")
    if n_conf:
        print(f"   conformité : {n_conf} phrase(s) retirée(s) ou raccourcie(s)")
    if not faits["ok"]:
        tete_l += "\n\n" + verif_commentaire.ALERTE.get(code, verif_commentaire.ALERTE["fr"])
    open(os.path.join(d, "script_teleprompter.txt"), "w", encoding="utf-8").write(tete_l + "\n\n" + txt)
    open(os.path.join(d, "verification.md"), "w", encoding="utf-8").write(verif_commentaire.rapport(faits))
    open(os.path.join(d, "script_annote.md"), "w", encoding="utf-8").write("\n".join(ann) + "\n")
    # pages utilisées (images + positions) — celles-là exactement : le Montage n'a rien à recalculer
    utiles = sorted({x["page"] for x in R["ouvertures"] + R["passages"] + RV})
    pages = []
    for pn in utiles:
        p = D["pages"][pn - 1]
        img = document.exporter_page(p, travail)
        dst = f"page-{pn:03d}.jpg"
        shutil.copy(img, os.path.join(d, "pages", dst))
        from PIL import Image
        with Image.open(img) as im:
            w, h = im.size
        pages.append({"n": pn, "image": dst, "w": w, "h": h})
    cle = lambda x: {"page": x["page"], "citation": x["citation"], "lu": x["lu"], "lignes": x["lignes"], "titre": x.get("titre", "")}  # noqa: E731
    data = {"version": 1, "mode": "document", "langue": code, "langue_document": src,
            "document": {"nom": nom, "fichiers": [os.path.basename(f) for f in fichiers], **{k: meta.get(k) or "" for k in ("type", "titre", "source", "date")},
                         "officiel": bool(meta.get("officiel"))},
            "pages": pages, "ouvertures": [cle(o) for o in R["ouvertures"]],
            "passages": [dict(cle(p), n=k + 1, annonce=tx["blocs"][k]["annonce"]) for k, p in enumerate(R["passages"])],
            "renvois": RV, "dossier": os.path.basename(d)}
    json.dump(data, open(os.path.join(d, "document.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"mode": "commentaire-document", "document": nom, "duree": a.duree, "langue": code},
              open(os.path.join(d, "requete.json"), "w", encoding="utf-8"), ensure_ascii=False)
    est = _mots(txt) / a.wpm
    msg = (f"**Commentaire du document « {meta.get('titre') or nom} »**\n\n{meta.get('type') or 'document'}"
           f"{(' — ' + meta['source']) if meta.get('source') else ''} · {D['nb_pages']} page(s) lue(s) · langue « {src} »"
           f"{' (citations traduites)' if src != code else ''}\n\nScript : {_mots(txt)} mots ≈ {est:.1f} min · "
           f"{len(R['ouvertures'])} ouverture(s) choc · {len(R['passages'])} citation(s) vérifiée(s) mot pour mot · "
           f"{len(RV)} renvoi(s) au document · {round(time.time() - t0)} s"
           + (f"\n\nIA utilisées : {llm.usage()}" if llm.usage() else ""))
    print("[5/5] " + msg.replace("**", ""))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(msg + "\n")
    return d
