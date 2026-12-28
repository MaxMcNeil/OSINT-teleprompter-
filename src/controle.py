"""CONTRÔLE QUALITÉ FINAL (23/12/2026, après l'audit du dossier noir Vastaamo).

Constat : le script était bien écrit par Gemini payant, mais il contenait 1) une fin DÉPASSÉE (le hacker « toujours en
cavale » alors qu'il avait été arrêté à Barcelone un mois plus tôt : la transcription du podcast datait d'avant),
2) une affirmation fausse reprise d'un blog d'entreprise (Düsseldorf « premier mort d'un rançongiciel »), 3) des chiffres
contradictoires (22 000 / 33 000 / 40 000), 4) des détails « qui claquent » inventés par l'IA pendant l'écriture
(champagne, Dubaï, suicides « dès la confirmation »), 5) des phrases incohérentes (amiante hors sujet, « c'est faux »).
L'écriture favorise le choc ; rien ne relisait le script terminé contre les faits vérifiés.

Deux passes, après l'écriture, avant le découpage Shorts — jamais bloquantes (une panne → script gardé tel quel) :
  1. DERNIÈRES NOUVELLES : recherche Google (Gemini) sur le sujet et ses protagonistes, 120 derniers jours. Un récit
     tiré d'un podcast, d'une archive ou d'un vieil article doit finir sur l'état RÉEL d'aujourd'hui.
  2. RELECTURE EXPERTE : le script entier relu contre la liste des faits vérifiés + ces dernières nouvelles. L'IA ne
     renvoie que des remplacements de PHRASES exactes (avant → après) : contradiction avec un fait ou une nouvelle,
     chiffre incohérent avec le reste du script, détail précis absent des faits (supprimé ou attribué), mort/suicide/
     crime affirmé sans attribution, phrase hors sujet ou incohérente, fin dépassée. Le ton choc et indigné est GARDÉ.
     Une phrase introuvable telle quelle est ignorée (jamais de texte cassé). Tout est écrit dans controle.md."""
from __future__ import annotations

import datetime as dt
import json
import re

MARK = re.compile(r"\[F\d+\]")


def _motif(phrase: str):
    """Regex qui retrouve la phrase dans le texte annoté, même avec des repères [F12] ou des espaces différents."""
    mots = MARK.sub(" ", phrase).split()
    if len(mots) < 3:
        return None
    sep = r"(?:\s*\[F\d+\])*\s+"
    return re.compile(sep.join(re.escape(m) for m in mots))


def chercher_web(question: str, llm) -> str:
    """Compte rendu d'une recherche Google RÉELLE (texte libre), ou "". Gemini ne lance la recherche que sur une demande
    simple : avec une consigne « réponds en JSON » il répond de mémoire (constaté le 28/12/2026)."""
    for essai in range(3):
        try:
            r = llm.ask(question, temperature=0.1 + 0.2 * essai, search=True, fatal=False)
            g = getattr((getattr(r, "candidates", None) or [None])[0], "grounding_metadata", None)
            if getattr(g, "web_search_queries", None) or getattr(g, "grounding_chunks", None):
                return llm.text(r) or ""
            print("   ! réponse sans recherche web : refusée")
        except Exception as e:  # noqa: BLE001
            print(f"   ! recherche web impossible ({str(e)[:80]})")
    return ""


def dernieres_nouvelles(sujet: str, titre: str, lang_nom: str, llm) -> list:
    """[{date, fait, source}] des 120 derniers jours (recherche Google via Gemini). [] si rien ou panne."""
    auj = dt.date.today().isoformat()
    texte = chercher_web(f"""Nous sommes le {auj}. Fais des recherches Google : quels sont les derniers développements (120 derniers
jours) de cette affaire et de ses protagonistes (arrestations, procès, condamnations, décès, révélations, sanctions, chiffres
officiels mis à jour) ? Donne pour chacun la date et le média.
Affaire : {titre}
Sujet : {sujet}""", llm)
    if not texte:
        return []
    try:
        r = llm.ask_json(f"""Mets ce compte rendu en JSON, sans rien ajouter : {{"nouvelles": [{{"date": "AAAA-MM-JJ",
"fait": "une phrase factuelle en {lang_nom}", "source": "média"}}]}} — au plus 10, les plus récentes d'abord.

{texte[:15000]}""", temperature=0.1)
        out = [n for n in (r or {}).get("nouvelles", []) if isinstance(n, dict) and str(n.get("fait", "")).strip()]
        return out[:10]
    except Exception as e:  # noqa: BLE001
        print(f"   ! dernières nouvelles illisibles ({str(e)[:80]})")
        return []


def relire(secs: list, facts: list, nouvelles: list, lang_nom: str, podcast: bool, llm) -> list:
    """Applique les corrections sur secs[i]["text"] (sur place). Renvoie la liste des corrections appliquées."""
    textes = [f"=== SECTION {i} : {s.get('titre', '')}\n{MARK.sub('', s.get('text') or '')}" for i, s in enumerate(secs)]
    faits = "\n".join(f"- {f.get('fact', '')}" + (f" (attribué à : {f['attribution']})" if f.get("attribution") else "")
                      + (f" [{f['date']}]" if f.get("date") else "") for f in facts[:220])
    nouv = "\n".join(f"- {n.get('date', '?')} : {n.get('fait', '')} ({n.get('source', '')})" for n in nouvelles) or "(aucune)"
    prompt = f"""Tu es rédacteur en chef et vérificateur des faits d'une émission d'enquête en {lang_nom}
({'épisode de podcast' if podcast else 'live YouTube'}). Le ton choc, indigné, les questions au public et les analyses
sont VOULUS : n'y touche pas. Ta seule mission : rendre chaque AFFIRMATION FACTUELLE exacte et cohérente.

Corrige uniquement ces défauts :
1. FIN OU ÉTAT DÉPASSÉ : le script contredit une DERNIÈRE NOUVELLE (ex. « toujours en fuite » alors qu'il a été arrêté).
   Réécris le passage avec la nouvelle, datée et attribuée au média. Si la fin du script fait des hypothèses sur l'avenir
   déjà tranchées par une nouvelle, remplace-les par ce qui s'est réellement passé.
2. CONTRADICTION avec un FAIT VÉRIFIÉ ci-dessous.
3. CHIFFRES INCOHÉRENTS : la même quantité avec des valeurs différentes selon les passages → la valeur des faits vérifiés.
4. DÉTAIL PRÉCIS INVENTÉ : nom, lieu, date, objet, chiffre absent des faits vérifiés et des nouvelles → supprime le détail
   (garde la phrase si elle tient sans lui) ou rends-le prudent (« selon … »).
5. MORT, SUICIDE, CRIME, CAUSALITÉ GRAVE affirmés comme certains sans attribution → attribue à la source (« selon … »).
6. PHRASE INCOHÉRENTE, hors sujet ou qui se contredit elle-même (ex. « c'est faux » juste après une affirmation).

Règles : ne change QUE les phrases fautives ; copie « avant » EXACTEMENT comme dans le script (une ou plusieurs phrases
entières consécutives d'une même section) ; « apres » dans la même langue, même ton, longueur proche ; pour supprimer une
phrase, « apres » = "". N'invente aucun fait : n'utilise que les faits vérifiés et les dernières nouvelles. Si tout est
juste, renvoie une liste vide.
Réponds UNIQUEMENT en JSON : {{"corrections": [{{"section": 0, "avant": "...", "apres": "...", "raison": "1 à 6 + explication courte"}}]}}

DERNIÈRES NOUVELLES (les plus récentes d'abord) :
{nouv}

FAITS VÉRIFIÉS :
{faits}

SCRIPT :
{chr(10).join(textes)}"""
    try:
        r = llm.ask_json(prompt, temperature=0.1) or {}
    except Exception as e:  # noqa: BLE001
        print(f"   ! relecture experte impossible ({str(e)[:80]}) : script gardé tel quel")
        return []
    faites = []
    for c in (r.get("corrections") if isinstance(r, dict) else None) or []:
        try:
            i = int(c.get("section"))
            avant, apres = str(c.get("avant") or "").strip(), " ".join(str(c.get("apres") or "").split())
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(secs)) or not avant or avant == apres:
            continue
        m = _motif(avant)
        t = secs[i].get("text") or ""
        trouve = m.search(t) if m else None
        if not trouve:
            continue                                   # introuvable tel quel : jamais de remplacement approximatif
        if len(apres) > 3 * len(avant) + 400:          # réécriture démesurée : refusée
            continue
        secs[i]["text"] = (t[:trouve.start()] + apres + t[trouve.end():]).replace("  ", " ")
        faites.append({"section": i, "avant": avant, "apres": apres, "raison": str(c.get("raison") or "")})
    return faites


def controler(secs, facts, sujet, titre, lang_nom, podcast, llm, dossier) -> str:
    """Les deux passes + controle.md. Renvoie une ligne de résumé pour le journal."""
    nouvelles = dernieres_nouvelles(sujet, titre, lang_nom, llm)
    faites = relire(secs, facts, nouvelles, lang_nom, podcast, llm)
    L = ["# Contrôle qualité final\n", "## Dernières nouvelles trouvées (120 jours)\n"]
    L += [f"- {n.get('date', '?')} — {n.get('fait', '')} ({n.get('source', '')})" for n in nouvelles] or ["- aucune"]
    L += ["", f"## Corrections appliquées au script ({len(faites)})\n"]
    for c in faites:
        L += [f"**Section {c['section']}** — {c['raison']}", f"- avant : {c['avant']}", f"- après : {c['apres'] or '(supprimé)'}", ""]
    try:
        open(f"{dossier}/controle.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
    except OSError:
        pass
    return f"contrôle qualité : {len(nouvelles)} dernière(s) nouvelle(s), {len(faites)} correction(s) → controle.md"
