"""CONTRÔLE CHARTE (28/12/2026) — sans IA, à la fin de chaque script : ce qui peut être réparé l'est, le reste est SIGNALÉ en
gros dans le run (et dans controle-charte.md). Jamais bloquant. Ne juge pas le ton (indignation, valeur ajoutée) : ça reste à toi.
Même contrôle côté War Room : Push-overlay scripts/lib/charte.mjs."""
from __future__ import annotations

import os
import re

from . import ouverture

_CIT = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"\n]*\"")
ROUTE = re.compile(r"(voilà la route|feuille de route|au programme|voilà le programme|voilà ce qui vous attend)", re.I)
JT = re.compile(r"\b(par ailleurs|en effet|toutefois|néanmoins|cependant|force est de constater|il convient de|tandis que|selon)\b", re.I)
NOUS = re.compile(r"\b(nous|notre|nos)\b", re.I)
NE = re.compile(r"\b(ne\s|n['’](?!importe|empêche|est-ce))(?=[a-zàâéèêîôû])")


def feuille_de_route(secs: list, langue: str) -> bool:
    """Ajoute la feuille de route (titres des chapitres) après l'accueil si elle n'est pas annoncée. 5 étapes maximum
    (au-delà le public décroche) ; le chapitre « réserve » n'est jamais promis."""
    if langue != "fr":
        return False
    accueil = next((s for s in secs if s.get("kind") == "programme" and (s.get("text") or "").strip()), None)
    titres = [re.sub(r"^(chapitre\s*\d+\s*[:.\-–—]\s*)", "", s["titre"], flags=re.I).strip(" .…?!") for s in secs
              if s.get("kind") == "chapter" and "RÉSERVE" not in str(s.get("marque", ""))]
    if not accueil or len(titres) < 3 or ROUTE.search(accueil["text"]):
        return False
    rangs = ["D'abord", "Ensuite", "Après ça", "Puis", "Et là"]
    etapes = " ".join(f"{r} : {t}." for r, t in zip(rangs, titres[:5]))
    fin = " Et c'est pas fini." if len(titres) > 5 else ""
    accueil["text"] = f"{accueil['text'].rstrip()}\n\nVoilà la route de ce soir. {etapes}{fin}"
    return True


def verifier(prompteur: str, langue: str, dossier: str = "", genre: str = "live", court: bool = False) -> list:
    """Liste des manquements. genre : live (tout) ou commentaire (style seulement)."""
    corps = prompteur.split("————————————")[0]
    lu = "\n".join(l for l in corps.split("\n") if l.strip() and not l.lstrip().startswith(("▶", "#")))
    hors = _CIT.sub(" ", lu)
    ko = []
    if NOUS.search(hors) and langue == "fr":
        ko.append(f"« nous / notre / nos » : {len(NOUS.findall(hors))} fois")
    if langue == "fr":
        n = len(NE.findall(hors))
        if n:
            ko.append(f"négation avec « ne » : {n} fois")
        jt = sorted({m.lower() for m in JT.findall(hors)})
        if jt:
            ko.append("phrases de journal télé : " + ", ".join(jt))
    if genre == "live":
        if not _CIT.search(lu[:600]):
            ko.append("pas de citation choc à l'ouverture")
        if langue == "fr":
            if not ROUTE.search(lu[:6000]):
                ko.append("feuille de route pas annoncée")
            s = corps.count("▶ 📊")
            if s != 1:
                ko.append(f"{s} sondage(s) au lieu d'un seul")
        if "▶ 🎬" not in corps:
            ko.append("aucun passage 🎬 Short marqué")
    if not court:
        ko += [f"90 premières secondes : {x}" for x in ouverture.rapport(prompteur, langue)]
    titre = "CONTRÔLE CHARTE : " + ("tout est conforme ✅" if not ko else f"{len(ko)} point(s) à corriger ❌")
    print(f"   {titre}")
    for k in ko:
        print(f"::warning title=CHARTE::{k}")
    bloc = f"### {titre}\n" + "".join(f"- {k}\n" for k in ko) + \
           (f"\n📼 passages vidéo marqués : {corps.count('▶ 📼') } repère(s) (libre, selon le contenu)\n" if genre == "live" else "")
    try:
        if dossier:
            open(os.path.join(dossier, "controle-charte.md"), "w", encoding="utf-8").write(bloc)
        if os.getenv("GITHUB_STEP_SUMMARY"):
            open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write("\n" + bloc)
    except OSError:
        pass
    return ko
