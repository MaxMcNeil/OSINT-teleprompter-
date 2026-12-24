"""📓 NOTEBOOKLM — tes audios (dialogues NotebookLM…) et tes textes deviennent TON script de live, prêt au prompteur.

Dépose dans le dossier NotebookLM/ du dépôt (branche main) — ou, pour un fichier de plus de 100 Mo, dans la release
« NotebookLM » — 0, 1 ou plusieurs AUDIOS (m4a, mp3, wav, ogg, opus, aac, flac,
webm, mp4) et/ou 0, 1 ou plusieurs TEXTES (txt, md) — au moins un fichier, aucun nom à respecter. Puis lance le workflow
« NotebookLM ». Le dialogue devient TON monologue (jamais « l'invité dit », jamais deux voix) ; les matières sont FUSIONNÉES
par corrélation (jamais un bloc par fichier) ; tout le reste = le pipeline OSINT habituel (citation choc, style de la chaîne,
recherche web en complément, découpe Shorts / vidéos, écrans OBS synchronisés, titres, description, miniature, après-live).
Aucune censure : les thèses et accusations de ta matière sont gardées, attribuées à leurs auteurs quand elle les cite.
Après le run, les fichiers traités sont rangés dans NotebookLM/traites/<dossier du run>/ (jamais repris deux fois).
"""
from __future__ import annotations

import os
import re
import shutil

from . import llm

DOSSIER = "NotebookLM"
AUDIO = (".m4a", ".mp3", ".wav", ".ogg", ".opus", ".aac", ".flac", ".webm", ".mp4", ".mpeg", ".mpga")
TEXTE = (".txt", ".md", ".text")


def fichiers(racine=".", avec_release=True):
    """Fichiers du dossier NotebookLM/ + (avec_release) ceux de la release « NotebookLM » téléchargés par le workflow
    (audios trop lourds pour le dépôt : variable NLM_RELEASE_DIR)."""
    dossiers = [os.path.join(racine, DOSSIER)]
    if avec_release and os.getenv("NLM_RELEASE_DIR"):
        dossiers.append(os.environ["NLM_RELEASE_DIR"])
    out = []
    for d in dossiers:
        out += _fichiers_de(d)
    return out


def _fichiers_de(d):
    if not os.path.isdir(d):
        return []
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if not os.path.isfile(p) or n.startswith(".") or n.lower() in ("readme.md", "lisez-moi.md"):
            continue
        ext = os.path.splitext(n)[1].lower()
        if ext in AUDIO or ext in TEXTE:
            out.append(p)
    return out


def _langue_texte(t):
    from . import langue
    try:
        return langue.langue_paragraphe(t[:6000]) if langue.langue_paragraphe(t[:6000]) not in (None, "autre") else "fr"
    except Exception:  # noqa: BLE001
        ar = sum("\u0600" <= c <= "\u06ff" for c in t[:4000])
        return "ar" if ar > len(t[:4000]) * 0.3 else "fr"


def charger(langue_live="auto"):
    """Chaque fichier → {nom, type, texte, langue}. Les audios sont transcrits (Groq par morceaux de 10 min, sinon local)."""
    from .commentaire import transcrire
    mats = []
    for p in fichiers():
        nom = os.path.basename(p)
        ext = os.path.splitext(nom)[1].lower()
        try:
            if ext in AUDIO:
                print(f"   audio : {nom} → transcription…")
                words, code = transcrire(p, "auto")
                t = " ".join(w["w"] for w in words).strip()
                t = re.sub(r"\s+([,.;:!?؟])", r"\1", t)
                mats.append({"nom": nom, "type": "audio (dialogue transcrit)", "texte": t, "langue": code})
                print(f"     {len(t.split())} mots ({code})")
            else:
                t = open(p, encoding="utf-8", errors="replace").read().strip()
                mats.append({"nom": nom, "type": "texte", "texte": t, "langue": _langue_texte(t)})
                print(f"   texte : {nom} — {len(t.split())} mots")
        except Exception as e:  # noqa: BLE001 - un fichier illisible n'arrête pas les autres
            print(f"   ! {nom} illisible ({str(e)[:120]}) : ignoré")
    return [m for m in mats if len(m["texte"].split()) >= 30]


def preparer(langue_live="auto"):
    """Sujet + angle + langue du live, compris À PARTIR de ta matière (aucun sujet à taper)."""
    mats = charger(langue_live)
    if not mats:
        return None
    if (langue_live or "auto").lower() == "auto":
        poids = {}
        for m in mats:
            poids[m["langue"]] = poids.get(m["langue"], 0) + len(m["texte"].split())
        langue_live = max(poids, key=poids.get)
    extrait = "\n\n".join(f"=== {m['nom']} ({m['type']}) ===\n{m['texte'][:12000]}" for m in mats)
    sujet, these = "", ""
    try:
        j = llm.ask_json(f"""Voici la matière fournie par un présentateur de live YouTube d'actualité CHOC (dialogues transcrits et/ou textes).
Donne le SUJET du live (une phrase choc, 6 à 14 mots) et sa THÈSE (l'angle défendu par la matière, une phrase), dans la langue « {langue_live} ».
Reprends l'angle de la matière tel quel, sans l'adoucir ni le nuancer.
Réponds {{"sujet": "...", "these": "..."}}

{extrait[:60000]}""", temperature=0.3)
        sujet, these = str(j.get("sujet") or "").strip(), str(j.get("these") or "").strip()
    except Exception as e:  # noqa: BLE001
        print(f"   ! sujet non compris par l'IA ({str(e)[:100]}) : titre du premier fichier")
    if not sujet:
        sujet = os.path.splitext(mats[0]["nom"])[0].replace("_", " ")
    info = {"fichiers": [m["nom"] for m in mats], "types": [m["type"] for m in mats]}
    return {"sujet": sujet, "these": these, "langue": langue_live, "info": info, "mats": mats}


def sources(mats, morceau=4800, maxi=40):
    """La matière découpée en morceaux-sources (l'extraction lit ~5 000 caractères par source)."""
    from .collect import Source
    out = []
    for m in mats:
        parts, cur = [], ""
        for ph in re.split(r"(?<=[.!?؟…])\s+", m["texte"]):
            if len(cur) + len(ph) > morceau and cur:
                parts.append(cur)
                cur = ""
            cur += ph + " "
        if cur.strip():
            parts.append(cur)
        for k, p in enumerate(parts, 1):
            out.append(Source(kind="notebooklm", title=f"Ta matière « {m['nom']} » ({m['type']}), partie {k}/{len(parts)}",
                              url=f"notebooklm://{m['nom']}#{k}", publisher="ta matière (NotebookLM)", date="", text=p,
                              meta={"fiab": "haute", "notebooklm": True}))
    if len(out) > maxi:
        print(f"   matière longue : {maxi} premières parties gardées sur {len(out)}")
    return out[:maxi]


CONSIGNE = """MATIÈRE PRINCIPALE = TA MATIÈRE ({fichiers}) : des dialogues transcrits et/ou des textes que tu t'appropries. C'est TON
texte, TON analyse, dite par TOI seul dans TON live :
- un DIALOGUE devient TON MONOLOGUE : jamais « l'invité dit », « dans ce podcast », « nos deux intervenants », « comme le dit ma
  collègue », jamais deux voix, jamais de question-réponse entre deux personnes ; les idées deviennent les tiennes ;
- les auteurs, livres, études et chiffres que la matière CITE restent attribués à LEUR auteur (« selon Jacques Généreux… »,
  « Alain Deneault l'appelle… ») ; tout le reste, tu le dis comme ton analyse ;
- FUSION INTELLIGENTE : plusieurs fichiers = UN seul récit, construit par corrélations (même mécanique, mêmes acteurs, même argent,
  cause → conséquence), jamais un fichier après l'autre, jamais un sujet « parachuté » ;
- AUCUNE CENSURE : garde toutes les thèses, accusations et angles de la matière, sans les adoucir ni ajouter de « contrepoint »
  officiel ; seules les attributions protègent (« selon… », « d'après… », conditionnel pour une accusation non jugée) ;
- jamais « nous » au sens d'un pays ou d'un peuple (la matière dit « nous » : tu dis « la France », « les Français », « vous »).
Les faits trouvés par la recherche web servent à DATER, CHIFFRER et ACTUALISER ta matière, jamais à la contredire pour l'édulcorer."""


def consigne(ctx):
    nb = ctx.get("notebooklm")
    if not nb:
        return ""
    return CONSIGNE.format(fichiers=", ".join(nb.get("fichiers") or []))


def ranger(nom_run):
    """Fichiers traités → NotebookLM/traites/<run>/ : jamais repris deux fois, jamais supprimés."""
    dest = os.path.join(DOSSIER, "traites", nom_run)
    n = 0
    for p in fichiers(avec_release=False):       # la release est marquée à part (fichiers renommés « traite_… »)
        os.makedirs(dest, exist_ok=True)
        shutil.move(p, os.path.join(dest, os.path.basename(p)))
        n += 1
    if n:
        print(f"   {n} fichier(s) NotebookLM rangé(s) dans {dest}/")
