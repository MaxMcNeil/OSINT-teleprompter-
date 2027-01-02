"""CLI : python -m src.main --sujet "..." --duree 20 [--these "..."]"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
import traceback
import unicodedata
from dataclasses import asdict

from . import collect, config, facts as F, hors_contexte, llm, report, revue, script, thumb, verify, youtube


def slug(s):
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:50].strip("-") or "live"


_D = None          # dossier du run en cours (pour y écrire une trace d'erreur)
_STOP = {"protege": False, "recu": False}


def _arret_securite(signum, frame):
    """Arrêt de sécurité (minuterie HARD_STOP_MIN ou annulation GitHub) : plus aucun appel IA, et on écrit
    ce qui est déjà produit au lieu d'être tué net et de tout perdre."""
    llm.DEADLINE = 0
    if _STOP["protege"] or _STOP["recu"]:      # écriture des fichiers en cours / signal répété : on laisse finir
        return
    _STOP["recu"] = True
    print(f"\n   ! arrêt de sécurité (signal {signum}) : on garde et on enregistre ce qui est déjà écrit")
    raise llm.Deadline("arrêt de sécurité avant la limite du workflow : on garde ce qui est déjà produit")


class _Journal:
    """Copie tout ce qui s'affiche dans un fichier (JOURNAL) : même si le run est coupé, le journal est enregistré
    avec les résultats et dit exactement où le temps est passé."""
    def __init__(self, stream, path):
        self.stream, self.fh, self.t0 = stream, open(path, "a", encoding="utf-8", buffering=1), time.monotonic()
        self.debut = True

    def write(self, txt):
        try:
            self.stream.write(txt)
        except Exception:
            pass
        try:
            for part in txt.splitlines(keepends=True):
                if self.debut:
                    self.fh.write(f"[{(time.monotonic() - self.t0) / 60:5.1f} min] ")
                self.fh.write(part)
                self.debut = part.endswith("\n")
        except Exception:
            pass
        return len(txt)

    def flush(self):
        for x in (self.stream, self.fh):
            try:
                x.flush()
            except Exception:
                pass

    def __getattr__(self, name):
        return getattr(self.stream, name)


def _installer_securite():
    import signal
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        try:
            signal.signal(sig, _arret_securite)
        except (ValueError, OSError):
            pass
    hard = float(os.getenv("HARD_STOP_MIN", "0") or 0)
    if hard > 0:
        signal.alarm(int(hard * 60))
    return hard


def _num(s):
    return float(str(s).replace(",", ".").strip())


def _aerer(texte, mini=14, maxi=32):
    """(27/12/2026) Prompteur AÉRÉ, comme les scripts écrits en chat : un paragraphe-bloc devient des lignes courtes
    (1 à 3 phrases, ~14 à 32 mots), coupées seulement entre deux phrases. Les mots et leur ordre ne changent pas
    (écrans OBS, découpe et après-live retrouvent le même texte) ; les lignes ▶ et la partie sources ne sont pas touchées."""
    out = []
    for l in texte.split("\n"):
        if l.startswith("▶") or len(l.split()) <= maxi:
            out.append(l)
            continue
        cur = []
        for ph in re.split(r"(?<=[.!?…؟])\s+(?=\S)", l):
            n = len(" ".join(cur).split())
            if cur and n >= mini and n + len(ph.split()) > maxi:
                out.append(" ".join(cur))
                cur = []
            cur.append(ph)
        if cur:
            out.append(" ".join(cur))
    return "\n".join(out)


def _w(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _norm_sujet(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _trouver_reprise(a, mode="auto", jours=4):
    """Run précédent à reprendre : recherche déjà faite (faits dans donnees.json) mais script absent ou coupé.
    mode « auto » : même sujet, moins de `jours` jours ; sinon nom (ou début de nom) d'un dossier de prompter/."""
    mode = (mode or "auto").strip()
    try:
        dirs = sorted((x for x in os.listdir(a.out) if os.path.isdir(os.path.join(a.out, x))), reverse=True)
    except OSError:
        return None
    limite = datetime.datetime.now() - datetime.timedelta(days=jours)
    explicite = mode.lower() not in ("auto", "oui", "yes", "")
    for name in dirs:
        d = os.path.join(a.out, name)
        if explicite and not (name == mode or name.startswith(mode)):
            continue
        if not explicite:
            try:
                if datetime.datetime.strptime(name[:16], "%Y-%m-%d_%Hh%M") < limite:
                    continue
            except ValueError:
                continue
            if os.path.exists(os.path.join(d, "script_teleprompter.txt")) and \
                    not os.path.exists(os.path.join(d, "ECRITURE_INCOMPLETE.txt")) and \
                    not os.path.exists(os.path.join(d, "sections.json")):
                continue            # script complet sans sections sauvées : rien à reprendre
            # (avec sections.json : on relance pour CORRIGER — les sections propres sont gardées, les ratées réécrites,
            #  et la recherche n'est pas refaite : quota épargné)
            try:
                with open(os.path.join(d, "requete.json"), encoding="utf-8") as fh:
                    if _norm_sujet(json.load(fh).get("sujet")) != _norm_sujet(a.sujet):
                        continue
            except (OSError, ValueError):
                continue
        try:
            with open(os.path.join(d, "donnees.json"), encoding="utf-8") as fh:
                if json.load(fh).get("faits"):
                    return d
        except (OSError, ValueError):
            pass
        if explicite:
            print(f"   ! reprise impossible : {name} ne contient aucun fait")
            return None
    if explicite:
        print(f"   ! reprise impossible : aucun dossier « {mode} » dans {a.out}/")
    return None


def _reprendre(a, lang, ctx, words, d):
    """Reprise : réutilise sources et faits d'un run interrompu, saute la recherche (≈ 40 min et du quota en moins)."""
    global _D
    _D = d
    with open(os.path.join(d, "donnees.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    fields = set(collect.Source.__dataclass_fields__)
    sources = [collect.Source(**{k: v for k, v in x.items() if k in fields}) for x in data.get("sources") or []]
    facts = data.get("faits") or []
    try:
        with open(os.path.join(d, "requete.json"), encoding="utf-8") as fh:
            br = json.load(fh)
    except (OSError, ValueError):
        br = {}
    print(f"[2/5] REPRISE de {d} : {len(sources)} sources et {len(facts)} faits déjà vérifiés, recherche sautée")
    if not br.get("points"):
        print("   requête recomprise (1 appel IA)…")
        br = {**br, **collect.analyse_requete(a.sujet, a.these, lang["nom"], ctx.get("titres") or ())}
    pts, court = br.get("points") or [], br.get("court") or a.sujet[:80]
    ctx["points"], ctx["court"] = pts, court
    ctx["comprendre"] = {k: br.get(k) for k in ("demontrer", "raisonnement", "cibles")}
    if not a.these and (br.get("these") or br.get("demontrer")):
        a.these = ctx["these"] = br.get("these") or br["demontrer"]
    ctx["vstats"] = None
    try:
        json.dump({"sujet": a.sujet, "these": a.these, "langue": lang["code"], "court": court,
                   "demontrer": br.get("demontrer", ""), "raisonnement": br.get("raisonnement", []),
                   "cibles": br.get("cibles", []), "points": pts, "darknet": ctx.get("darknet")},
                  open(os.path.join(d, "requete.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception as e:
        print(f"   ! requete.json non écrit ({str(e)[:80]})")
    for f in ("STATUT.txt", "ERREUR.txt"):          # traces de l'échec précédent : remplacées par celles de ce run
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass
    queries = list(dict.fromkeys(q for x in pts for q in (x.get("requetes") or [])))
    need = int(words / config.WORDS_PER_FACT)
    short = len(facts) < need * 0.6
    print("[3/5] Faits repris tels quels (déjà extraits et vérifiés)")
    return d, sources, facts, pts, court, queries, short


def _rechercher(a, lang, ctx, words, late):
    """Étapes 2 et 3 : comprendre la requête, collecter, extraire et vérifier les faits (sauvegardés au fur et à mesure)."""
    global _D
    print("[2/5] Collecte multi-sources…")
    br = collect.analyse_requete(a.sujet, a.these, lang["nom"], ctx.get("titres") or ())
    if ctx.get("titres") and len(br["points"]) < len(ctx["titres"]):      # un titre oublié : un point par titre, sans exception
        print(f"   ! analyse : {len(br['points'])} point(s) pour {len(ctx['titres'])} titres -> un point par titre")
        br["points"] = revue.points_secours(ctx["titres"])
    if ctx.get("titres") and br["court"].lower().startswith(("revue de presse", "revue")):     # analyse en panne : le 1er titre nomme le dossier
        br["court"] = " ".join(re.sub(r"\s*\(.*?\)\s*$", "", ctx["titres"][0].split(" — ")[0]).split()[:7])
    pts, court = br["points"], br["court"]
    ctx["points"], ctx["court"] = pts, court
    ctx["comprendre"] = {k: br.get(k) for k in ("demontrer", "raisonnement", "cibles")}
    if not a.these and br.get("demontrer"):       # pas de thèse saisie : on prend celle comprise dans la requête
        a.these = ctx["these"] = br["demontrer"]
        print(f"   thèse comprise : {a.these}")
    if br.get("raisonnement"):
        print("   raisonnement : " + " -> ".join(br["raisonnement"]))
    print(f"   requête décomposée en {len(pts)} point(s) ; recherche courte : « {court} »")
    for x in pts:
        print(f"     {x['id']} : {x['intitule']}")
    pq = [x["requetes"][0] for x in pts if x["requetes"]] + [q for x in pts for q in x["requetes"][1:]]
    queries = list(dict.fromkeys(pq + collect.expand_queries(a.sujet, a.these, lang["nom"])))
    print("   requêtes :", " | ".join(queries))
    sources = collect.dedupe(collect.collect_all(court, queries, lang))
    nxt = collect.assign_ids(sources)
    print(f"   {len(sources)} sources uniques ; récupération des textes…")
    collect.enrich(sources, lang)
    if ctx.get("darknet"):          # 🕵️ la transcription de l'épisode = source principale (faits et chronologie, jamais recopiée)
        from . import darknet
        dn = darknet.sources(ctx["darknet"])
        nxt = collect.assign_ids(dn, nxt)
        sources = dn + sources
        print(f"   + {len(dn)} partie(s) de la transcription Darknet Diaries EP {ctx['darknet']['n']}")
    if ctx.get("_nlm_mats"):        # 📓 TA matière (audios transcrits + textes) = source principale, en tête
        from . import notebooklm
        nb = notebooklm.sources(ctx["_nlm_mats"])
        nxt = collect.assign_ids(nb, nxt)
        sources = nb + sources
        print(f"   + {len(nb)} partie(s) de ta matière NotebookLM")

    _D = d = os.path.join(a.out, f"{datetime.datetime.now():%Y-%m-%d_%Hh%M}_{slug(court)}")
    os.makedirs(d, exist_ok=True)
    try:        # requête comprise : sert à cibler Vid-o-presse-finder (src/finder_link.py), lancé après ce run
        json.dump({"sujet": a.sujet, "these": a.these, "langue": lang["code"], "court": court,
                   "demontrer": br.get("demontrer", ""), "raisonnement": br.get("raisonnement", []),
                   "cibles": br.get("cibles", []), "points": pts},
                  open(os.path.join(d, "requete.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception as e:
        print(f"   ! requete.json non écrit ({str(e)[:80]})")
    json.dump({"sources": [asdict(s) for s in sources], "faits": []},
              open(os.path.join(d, "donnees.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("[3/5] Extraction et vérification des faits…")
    facts = F.extract(sources, a.sujet, a.these, points=pts)

    # Un point de la requête sous-documenté ? Recherche ciblée sur CE point avant tout le reste.
    thin = [x for x in pts if sum(1 for f in facts if f.get("point") == x["id"]) < 3]
    if thin and late():
        print("   points sous-documentés : recherche ciblée SAUTÉE (il faut garder le temps d'écrire)")
        thin = []
    if thin:
        print("   points sous-documentés : " + ", ".join(x["id"] for x in thin) + " -> recherche ciblée")
        try:
            tq = []
            for x in thin:
                tq += x["requetes"] or [x["intitule"][:80]]
                tq.append(x["intitule"][:90])
            tq = [q for q in dict.fromkeys(tq) if q not in queries]
            queries += tq
            new = collect.dedupe(collect.collect_all(court, tq, lang, deep=True), known={s.url for s in sources})
            nxt = collect.assign_ids(new, nxt)
            collect.enrich(new, lang)
            more = F.extract(new, a.sujet, a.these, start_id=500, points=pts)
            sources += new
            facts += more
        except (Exception, SystemExit) as e:
            print(f"   ! recherche ciblée interrompue ({str(e)[:100]})")

    # Pas assez de matière pour la durée ? On cherche plus profond, on ne remplit jamais.
    need = int(words / config.WORDS_PER_FACT)
    for rnd in range(2):
        if len(facts) >= need * 0.9:
            break
        if late():
            print("   temps de recherche écoulé : on passe à l'écriture avec les faits déjà vérifiés")
            break
        print(f"   matière insuffisante ({len(facts)}/{need}) -> recherche approfondie {rnd + 1}/2")
        q2 = collect.expand_queries(a.sujet, a.these, lang["nom"], avoid=queries)
        if not q2:
            break
        queries += q2
        try:
            new = collect.dedupe(collect.collect_all(court, q2, lang, deep=True),
                                 known={s.url for s in sources})
            nxt = collect.assign_ids(new, nxt)
            collect.enrich(new, lang)
            more = F.extract(new, a.sujet, a.these, start_id=1000 * (rnd + 1), points=pts)
        except (Exception, SystemExit) as e:
            print(f"   ! recherche approfondie interrompue ({str(e)[:100]}) : on continue avec ce qu'on a")
            break
        sources += new
        facts += more

    if not facts:
        raise SystemExit("Aucun fait exploitable trouvé : vérifie les clés API et reformule le sujet.")
    short = len(facts) < need * 0.6
    if short:
        print(f"   ! matière limitée : {len(facts)} faits pour {need} idéalement ; "
              "le script approfondira l'analyse au lieu de broder.")

    vstats = None
    if not a.no_verify and late():
        print("   vérification croisée SAUTÉE (temps de recherche écoulé)")
    if not a.no_verify and not late():
        print("   Vérification croisée des faits fragiles (source faible, allégation)…")
        try:
            vstats, nxt = verify.corroborate(facts, sources, lang, collect.enrich, collect.assign_ids, nxt)
            print(f"   {vstats['verifies']} faits fragiles vérifiés : {vstats['confirmes']} confirmés par une autre source, "
                  f"{vstats['contredits']} contredits, {vstats['non_corrobores']} non corroborés, {vstats['indisponibles']} non vérifiés")
        except (Exception, SystemExit) as e:
            print(f"   ! vérification croisée interrompue ({str(e)[:100]}) : faits gardés tels quels")
    ctx["vstats"] = vstats

    json.dump({"sources": [asdict(s) for s in sources], "faits": facts},
              open(os.path.join(d, "donnees.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"   faits et sources sauvegardés dans {d}/donnees.json (récupérables même si la suite échoue)")
    return d, sources, facts, pts, court, queries, short


def _miniature(a, ctx, sources, facts, queries, titre, d, problems):
    """Titre + document miniature (analyse du top 3 YouTube, prompt complet pour une IA externe). Ne fait jamais échouer le run."""
    print("   Titre + miniature (analyse du top 3 YouTube)…")
    try:
        top_facts = sorted(facts, key=script.score, reverse=True)[:5]
        L, at, am, top3, note = thumb.build(ctx, sources, queries, titre, top_facts)
        try:      # même prompt ultra travaillé que les autres workflows, nourri de l'analyse des 3 vidéos les plus vues
            from . import llm as _llm, prompt_miniature
            ctx_m = ("Faits : " + " ; ".join(f["fact"] for f in top_facts) + f". Sujet : {a.sujet}. Ce qui marche chez les concurrents : "
                     + f"{at.get('ce_qui_fait_la_difference') or ''} {am.get('ce_qui_fait_la_difference') or ''} {' ; '.join(map(str, am.get('motifs_communs') or []))}")
            r_m = prompt_miniature.fabriquer(lambda q: _llm.parse_json(_llm.text(_llm.ask(q, temperature=0.9, json_mode=True, fatal=False, gemini_d_abord=True))),
                                             L.get("titre") or titre, ctx_m, str(ctx["lang"].get("code") or "").lower().startswith("ar"))
            if r_m["ia"]:
                L["_prompt"] = r_m["texte"]
        except Exception as e:  # noqa: BLE001 - l'ancien prompt reste
            print(f"   ! prompt de miniature : version simple gardée ({str(e)[:80]})")
        _w(os.path.join(d, "miniature.md"), thumb.render(a.sujet, titre, L, at, am, top3, note))
        print("   titre :", L.get("titre"), "|", note or "ok")
    except BaseException as e:  # ne jamais perdre le script pour la miniature
        if type(e).__name__ == "IAPayanteEpuisee":   # crédits payants épuisés : arrêt net
            raise
        if isinstance(e, KeyboardInterrupt):
            raise
        print(f"   ! titre/miniature non générés : {type(e).__name__}: {str(e)[:150]}")
        problems.append(f"Titre / miniature NON générés : {type(e).__name__}: {str(e)[:200]}. "
                        "Relance le workflow plus tard (quota Gemini) : le script, lui, est complet.")
        try:
            _w(os.path.join(d, "miniature.md"), "# Miniature\n\n⚠ Non générée : " + problems[-1] + "\n")
        except Exception:
            pass


def _description(ctx, titre, secs, facts, sources, d, problems):
    """Titres provocateurs + description YouTube (tags et hashtags inclus). Ne fait jamais échouer le run."""
    print("   Titres + description YouTube…")
    try:
        desc = youtube.build(ctx, titre, secs, facts, sources)
        if ctx.get("darknet"):      # crédit obligatoire de la source d'origine
            dn = ctx["darknet"]
            desc = desc.rstrip() + (f"\n\nRécit d'origine : podcast Darknet Diaries de Jack Rhysider, épisode {dn['n']} « {dn['titre']} » "
                                    f"({dn['url']}, en anglais). Faits recoupés et mis en perspective par Le Journal du NON.\n")
        _w(os.path.join(d, "description.txt"), desc)
        print("   description.txt écrit")
        try:    # post Communauté (à publier ~1 h avant le live) — facultatif
            pc = youtube.post_avant()
            if pc:
                _w(os.path.join(d, "post-communaute.txt"), pc)
                print("   post-communaute.txt écrit (à poster ~1 h avant le live)")
        except Exception as e:
            print(f"   ! post Communauté non écrit : {str(e)[:120]}")
    except BaseException as e:      # jamais perdre le reste pour la description
        if type(e).__name__ == "IAPayanteEpuisee":   # crédits payants épuisés : arrêt net
            raise
        if isinstance(e, KeyboardInterrupt):
            raise
        problems.append(f"Description YouTube NON générée : {type(e).__name__}: {str(e)[:200]}")
        print("   ! " + problems[-1])


def _refaire_miniature(a, lang, ctx, nom):
    """Refait seulement le titre et la miniature d'un live déjà écrit (dossier ou début de nom de dossier)."""
    global _D
    dirs = sorted((x for x in os.listdir(a.out) if x.startswith(nom) and os.path.isdir(os.path.join(a.out, x))), reverse=True)
    if not dirs:
        raise SystemExit(f"Aucun dossier « {nom} » dans {a.out}/")
    _D = d = os.path.join(a.out, dirs[0])
    with open(os.path.join(d, "donnees.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    fields = set(collect.Source.__dataclass_fields__)
    sources = [collect.Source(**{k: v for k, v in x.items() if k in fields}) for x in data.get("sources") or []]
    facts = data.get("faits") or []
    try:
        with open(os.path.join(d, "requete.json"), encoding="utf-8") as fh:
            br = json.load(fh)
    except (OSError, ValueError):
        br = {}
    if br.get("sujet"):            # le sujet d'origine du live prime sur celui tapé dans le formulaire
        a.sujet = ctx["sujet"] = br["sujet"]
    ctx.update({"points": br.get("points") or [], "court": br.get("court") or a.sujet[:80]})
    titre = a.sujet
    try:
        with open(os.path.join(d, "script_annote.md"), encoding="utf-8") as fh:
            titre = fh.readline().lstrip("# ").strip() or a.sujet
    except OSError:
        pass
    queries = list(dict.fromkeys(q for x in ctx["points"] for q in (x.get("requetes") or [])))
    print(f"[MINIATURE] {d} : titre + miniature refaits ({len(facts)} faits, titre du live « {titre} »)")
    _STOP["protege"] = False
    problems = []
    _miniature(a, ctx, sources, facts, queries, titre, d, problems)
    for x in problems:
        print("⚠ " + x)


def _ouverture_sure(sections, secs, lang, wpm, pris):
    """⏱ JAMAIS D'OUVERTURE FAIBLE (02/01/2027) : dernier contrôle du hook, APRÈS toutes les relectures qui ont pu l'abîmer. L'IA n'est appelée que
    s'il reste un défaut et s'il reste du temps ; sinon réparation sans IA. Jamais bloquant ; un hook qui porte un Short ou une vidéo marqués
    n'est pas touché (ses repères sont posés phrase par phrase)."""
    try:
        from . import ouverture, script
        k = next((i for i, s in enumerate(sections) if s.get("kind") == "hook" and str(s.get("text") or "").strip()), None)
        if k is None or k in pris:
            return
        titres = [s.get("titre") or "" for s in secs if s.get("kind") == "chapter"]
        ask = llm.ask_json if llm.elapsed() < llm.DEADLINE - 150 else None
        avant = sections[k]["text"]
        t, reste = ouverture.corriger({"hook": avant}, lang["code"], lang["nom"], ask, wpm, " / ".join(titres), titres[2:] + titres[1:2])
        if t["hook"] != avant:
            sections[k]["text"] = t["hook"]
            if sections is not secs:
                secs[k]["text"] = t["hook"]
        print("   ⏱ ouverture : " + ("solide ✅" if not reste else "à relire : " + " · ".join(reste)))
    except Exception as e:  # noqa: BLE001 - le script est déjà écrit : rien ne peut le faire perdre
        print(f"   ! contrôle de l'ouverture ignoré ({str(e)[:80]})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sujet", default="")
    ap.add_argument("--titres", default="", help="revue de presse : titres séparés par « | »")
    ap.add_argument("--captures", default="", help="dossier de captures d'écran d'actualité (titres lus par Gemini)")
    ap.add_argument("--style", default=os.getenv("STYLE", "expert"), help="expert (défaut) ou satirique")
    ap.add_argument("--duree", type=_num, default=20, help="durée du live en minutes")
    ap.add_argument("--these", default="", help="thèse / angle à étayer (optionnel)")
    ap.add_argument("--langue", default="auto")
    ap.add_argument("--wpm", type=int, default=config.WPM, help="mots par minute")
    ap.add_argument("--no-defense", action="store_true", help="ne pas développer les faits contraires")
    ap.add_argument("--no-verify", action="store_true", help="pas de vérification croisée des faits fragiles")
    ap.add_argument("--no-interactions", action="store_true", help="pas d'appels au chat")
    ap.add_argument("--out", default=os.getenv("OUT_DIR", "prompter"))
    a = ap.parse_args()
    a.sujet = " ".join(a.sujet.split())
    podcast = a.style.strip().lower().startswith("pod")   # 🎙️ podcast « grand dossier » : style expert écrit pour l'écoute
    a.style = "satirique" if a.style.strip().lower().startswith("sat") else "expert"
    if podcast:
        a.no_interactions = True                            # pas de chat dans un podcast
        if a.duree < 45:
            print(f"  podcast : {a.duree} min, c'est court pour un grand dossier (60 à 120 min conseillées)")
    if a.duree and not (1 <= a.duree <= 360):        # 0 = durée « auto » (NotebookLM), fixée une fois la langue connue
        print(f"  ! durée {a.duree} min hors limites : ramenée entre 1 et 360 min")
        a.duree = min(360.0, max(1.0, a.duree))
    a.wpm = max(60, min(300, a.wpm))

    t0 = time.time()
    if os.getenv("JOURNAL"):
        try:
            sys.stdout = _Journal(sys.stdout, os.environ["JOURNAL"])
            sys.stderr = _Journal(sys.stderr, os.environ["JOURNAL"])
        except OSError:
            pass
    # Délai adapté à la longueur du live (dépôt public : minutes GitHub gratuites) : 20 min de live → 55 min de run,
    # 30 → 75, 45 → 105, plafonné à 110 (l'étape du workflow est coupée à 118). Sans DEADLINE_AUTO : DEADLINE_MIN tel quel.
    if os.getenv("DEADLINE_AUTO", "").strip().lower() in ("1", "oui", "true") and not os.getenv("MINIATURE_SEULE", "").strip():
        # podcast (1–2 h de texte) : jusqu'à 3 h 40 de run (étape coupée à 4 h) ; live : plafond 110 min inchangé
        plafond = 220.0 if (os.getenv("STYLE", "").strip().lower().startswith("pod")) else 110.0
        dl = min(plafond, max(float(os.getenv("DEADLINE_MIN", "55") or 55), 55.0 + 2.0 * max(0.0, (a.duree or 60.0) - 20)))   # durée « auto » (NotebookLM) : comptée 60
        llm.DEADLINE = dl * 60
        os.environ["HARD_STOP_MIN"] = f"{dl + 5:.0f}"
        print(f"   délai du run : {dl:.0f} min (arrêt de sécurité à {dl + 5:.0f} min)")
    hard = _installer_securite()
    if os.getenv("MODE", "").strip().lower().startswith(("📄", "document")):     # 📄 mode « document à commenter » (27/12/2026)
        from . import commentaire_doc
        fs = [f for f in (os.getenv("DOCUMENT_FICHIERS", "") or "").split("\n") if f.strip() and os.path.exists(f.strip())]
        if not fs:
            raise SystemExit("Mode document : aucun PDF ni photo trouvé (dépose-le dans Drive montage-joints, ou donne son lien).")
        commentaire_doc.run(a, [f.strip() for f in fs], os.getenv("DOCUMENT_NOM") or os.path.basename(fs[0]), a.out)
        return
    if os.getenv("MODE", "").strip().lower().startswith("comment"):     # mode « commentaire d'une vidéo »
        from . import commentaire
        v = os.getenv("VIDEO_COMMENTEE", "")
        if not v or not os.path.exists(v):
            raise SystemExit("Mode commentaire : aucune vidéo à commenter trouvée (dépose-la dans Drive montage-joints).")
        commentaire.run(a, v, os.getenv("VIDEO_COMMENTEE_NOM") or os.path.basename(v), a.out)
        return
    titres = []
    darknet_info = None
    if os.getenv("MODE", "").strip().lower().startswith(("dossier noir", "darknet", "🕵")) and not os.getenv("MINIATURE_SEULE", "").strip():
        from . import darknet
        print("[0/5] Dossier noir du Net : choix de l'épisode Darknet Diaries le plus porteur pour la chaîne…")
        ch = darknet.choisir(a.out, a.langue if (a.langue or "auto") != "auto" else "fr")
        if not ch:
            raise SystemExit("Dossier noir : impossible de lire la liste des épisodes Darknet Diaries (site injoignable). Relance plus tard.")
        darknet_info = ch["darknet"]
        if not a.sujet:
            a.sujet = ch["sujet"]
        if not a.these and ch.get("these"):
            a.these = ch["these"]
        if (a.langue or "auto").lower() == "auto":
            a.langue = "fr"
        print(f"   sujet : {a.sujet}\n   angle : {a.these or '(à comprendre)'}")
    nlm = None
    if os.getenv("MODE", "").strip().lower().startswith(("notebooklm", "📓")) and not os.getenv("MINIATURE_SEULE", "").strip():
        from . import notebooklm
        print("[0/5] NotebookLM : lecture de ta matière (dossier NotebookLM/)…")
        nlm = notebooklm.preparer(a.langue)
        if not nlm:
            raise SystemExit("NotebookLM : aucun audio ni texte exploitable dans le dossier NotebookLM/ (branche main) ni dans la release "
                             "« NotebookLM » (dépose au moins un fichier), ou tous déjà traités (NotebookLM/traites/, « traite_… »).")
        a.sujet = a.sujet or nlm["sujet"]
        a.these = a.these or nlm["these"]
        if (a.langue or "auto").lower() == "auto":
            a.langue = nlm["langue"]
        if not a.duree:        # durée « auto » : règle de la chaîne (FR ≈ 60 min, autres langues ≈ 35)
            a.duree = 60.0 if str(a.langue).startswith("fr") else 35.0
        a.no_verify = True     # « aucune censure » : ta matière n'est pas recalée par la vérification croisée
        a.no_defense = True    # pas de « contrepoint » officiel ajouté d'office
        print(f"   {len(nlm['mats'])} fichier(s) · sujet : {a.sujet}\n   angle : {a.these or '(à comprendre)'} · langue {a.langue}")
    if (a.titres.strip() or a.captures.strip()) and not os.getenv("MINIATURE_SEULE", "").strip():
        print("[0/5] Revue de presse : lecture des titres…")
        titres = revue.assembler(a.titres, a.captures)
        for i, t in enumerate(titres, 1):
            print(f"     {i}. {t}")
        if not titres and a.captures.strip() and not a.sujet:
            raise SystemExit("Capture illisible et aucun titre ni sujet saisi : tape les titres dans « titres » (séparés par | ) ou un sujet.")
        if titres:
            if (a.langue or "auto").lower() == "auto":        # titres souvent en anglais (FT, Reuters) : la langue suit TON sujet, sinon français
                a.langue = config.lang_cfg("auto", a.sujet)["code"] if a.sujet else "fr"
            a.sujet = revue.sujet_revue(titres, a.sujet)
    if not a.sujet and os.getenv("MINIATURE_SEULE", "").strip():      # miniature seule : le sujet est relu dans requete.json
        a.sujet = os.environ["MINIATURE_SEULE"].strip()
    if not a.sujet:
        raise SystemExit("Sujet vide : saisis un sujet, des titres (séparés par | ) ou une capture.")
    lang = config.lang_cfg(a.langue, a.sujet)
    if not a.duree:            # durée 0 hors NotebookLM : valeur par défaut
        a.duree = 20.0
    words = round(a.duree * a.wpm)
    ctx = {"sujet": a.sujet, "these": a.these, "lang": lang, "style": a.style, "titres": titres,
           "defense": not a.no_defense, "interactions": not a.no_interactions, "podcast": podcast, "darknet": darknet_info,
           "notebooklm": nlm["info"] if nlm else None, "_nlm_mats": nlm["mats"] if nlm else None,
           "duree": a.duree}
    print(f"[1/5] Cible : {a.duree} min = {words} mots ({a.wpm} mots/min), langue {lang['nom']}, style {'podcast — grand dossier' if podcast else a.style}"
          + (f", revue de presse ({len(titres)} titres)" if titres else ""))

    # Budget de temps : la recherche ne doit jamais manger le temps d'écriture (≈ 8 min + 1 min / 1000 mots, à réserver).
    reserve = (8 + words / 1000) * 60

    def late():
        return llm.elapsed() > llm.DEADLINE - reserve

    if os.getenv("MINIATURE_SEULE", "").strip():
        return _refaire_miniature(a, lang, ctx, os.environ["MINIATURE_SEULE"].strip())
    rep = None if os.getenv("REPRENDRE", "auto").strip().lower() in ("non", "no", "0") else \
        _trouver_reprise(a, os.getenv("REPRENDRE", "auto"))
    if rep:
        d, sources, facts, pts, court, queries, short = _reprendre(a, lang, ctx, words, rep)
    else:
        d, sources, facts, pts, court, queries, short = _rechercher(a, lang, ctx, words, late)

    print("[4/5] Écriture du script…")
    # écriture SAUVÉE SECTION PAR SECTION (sections.json) : si le quota coupe, la relance (mêmes champs, reprendre = auto)
    # repart de la première section manquante — un podcast de 1–2 h peut s'écrire sur plusieurs jours de quota gratuit
    f_sec = os.path.join(d, "sections.json")
    try:
        with open(f_sec, encoding="utf-8") as fh:
            ctx["reprise_sections"] = json.load(fh)
        if int(ctx["reprise_sections"].get("mots", 0)) != int(words):
            ctx["reprise_sections"] = None          # autre durée demandée : plan à refaire
        else:
            print(f"   reprise de l'écriture : {len(ctx['reprise_sections'].get('textes') or {})} section(s) déjà écrite(s) gardée(s)")
    except (OSError, ValueError):
        ctx["reprise_sections"] = None

    def _sauver(etat):
        try:
            with open(f_sec, "w", encoding="utf-8") as fh:
                json.dump({**etat, "mots": words}, fh, ensure_ascii=False, indent=1)
        except OSError:
            pass
    ctx["sauver_sections"] = _sauver
    titre, secs = script.generate(ctx, facts, words)
    titre = " ".join(str(titre).split()) or a.sujet
    reste = 0                          # présentateur HORS DU CONTEXTE : jamais « nous / notre / nos »
    for s in secs:
        s["text"], r = hors_contexte.corriger(s["text"], lang["code"], llm.ask_json)
        reste += r
    if reste:
        print(f"   ! {reste} « nous / notre / nos » restant(s) (réécriture IA refusée) — relis ces phrases")
    # CONTRÔLE QUALITÉ FINAL (23/12/2026) : dernières nouvelles + relecture experte contre les faits vérifiés (controle.py)
    if all((x.get("text") or "").strip() for x in secs) and llm.elapsed() < llm.DEADLINE - 240:
        try:
            from . import controle
            print("   " + controle.controler(secs, facts, a.sujet, titre, lang["nom"], bool(ctx.get("podcast")), llm, d))
        except Exception as e:  # noqa: BLE001 - jamais bloquant
            print(f"   ! contrôle qualité ignoré ({str(e)[:80]})")
    # ✅ CONFORMITÉ FINALE (27/12/2026, sans IA) : invitations « d'ado » (tapez 1, écrivez X si…, likez…) et rappels « pour ceux
    # qui viennent d'arriver » retirés phrase par phrase, AVANT la découpe (Shorts / vidéos identiques au prompteur)
    try:
        from . import conformite
        n_conf = 0
        for s_ in secs:
            if s_.get("text"):
                s_["text"], c_ = conformite.nettoyer(s_["text"])
                n_conf += c_
        if n_conf:
            print(f"   conformité : {n_conf} phrase(s) retirée(s) ou raccourcie(s) (invitation d'ado / « ceux qui arrivent »)")
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! conformité ignorée ({str(e)[:80]})")
    try:        # 🗺️ feuille de route garantie (avant la découpe : même texte au prompteur et dans les vidéos)
        from . import charte
        if charte.feuille_de_route(secs, lang["code"]):
            print("   feuille de route ajoutée après l'accueil")
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! feuille de route ignorée ({str(e)[:80]})")
    # écriture coupée (quota / délai) : repère pour la reprise auto — relancer avec les MÊMES champs réécrit le script
    # complet à partir des faits déjà vérifiés, sans refaire la recherche ; repère effacé dès qu'un script est complet
    marque = os.path.join(d, "ECRITURE_INCOMPLETE.txt")
    manquent = [s["titre"] for s in secs if not (s.get("text") or "").strip()]
    try:
        if manquent:
            open(marque, "w", encoding="utf-8").write(
                "Écriture coupée avant la fin. Sections non écrites :\n- " + "\n- ".join(manquent) +
                "\n\nRelance le workflow avec les MÊMES champs (reprendre = auto) : la recherche est reprise telle quelle,"
                " seul le script est réécrit en entier.\n")
        elif os.path.exists(marque):
            os.remove(marque)
    except OSError:
        pass

    # LE LIVE PENSÉ POUR ÊTRE RECOUPÉ : passages 🎬 SHORT et 📼 VIDÉO marqués au prompteur (à lire mot pour mot) + decoupe.json
    prompteur, DEC = [script.clean(s["text"]) for s in secs], {"shorts": [], "videos": []}
    # podcast : les Shorts de l'épisode en dépendent → fait même tard dans le run (1 seul appel), s'il reste 3 min
    if not manquent and (not late() or (ctx.get("podcast") and llm.elapsed() < llm.DEADLINE - 180)):
        try:
            from . import decoupe, structure
            propres = [{"titre": s["titre"], "kind": s.get("kind"), "text": script.clean(s["text"])} for s in secs]
            nom_chaine = structure.chaine(lang["code"]).get("nom", "")
            choix = decoupe.choisir(propres, lang["code"], nom_chaine, llm.ask_json, podcast=bool(ctx.get("podcast")))
            try:       # 🔥 Shorts, débuts de vidéos et ouvertures de chapitres : notés, réécrits s'ils sont mous, jugés fidèles (passages.py)
                sauve = ([x["text"] for x in propres], json.loads(json.dumps(choix)))
                if llm.elapsed() < llm.DEADLINE - 240:
                    decoupe.renforcer(propres, choix, lang["nom"], llm.ask_json)
            except Exception as e:  # noqa: BLE001 - jamais bloquant : textes d'avant remis
                print(f"   ! passages forts ignorés ({str(e)[:80]})")
                for x, t_ in zip(propres, sauve[0]):
                    x["text"] = t_
                choix = sauve[1]
            pris = {x["i"] for x in (choix or {}).get("shorts") or []} | {x["i"] for x in (choix or {}).get("videos") or []}
            _ouverture_sure(propres, secs, lang, a.wpm, pris)
            prompteur, DEC = decoupe.marquer(propres, choix, lang["code"])
            for v in DEC["videos"]:            # la conclusion de reportage est aussi lue pendant le live
                secs[v["section"] - 1]["text"] += "\n\n" + v["fin"]
            # 📑 CHAPITRES DU REPLAY (23/12/2026) : début de chaque chapitre, retrouvé dans ta voix après le live (Push-overlay
            # depuis-script.mjs) → chapitres horodatés dans la description du replay (liveYOUTUBE-AUTO)
            DEC["chapitres"] = [{"titre": re.sub(r"^(chapitre|chapter|الفصل)\s*\d+\s*[:.\-–—]\s*", "", p_["titre"], flags=re.I).strip()[:80],
                                 "debut": " ".join(p_["text"].split()[:45])} for p_ in propres if p_.get("text") and p_.get("titre")
                                 and not re.match(r"^(hook|citation|accueil|intro)", p_["titre"], re.I)]
            DEC["podcast"] = bool(ctx.get("podcast"))     # 🎙️ lu en live → l'après-live fabrique aussi l'épisode audio
            decoupe.ecrire(d, DEC, lang["code"], nom_chaine, titre)
            print(f"   découpage préparé : {len(DEC['shorts'])} short(s), {len(DEC['videos'])} vidéo(s) marqués au prompteur")
        except Exception as e:
            _ouverture_sure(secs, secs, lang, a.wpm, set())
            prompteur, DEC = [script.clean(s["text"]) for s in secs], {"shorts": [], "videos": []}
            print(f"   ! découpage Shorts/vidéos ignoré ({str(e)[:80]}) → script sans passages marqués")
    else:
        _ouverture_sure(secs, secs, lang, a.wpm, set())
        prompteur = [script.clean(s["text"]) for s in secs]

    # 📊 SONDAGES DU LIVE (26/12/2026) : une ligne « ▶ 📊 Question ? | A | B » au début de chaque chapitre → l'appli Prompteur
    # publie le vrai sondage YouTube dans le chat pendant le chapitre (src/sondages.py). Le Journal du NON seulement ; une seule
    # question à l'IA ; jamais bloquant (échec → script sans sondage).
    # 🎙️ PODCAST (27/12/2026) : sondages aussi. Lu en LIVE → tu les lances (« 📊 Lancer ») ; ENREGISTRÉ hors live → tu ignores
    # le bandeau, et même touché par erreur rien ne part (sondage-live exige un direct en cours). Les lignes ▶ 📊 ne sont que
    # dans script_teleprompter.txt : chapitres, MP3, description, Shorts et vidéo du podcast (Push-overlay) ne les lisent jamais.
    if lang["code"] == "fr" and not manquent and len(prompteur) == len(secs) and \
            (not late() or (ctx.get("podcast") and llm.elapsed() < llm.DEADLINE - 120)):
        try:
            from . import sondages, structure
            SD = sondages.preparer([{"titre": s["titre"], "kind": s.get("kind"), "text": script.clean(s["text"])} for s in secs],
                                   structure.chaine(lang["code"]).get("nom", ""), llm.ask_json)
            for q_, r_ in list(SD.values())[:1]:   # un seul, lancé dès le début du live
                prompteur[0] = f"{sondages.ligne(q_, r_)}\n\n{prompteur[0]}"
            print(f"   sondage du live : {'1 📊 (au début du script)' if SD else 'aucun'}")
        except Exception as e:  # noqa: BLE001 - jamais bloquant
            print(f"   ! sondages ignorés ({str(e)[:80]}) → script sans sondage")

    # repères des lives longs : 🌊 2e VAGUE et 🔋 RÉSERVE (lignes ▶ : affichées au prompteur, jamais lues)
    if len(prompteur) == len(secs):
        prompteur = [f"{s['marque']}\n\n{t}" if s.get("marque") else t for s, t in zip(secs, prompteur)]
    print("[5/5] Documents de sortie…")
    _STOP["protege"] = True        # le script est écrit : un arrêt de sécurité ne doit plus interrompre l'enregistrement
    clean_txt = "\n\n".join(prompteur)
    annot = f"# {titre}\n\n" + "\n\n".join(f"## {s['titre']}\n\n{s['text']}" for s in secs)
    final_words = len(re.sub(r"(?m)^▶[^\n]*$", "", clean_txt).split())
    stats = {"duree": a.duree, "mots": final_words, "n_sources": len(sources), "n_faits": len(facts)}
    # le script d'abord : plus rien d'après (liens, miniature, réseau lent) ne peut le faire perdre
    _w(os.path.join(d, "script_teleprompter.txt"), _aerer(clean_txt) + "\n")
    _w(os.path.join(d, "script_annote.md"), annot + "\n")
    if ctx.get("podcast"):   # 🎙️ chapitres YouTube estimés (recalés sur ta vraie voix au montage)
        t, rows = 0.0, []
        for s_ in secs:
            rows.append(f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d} {s_['titre']}" if t >= 3600 else f"{int(t // 60):02d}:{int(t % 60):02d} {s_['titre']}")
            t += len(script.clean(s_["text"]).split()) / a.wpm * 60
        _w(os.path.join(d, "chapitres.txt"), "\n".join(rows) + "\n")
    print(f"   script enregistré : {final_words} mots")
    try:
        from . import charte
        charte.verifier(clean_txt, lang["code"], d)
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! contrôle charte ignoré ({str(e)[:80]})")
    try:        # liens du commentaire épinglé : on décode les liens Google News des sources citées, en temps limité
        budget = time.monotonic() + float(os.getenv("GNEWS_BUDGET_S", "150"))
        if hard > 0:
            budget = min(budget, llm.T0 + hard * 60 - 240)
        cited = set(re.findall(r"\[(F\d+)\]", "\n".join(x["text"] for x in secs)))
        sid = {f["source_id"] for f in facts if f["id"] in cited}
        todo = [x for x in sources if x.id in sid and "news.google.com" in x.url][:60]
        done = 0
        for x in todo:
            if time.monotonic() > budget:
                print(f"   liens : temps imparti écoulé, {len(todo) - done} lien(s) laissé(s) en lien Google News")
                break
            x.url = collect.resolve_gnews(x.url)
            done += 1
        if todo:
            print(f"   liens des sources citées : {sum(1 for x in todo if 'news.google.com' not in x.url)}/{len(todo)} décodés")
    except Exception as e:
        print(f"   ! décodage final des liens ignoré ({str(e)[:80]})")
    commentaire = report.pinned_comment(titre, secs, facts, sources)
    open(os.path.join(d, "commentaire_epingle.txt"), "w", encoding="utf-8").write(commentaire)
    try:        # les sources citées (avec liens) aussi à la FIN du script prompteur et du script annoté
        bloc = "\n\n————————————\n" + commentaire
        for nom in ("script_teleprompter.txt", "script_annote.md"):
            with open(os.path.join(d, nom), "a", encoding="utf-8") as f:
                f.write(bloc)
        print("   liens des sources ajoutés à la fin du script")
    except Exception as e:
        print(f"   ! ajout des sources en fin de script ignoré ({str(e)[:80]})")
    open(os.path.join(d, "sources.md"), "w", encoding="utf-8").write(
        report.build(titre, secs, facts, sources, ctx, stats))
    json.dump({"sources": [asdict(s) for s in sources], "faits": facts},
              open(os.path.join(d, "donnees.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    problems = []
    if pts:
        used = set(re.findall(r"\[(F\d+)\]", "\n".join(s["text"] for s in secs)))
        rows = ["# Couverture de ta requête", "", f"Requête : {a.sujet}", "",
                "| Point | Faits trouvés | Faits cités dans le script | Chapitres |", "|---|---|---|---|"]
        for x in pts:
            fx = [f for f in facts if f.get("point") == x["id"]]
            cited = [f for f in fx if f["id"] in used]
            chaps = [s["titre"] for s in secs if x["id"] in (s.get("points") or [])]
            rows.append(f"| {x['id']} : {x['intitule']} | {len(fx)} | {len(cited)} | {'; '.join(chaps) or '—'} |")
            if not cited:
                problems.append(f"Point {x['id']} de ta requête (« {x['intitule'][:90]} ») : AUCUN fait cité dans le script "
                                f"({len(fx)} fait(s) trouvé(s)). Source introuvable ou trop faible : précise-le dans le champ thèse ou relance.")
            elif len(cited) < 3:
                problems.append(f"Point {x['id']} (« {x['intitule'][:90]} ») : peu documenté ({len(cited)} fait(s) cité(s)).")
        _w(os.path.join(d, "couverture.md"), "\n".join(rows) + "\n")
    if not _STOP["recu"]:          # 7 min de grâce pour le titre et la miniature, sans dépasser l'arrêt de sécurité
        grace = time.monotonic() - llm.T0 + 420
        if hard > 0:
            grace = min(grace, hard * 60 - 90)
        llm.DEADLINE = max(llm.DEADLINE, grace)
    _STOP["protege"] = False       # miniature : interrompable (elle est facultative, protégée par son propre try)
    _miniature(a, ctx, sources, facts, queries, titre, d, problems)
    ctx["wpm"] = a.wpm                       # chapitres horodatés estimés de la description
    _description(ctx, titre, secs, facts, sources, d, problems)
    _STOP["protege"] = True
    lc = ctx.get("langue_corrections")
    if lc and (lc[0] or lc[1]):
        problems.append(f"Langue : l'IA avait écrit des passages hors {lang['nom']} : {lc[0]} paragraphe(s) traduit(s)"
                        + (f", {lc[1]} retiré(s) faute de traduction fiable" if lc[1] else "") + ". Le script final est entièrement en "
                        f"{lang['nom']}.")
    if final_words < words * 0.85:
        problems.append(f"Script plus court que la cible : {final_words} mots au lieu de {words} "
                        "(quota ou délai atteint pendant l'écriture, ou matière insuffisante)."
                        + (f" {len(manquent)} section(s) non écrite(s) : relance avec les MÊMES champs, la recherche est"
                           " reprise et seul le script est réécrit." if manquent else ""))
    if final_words > words * 1.15:
        problems.append(f"Script plus long que la cible : {final_words} mots au lieu de {words}.")
    if problems:
        _w(os.path.join(d, "STATUT.txt"), "\n".join("⚠ " + x for x in problems) + "\n")
    est = final_words / a.wpm
    msg = (f"**{titre}**\n\nScript : {final_words} mots ≈ {est:.1f} min (cible {a.duree}) · "
           f"{len(sources)} sources · {len(facts)} faits vérifiés · {round(time.time() - t0)} s"
           + (f"\n\nIA utilisées : {llm.usage()}" if llm.usage() else "")
           + ("\n\n⚠ Matière limitée sur ce sujet." if short else "")
           + "".join("\n\n⚠ " + x for x in problems))
    print("\n" + msg.replace("**", ""))
    print("Fichiers :", d)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(msg + "\n")


def _crash_report(e):
    """Écrit la cause de l'échec dans le dossier du run, pour la lire dans le dépôt sans fouiller les logs."""
    try:
        base = _D or os.getenv("OUT_DIR", "prompter")
        os.makedirs(base, exist_ok=True)
        name = "ERREUR.txt" if _D else f"ERREUR_{datetime.datetime.now():%Y-%m-%d_%Hh%M}.txt"
        _w(os.path.join(base, name), "".join(traceback.format_exception(type(e), e, e.__traceback__))[-3000:])
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (0, None) and not isinstance(e.code, int):
            _crash_report(e)
        raise
    except Exception as e:
        _crash_report(e)
        raise
