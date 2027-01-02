"""MODE « COMMENTAIRE D'UNE VIDÉO » : ton script pour commenter une vidéo (déposée dans Drive montage-joints).

Étapes :
  1. la vidéo est TRANSCRITE (Groq gratuit, sinon transcription locale) — lecture seule, rien n'est supprimé ni déplacé ;
  2. l'IA choisit l'OUVERTURE CHOC (le passage le plus fort) et les PASSAGES à faire écouter, dans l'ordre de la vidéo ;
     chaque passage est VÉRIFIÉ ici, sans IA : il existe mot pour mot dans la transcription, dure 8 à 25 s, finit sur
     une fin de phrase, ne chevauche aucun autre ;
  3. l'IA écrit, pour chaque passage, ton ANNONCE (ce qui va passer) et ta RÉACTION ; la CITATION entre les deux est
     recopiée de la transcription (jamais réécrite) ;
  4. sorties : script_teleprompter.txt (avec « 🎬 ÉCOUTEZ ÇA » à chaque passage), script_annote.md, et passages.json que
     le Montage utilise : le n-ième « écoutez ça » que tu dis = le n-ième passage. Autant de « écoutez ça » dans le
     script que de passages : contrôlé avant d'écrire les fichiers."""
from __future__ import annotations

import json
import os
import datetime
import re
import unicodedata
import subprocess
import tempfile
import time

from . import config, hors_contexte, llm, oral, ouverture, rythme, structure

# mot déclencheur à dire (et que le Montage écoute), par langue
# ⚠ EXACTEMENT les annonces que le Montage reconnaît (Montage-LV-final, montage/keywords.py, testé là-bas) :
# une autre formule = la vidéo commentée ne repartirait jamais
DECLENCHEUR = {"fr": "écoutez ça", "en": "listen to this", "it": "ascoltate questo", "es": "escuchen esto",
               "de": "hört euch das an", "pt": "ouçam isto", "ar": "اسمعوا هذا"}
P_MIN, P_MAX = 8.0, 25.0
OUV_MAX_TOTAL = 30.0        # ouvertures choc enchaînées au début : 30 s au plus (règles YouTube : extraits courts)
EXTRAITS_MAX_PART = 0.25    # tous les extraits réunis : au plus 25 % de la durée du commentaire (le commentaire domine)
ENDS = re.compile(r"[.!?؟…][\"»”]?$")
CONNECT = r"(?i)^(et|mais|donc|alors|du coup|parce que|and|but|so|e|ma|quindi|y|pero|و|ثم|لكن)\b"


# ------------------------------------------------------------------ transcription
def _keys(*names):
    out = []
    for n in names:
        for k in re.split(r"[,\s]+", os.getenv(n, "") or ""):
            if k.strip() and k.strip() not in out:
                out.append(k.strip())
    return out


GROQ_MODELES = ("whisper-large-v3-turbo", "whisper-large-v3")
GROQ_ATTENTE = 900.0          # attente totale acceptée pour le quota horaire (vidéos d'une heure et plus)


def _groq(audio_dir, parts, lang_hint, modele="whisper-large-v3-turbo"):
    import requests
    keys = _keys("GROQ_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS_PLUS")
    if not keys:
        raise RuntimeError("aucune clé Groq")
    words, lang, attendu = [], None, 0.0
    for k, (path, off) in enumerate(parts):
        for attempt in range(max(8, 2 * len(keys) + 4)):
            key = keys[(k + attempt) % len(keys)]
            # quota (secondes d'audio par heure) atteint sur toutes les clés : l'autre grand modèle a son propre quota
            if attempt and attempt % len(keys) == 0:
                modele = next(m for m in GROQ_MODELES if m != modele)
            with open(path, "rb") as fh:
                data = {"model": modele, "response_format": "verbose_json",
                        "timestamp_granularities[]": ["word", "segment"]}
                if lang_hint and lang_hint != "auto":
                    data["language"] = lang_hint
                r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                  headers={"Authorization": f"Bearer {key}"}, files={"file": fh}, data=data, timeout=300)
            if r.status_code == 200:
                j = r.json()
                lang = lang or j.get("language")
                for w in j.get("words") or []:
                    words.append({"w": str(w["word"]).strip(), "t0": round(w["start"] + off, 3), "t1": round(w["end"] + off, 3)})
                break
            if r.status_code == 429 and attempt + 1 < 2 * len(keys):
                continue                                  # autre clé / autre modèle tout de suite
            if r.status_code in (429, 500, 502, 503):
                m = re.search(r"try again in (?:(\d+)h)?(?:(\d+)m)?([\d.]+)s", r.text) if r.status_code == 429 else None
                p = int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3)) + 2 if m else min(60, 8 * (attempt + 1))
                if attendu + p > GROQ_ATTENTE:
                    raise RuntimeError(f"Groq : quota épuisé ({r.text[:120]})")
                if p > 60:
                    print(f"   transcription en pause {p / 60:.0f} min (quota horaire Groq), elle reprend toute seule")
                time.sleep(p)
                attendu += p
                continue
            raise RuntimeError(f"Groq {r.status_code} : {r.text[:160]}")
        else:
            raise RuntimeError("Groq : quota épuisé")
    return words, lang


def _local(video, lang_hint):
    from faster_whisper import WhisperModel
    m = WhisperModel("small", device="cpu", compute_type="int8")
    segs, info = m.transcribe(video, language=None if lang_hint in ("", "auto") else lang_hint, word_timestamps=True,
                              vad_filter=True)
    words = [{"w": w.word.strip(), "t0": round(w.start, 3), "t1": round(w.end, 3)} for s in segs for w in (s.words or [])]
    return words, info.language


# langue RÉELLE de la dernière transcription (ISO 639-1) : « transcrire » renvoie « fr » pour une langue qu'il ne connaît
# pas (russe, chinois…) — sans ça une vidéo russe passait pour française et n'était ni traduite ni sous-titrée
LANGUE_BRUTE = [""]
TRADUCTION = {}     # rempli quand la vidéo commentée a été traduite (lu par l'étape Drive du workflow)
_ISO = {"french": "fr", "english": "en", "italian": "it", "spanish": "es", "german": "de", "portuguese": "pt",
        "arabic": "ar", "russian": "ru", "ukrainian": "uk", "chinese": "zh", "mandarin": "zh", "cantonese": "zh",
        "japanese": "ja", "korean": "ko", "turkish": "tr", "persian": "fa", "hebrew": "he", "hindi": "hi", "urdu": "ur",
        "dutch": "nl", "polish": "pl", "greek": "el", "swedish": "sv", "romanian": "ro", "czech": "cs",
        "hungarian": "hu", "danish": "da", "finnish": "fi", "norwegian": "no", "indonesian": "id", "malay": "ms",
        "vietnamese": "vi", "thai": "th", "bengali": "bn", "serbian": "sr", "croatian": "hr", "bulgarian": "bg",
        "catalan": "ca", "tagalog": "tl", "swahili": "sw", "somali": "so", "pashto": "ps", "kurdish": "ku",
        "armenian": "hy", "georgian": "ka", "azerbaijani": "az", "albanian": "sq", "berber": "ber"}


def _iso(lang) -> str:
    t = str(lang or "").strip().lower()
    return _ISO.get(t) or (t if len(t) == 2 else t[:2])


def transcrire(video: str, lang_hint: str = "auto") -> tuple[list, str]:
    """Mots horodatés de la vidéo + langue. Groq (gratuit, rapide) par morceaux de 10 min, sinon transcription locale."""
    tmp = tempfile.mkdtemp()
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout.strip() or 0)
    parts, step = [], 600.0
    t = 0.0
    while t < dur - 0.5:
        p = os.path.join(tmp, f"p{len(parts):03d}.mp3")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-t", f"{step:.2f}", "-i", video, "-vn", "-ac", "1",
                        "-ar", "16000", "-b:a", "32k", p], check=True)
        parts.append((p, t))
        t += step
    try:
        words, lang = _groq(tmp, parts, lang_hint)
        print(f"   transcription Groq : {len(words)} mots")
        n0 = len(words)
        words = completer(video, dur, words, lang, tmp)
        if len(words) > n0:
            print(f"   réécoute des passages manquants : +{len(words) - n0} mots (total {len(words)})")
    except Exception as e:  # noqa: BLE001
        print(f"   ! Groq indisponible ({str(e)[:120]}) : transcription locale (plus lente)")
        words, lang = _local(video, lang_hint)
        print(f"   transcription locale : {len(words)} mots")
    LANGUE_BRUTE[0] = _iso(lang)
    code = (lang or "").lower()[:2]
    code = {"fr": "fr", "en": "en", "it": "it", "es": "es", "de": "de", "pt": "pt", "ar": "ar"}.get(code) or \
        {"french": "fr", "english": "en", "italian": "it", "spanish": "es", "german": "de", "portuguese": "pt",
         "arabic": "ar"}.get((lang or "").lower(), "fr")
    return words, code


# Whisper « saute » parfois des minutes entières (musique, bruit) : 49 s transcrites sur 4 min le 28/12. Tout trou qui
# contient du son est donc réécouté par petits morceaux, avec le grand modèle.
TROU_MAX, MORCEAU = 6.0, 28.0
INVENTE = re.compile(r"(?i)sottotitoli|sous-titr|amara\.org|thanks for watching|qtss|اشتركوا|ترجمة نانسي")


def trous(words: list, dur: float) -> list:
    """Intervalles de plus de TROU_MAX secondes sans aucun mot."""
    out, fin = [], 0.0
    for w in sorted(words, key=lambda w: w["t0"]):
        if w["t0"] - fin > TROU_MAX:
            out.append((fin, w["t0"]))
        fin = max(fin, w["t1"])
    if dur - fin > TROU_MAX:
        out.append((fin, dur))
    return out


def _du_son(video: str, a: float, b: float) -> bool:
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostdin", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", video, "-vn",
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr)
    return bool(m) and float(m.group(1)) > -45.0


def completer(video: str, dur: float, words: list, lang: str, tmp: str) -> list:
    """Réécoute les trous sonores de la première transcription."""
    hint = _iso(lang)
    k = 0
    for a, b in trous(words, dur):
        t = a
        while t < b - 1.0:
            fin = min(b, t + MORCEAU)
            if _du_son(video, t, fin):
                p = os.path.join(tmp, f"t{k:03d}.mp3")
                k += 1
                deb = max(0.0, t - 0.5)
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{deb:.2f}", "-t", f"{fin + 0.5 - deb:.2f}", "-i",
                                video, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", p], check=True)
                try:
                    neufs, _ = _groq(tmp, [(p, deb)], hint, modele="whisper-large-v3")
                except Exception as e:  # noqa: BLE001
                    print(f"   ! réécoute {_fmt(t)}–{_fmt(fin)} impossible ({str(e)[:80]})")
                    neufs = []
                if not INVENTE.search(" ".join(w["w"] for w in neufs)):
                    words = words + [w for w in neufs if t <= (w["t0"] + w["t1"]) / 2 < fin]
            t = fin
    reste = [(a, b) for a, b in trous(words, dur) if _du_son(video, a, b)]
    if reste:
        print("   ⚠ son sans paroles reconnues (musique ?) : " + ", ".join(f"{_fmt(a)}–{_fmt(b)}" for a, b in reste))
    return sorted(words, key=lambda w: w["t0"])


def _milieu(t: str) -> bool:
    """Phrase qui commence par une minuscule (alphabet latin, grec, cyrillique) : morceau d'une phrase coupée."""
    m = re.search(r"\w", str(t or ""))
    return bool(m) and m.group(0).isalpha() and m.group(0).islower()


def phrases(words: list) -> list:
    out, cur = [], []

    def flush():
        if cur:
            out.append({"i": len(out), "t0": cur[0]["t0"], "t1": cur[-1]["t1"],
                        "text": re.sub(r"\s+([,.;:!?؟،])", r"\1", " ".join(w["w"] for w in cur))})
            cur.clear()
    for w in words:
        if cur and (w["t0"] - cur[-1]["t1"] > 1.0 or w["t1"] - cur[0]["t0"] > 14):
            flush()
        cur.append(w)
        if ENDS.search(w["w"]) and len(cur) >= 3:
            flush()
    flush()
    return out


# ------------------------------------------------------------------ choix des passages (IA proposée, code qui vérifie)
# (31/12/2026) Le vrai / le faux n'est PAS un critère de choix : c'est le commentateur qui le dit en vidéo
VRAI_FAUX = """VRAI OU FAUX : ce n'est PAS ton affaire ici. Un propos faux, douteux, exagéré, contesté, complotiste ou non prouvé se choisit comme
n'importe quel autre s'il est fort et sur le sujet : JAMAIS écarté, ni remplacé par un passage plus sage, ni moins bien noté pour cette raison.
Le commentateur dira lui-même en vidéo ce qui est faux. Ne signale rien, choisis."""


def _fmt(s):
    return f"{int(s // 60)}:{int(s % 60):02d}"


def borneur(S: list, rejets: list):
    """Rend ok(x) : l'extrait {"start", "end", "titre"} proposé par l'IA → passage vérifié (phrases entières, durée), ou None."""
    def idx(v, fin=False):
        """Numéro de phrase. Tolère une réponse en horaire (« 1:27 », 87.5) : la phrase qui contient cet instant."""
        if isinstance(v, str) and ":" in v:
            mm, _, ss = v.strip().rpartition(":")
            t = float(mm or 0) * 60 + float(ss)
        elif isinstance(v, float) and not v.is_integer():
            t = v
        else:
            return int(str(v).strip().strip("[]"))
        k = min(range(len(S)), key=lambda i: 0 if S[i]["t0"] <= t <= S[i]["t1"] else
                min(abs(S[i]["t0"] - t), abs(S[i]["t1"] - t)))
        return k

    def ok(x):
        try:
            a, b = idx(x["start"]), idx(x["end"], True)
        except (KeyError, TypeError, ValueError):
            rejets.append(f"illisible {str(x)[:60]}")
            return None
        if a > b:
            a, b = b, a
        if not (0 <= a < len(S) and 0 <= b < len(S)):
            rejets.append(f"hors transcription [{a}-{b}]")
            return None
        # jamais un passage qui commence par « Et / Mais / Donc… » (il dépend de la phrase d'avant) : on saute ce début
        while a < b and re.match(CONNECT, S[a]["text"]) and S[b]["t1"] - S[a + 1]["t0"] >= P_MIN:
            a += 1
        # trop court pour sauter ce début : on prend la phrase d'avant (le contexte), sinon le passage est refusé
        for _ in range(2):
            if not re.match(CONNECT, S[a]["text"]) or a == 0 or S[b]["t1"] - S[a - 1]["t0"] > P_MAX:
                break
            a -= 1
        if re.match(CONNECT, S[a]["text"]):
            rejets.append(f"[{a}] commence par « {S[a]['text'][:12]}… »")
            return None
        # jamais un passage qui commence au MILIEU d'une phrase (minuscule en tête : la vidéo commentée démarre en plein
        # mot, ou la transcription a coupé) : on démarre à la phrase suivante, sinon le passage est refusé
        while a < b and _milieu(S[a]["text"]) and S[b]["t1"] - S[a + 1]["t0"] >= P_MIN - 1.5:
            a += 1
        if _milieu(S[a]["text"]):
            rejets.append(f"[{a}] commence au milieu d'une phrase « {S[a]['text'][:16]}… »")
            return None
        while b > a and S[b]["t1"] - S[a]["t0"] > P_MAX:          # trop long : on finit plus tôt
            b -= 1
        while S[b]["t1"] - S[a]["t0"] < P_MIN and b + 1 < len(S) and S[b + 1]["t1"] - S[a]["t0"] <= P_MAX:   # trop court
            b += 1
        d = S[b]["t1"] - S[a]["t0"]
        if d < P_MIN - 1.5 or d > P_MAX + 0.5:
            rejets.append(f"[{a}-{b}] {d:.0f} s")
            return None
        return {"a": a, "b": b, "start": round(S[a]["t0"], 3), "end": round(S[b]["t1"], 3),
                "titre": " ".join(str(x.get("titre") or "").split())[:70],
                "citation": " ".join(s["text"] for s in S[a:b + 1])}
    return ok


def choisir(S: list, lang: dict, n_voulu: int, these: str = "",
            une_ouverture: bool = False) -> tuple[dict | None, list]:
    """(ouverture, passages dans l'ordre de la vidéo) — tous vérifiés."""
    lignes = "\n".join(f"[{s['i']}] {_fmt(s['t0'])} ({max(1, round(s['t1'] - s['t0']))}s) {s['text'][:300]}" for s in S)
    prompt = f"""Tu prépares une vidéo YouTube où un commentateur RÉAGIT à une vidéo. Le commentateur parle {lang['nom']} ;
la vidéo commentée peut être dans une autre langue (code détecté : {lang.get('video', '?')}) : les TITRES sont écrits en
{lang['nom']}, quelle que soit la langue de la vidéo.
Voici la transcription de la vidéo commentée, en phrases numérotées : [numéro] horaire (durée) texte.

1. OUVERTURES : les passages LES PLUS CHOQUANTS / controversés / forts de toute la vidéo, DU PLUS FORT AU MOINS FORT. Ils
   ouvriront la vidéo, avant tout, l'un après l'autre. Combien : 1, 2 ou 3 SELON LE CONTENU — un seul s'il n'y a qu'un
   moment vraiment choc ; 2 ou 3 seulement si chacun est aussi fort et apporte un choc DIFFÉRENT (jamais deux fois la même
   idée, jamais un passage moyen pour faire nombre). Phrases entières ; À ELLES TOUTES 30 SECONDES AU PLUS
   (règles YouTube : extraits courts, le commentaire domine) — avec 2 ou 3 ouvertures, chacune courte (8 à 15 s).
2. PASSAGES : AU PLUS {n_voulu} passages à faire écouter (MOINS s'il n'y en a pas assez de vraiment forts : la qualité
   prime), DANS L'ORDRE DE LA VIDÉO, qui portent le SUJET de la vidéo : faits, accusations, chiffres, déclarations fortes,
   contradictions. JAMAIS : une blague, un jeu de mots, une digression, un aparté, une référence incompréhensible hors
   contexte (ex. « une sorte de balibakayoko inversé », « je vais faire un petit bracelet électronique »), une moquerie
   gratuite, une transition. Un passage s'arrête AVANT une digression ou une blague qui suit. Chaque passage : phrases CONSÉCUTIVES, de {P_MIN:.0f} à
   {P_MAX:.0f} secondes au total (additionne les durées), compréhensible seul, qui commence au début d'une phrase et finit à
   la fin d'une phrase. Les passages ne se chevauchent pas. Aucun passage ne reprend une ouverture (déjà entendue).
3. Pour chaque passage : un titre court (3 à 7 mots) qui annonce ce qui va suivre, fidèle à ce qui est dit.
{VRAI_FAUX}
{('Angle du commentateur : ' + these) if these else ''}
start / end = NUMÉROS des phrases entre crochets (pas des horaires).
Réponds UNIQUEMENT en JSON : {{"ouvertures": [{{"start": n, "end": n, "titre": "..."}}],
"passages": [{{"start": n, "end": n, "titre": "..."}}]}}

TRANSCRIPTION :
{lignes}"""
    j = llm.ask_json(prompt, temperature=0.3) or {}
    rejets: list = []

    ok = borneur(S, rejets)
    # 1 à 3 ouvertures choc, du plus fort au moins fort, sans chevauchement (ancienne forme « ouverture » acceptée)
    brut = j.get("ouvertures") if isinstance(j.get("ouvertures"), list) else [j.get("ouverture") or {}]
    ouvs: list = []
    for x in brut[:3]:
        o = ok(x or {})
        if o and not any(min(o["end"], q["end"]) - max(o["start"], q["start"]) > 0 for q in ouvs):
            ouvs.append(o)
    # ⚡ LE HOOK (29/12/2026) : un jugement À PART, qui ne fait QUE chercher les moments les plus choc et les note ;
    # le plus fort ouvre la vidéo, un 2e / 3e seulement s'il est lui aussi très fort (≥ 8/10), 30 s au plus au total
    forts = []
    try:
        jh = llm.ask_json(f"""Voici la transcription d'une vidéo, en phrases numérotées. Trouve les moments les PLUS CHOQUANTS
de TOUTE la vidéo (du début à la fin) : ceux qui font s'arrêter net quelqu'un qui scrolle (injustice flagrante, chiffre
terrible, aveu, accusation grave, détresse). Une mise en place (« je n'aurais jamais cru faire cette vidéo ») n'est PAS
un choc. Chaque moment : phrases consécutives, {P_MIN:.0f} à 15 secondes, compréhensible seul, idées différentes.
Note chacun de 0 à 10. Titres en {lang['nom']}. start / end = NUMÉROS des phrases.
{VRAI_FAUX}
JSON : {{"moments": [{{"start": n, "end": n, "titre": "...", "note": n}}]}} (6 au plus, le plus fort d'abord)

TRANSCRIPTION :
{lignes}""", temperature=0.2) or {}
        notes = []
        for x in (jh.get("moments") or [])[:8]:
            o = ok(x or {})
            if o:
                try:
                    notes.append((float(x.get("note") or 0), o))
                except (TypeError, ValueError):
                    notes.append((0.0, o))
        total = 0.0
        for note, o in sorted(notes, key=lambda v: -v[0]):
            d = o["end"] - o["start"]
            if forts and (note < 8 or total + d > OUV_MAX_TOTAL):
                continue
            if len(forts) < 3 and not any(min(o["end"], q["end"]) - max(o["start"], q["start"]) > 0 for q in forts):
                forts.append(o)
                total += d
    except Exception as e:  # noqa: BLE001 - repli sur les ouvertures de la 1re réponse
        print(f"   ! choix du hook à part impossible ({str(e)[:60]})")
    if forts:
        ouvs = forts
    reserve = ouvs[1:]
    if une_ouverture:   # Short : UNE seule ouverture est jouée → les autres ne doivent rien bloquer
        ouvs = ouvs[:1]
    ouv = ouvs[0] if ouvs else None
    ps = []

    def prendre(lst):
        for x in lst or []:
            p = ok(x)
            # jamais deux fois la même chose : un passage ne reprend pas l'ouverture choc (déjà entendue au début)
            if p and not any(min(p["end"], q["end"]) - max(p["start"], q["start"]) > 0
                             for q in ps + ouvs):
                ps.append(p)
    prendre(j.get("passages"))
    # trop de passages refusés par la vérification (trop longs, coupés, chevauchement…) : on en redemande d'AUTRES
    # (moins de passages que demandé n'est PAS un échec : l'IA n'en garde que de vraiment forts ; on n'en redemande que
    # si la vérification en a refusé au point d'en avoir moins de 3)
    for _ in range(2):
        if len(ps) >= min(3, n_voulu):
            break
        pris = ", ".join(f"[{q['a']}-{q['b']}]" for q in sorted(ps + ouvs, key=lambda q: q["a"]))
        print(f"   {len(ps)}/{n_voulu} passage(s) valable(s) (refusés : {'; '.join(rejets[-6:]) or 'chevauchement'}) :"
              " l'IA en propose d'autres")
        j2 = llm.ask_json(prompt + f"""

DÉJÀ PRIS (n'en reprends AUCUNE phrase) : {pris or 'rien'}.
Donne jusqu'à {n_voulu - len(ps)} AUTRES passages, SEULEMENT s'ils sont forts et sur le sujet (mêmes règles : {P_MIN:.0f} à
{P_MAX:.0f} s, phrases entières, ni blague ni digression), même format JSON.""",
                          temperature=0.4) or {}
        prendre(j2.get("passages"))
    ps.sort(key=lambda p: p["start"])
    if not ps and ouv:   # vidéo très courte : les ouvertures ont tout pris → le run ne doit JAMAIS échouer pour ça
        ouvs, ps = _partager(S, ouvs, reserve)
        ouv = ouvs[0]
    if not ps:
        raise SystemExit("Aucun passage exploitable dans la vidéo commentée (transcription vide ou IA indisponible).")
    if not ouv:       # aucune ouverture retenue : on en DÉPLACE une depuis les passages (jamais le même extrait 2 fois)
        k = max(range(len(ps)), key=lambda i: (ps[i]["end"] - ps[i]["start"]) if i else 0)
        ouv = ps.pop(k) if len(ps) > 1 else dict(ps[0])
        ouvs = [ouv]
    ouv = dict(ouv, suite=ouvs[1:])       # ouvertures 2 et 3 (si le contenu le justifie), jouées juste après la 1re
    return ouv, ps


def _partager(S: list, ouvs: list, reserve: list) -> tuple[list, list]:
    """Aucun passage libre : en trouver un quand même. Dans l'ordre : une autre ouverture ; les phrases qui restent
    avant / après l'ouverture ; l'ouverture coupée en deux ; sinon le même extrait réécouté (vidéo d'une seule phrase)."""
    def bloc(a, b, titre):
        return {"a": a, "b": b, "start": round(S[a]["t0"], 3), "end": round(S[b]["t1"], 3), "titre": titre,
                "citation": " ".join(x["text"] for x in S[a:b + 1])}
    if len(ouvs) > 1:
        return ouvs[:1], ouvs[1:]
    o = ouvs[0]
    for x in reserve:
        if not min(x["end"], o["end"]) - max(x["start"], o["start"]) > 0:
            return ouvs, [x]
    restes = []
    for a, fin in ((o["b"] + 1, len(S) - 1), (0, o["a"] - 1)):
        if a <= fin:
            b = a
            while b < fin and S[b + 1]["t1"] - S[a]["t0"] <= P_MAX:
                b += 1
            if S[b]["t1"] - S[a]["t0"] >= 3:
                restes.append(bloc(a, b, o["titre"]))
    if restes:
        return ouvs, [max(restes, key=lambda x: x["end"] - x["start"])]
    if o["b"] > o["a"]:
        m = (o["a"] + o["b"] + 1) // 2
        return [bloc(o["a"], m - 1, o["titre"])], [bloc(m, o["b"], o["titre"])]
    return ouvs, [dict(o)]


# ------------------------------------------------------------------ écriture
def _cle(k) -> str:
    """« Réaction » → reaction, « Annonce » → annonce."""
    return unicodedata.normalize("NFKD", str(k)).encode("ascii", "ignore").decode().strip().lower()


# « le premier passage », « le 3e extrait », « ce deuxième segment », « le dernier extrait »… : jamais à l'oral
NUMEROTE = re.compile(r"\b(premi[eè]re?|deuxi[eè]me|second[e]?|troisi[eè]me|quatri[eè]me|cinqui[eè]me|sixi[eè]me|"
                      r"septi[eè]me|huiti[eè]me|neuvi[eè]me|dixi[eè]me|\d+\s*(?:e|è|ème|eme|er|re)|dernier|derni[eè]re)"
                      r"\s+(passage|segment|extrait|clip|moment|partie)s?\b", re.I)
def infos_video(video_nom: str) -> dict:
    """Titre et chaîne de la vidéo commentée : d'après YouTube si son identifiant est dans le nom du fichier
    (« …-BM0spIvdCZU.mp4 »), sinon d'après le nom du fichier. Jamais bloquant."""
    base = os.path.splitext(os.path.basename(video_nom))[0]
    m = re.search(r"(?:^|[-_ ])([A-Za-z0-9_-]{11})$", base)
    vid = m.group(1) if m and re.search(r"[A-Z]", m.group(1)) and re.search(r"[a-z0-9]", m.group(1)) else ""
    sur = bool(vid) and bool(re.search(r"[\d_-]", vid))      # un vrai identifiant YouTube contient presque toujours un chiffre
    titre = re.sub(r"[_\s]+", " ", base[: m.start()] if sur else base).strip(" -_")
    info = {"titre": titre, "chaine": "", "id": vid}
    key = next((k for k in _keys("YT_API_KEYS", "YT_API_KEY", "YOUTUBE_API_KEYS_PLUS") if k), "")
    if vid and key:
        try:
            import urllib.request
            u = f"https://www.googleapis.com/youtube/v3/videos?part=snippet&id={vid}&key={key}"
            sn = (json.load(urllib.request.urlopen(u, timeout=20)).get("items") or [{}])[0].get("snippet") or {}
            if sn:
                info["titre"] = sn.get("title") or info["titre"]
                info["chaine"] = re.sub(r"\s+-\s*([^-]{3,})$", r" (\1)", sn.get("channelTitle") or "").strip()
                info["date"] = str(sn.get("publishedAt") or "")[:10]
            else:                   # ce n'était pas un identifiant YouTube : nom du fichier entier
                info["titre"], info["id"] = re.sub(r"[_\s]+", " ", base).strip(" -_"), ""
        except Exception as e:
            print(f"   ! titre / chaîne de la vidéo non lus sur YouTube ({str(e)[:80]}) : nom du fichier utilisé")
    # SOURCE D'ORIGINE donnée avec le lien (2e lien du champ « video_commentee ») : c'est ce média qui est cité
    o = os.getenv("SOURCE_ORIGINE", "")
    mo = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/)([A-Za-z0-9_-]{11})", o)
    if mo and key:
        try:
            import urllib.request
            u = f"https://www.googleapis.com/youtube/v3/videos?part=snippet&id={mo.group(1)}&key={key}"
            sn = (json.load(urllib.request.urlopen(u, timeout=20)).get("items") or [{}])[0].get("snippet") or {}
            if sn.get("channelTitle"):
                info["chaine"], info["origine_titre"] = re.sub(r"\s+-\s*([^-]{3,})$", r" (\1)", sn["channelTitle"]).strip(), sn.get("title") or ""
                print(f"   source d'origine : chaîne « {info['chaine']} » — « {info['origine_titre'][:80]} »")
        except Exception as e:
            print(f"   ! source d'origine non lue sur YouTube ({str(e)[:80]})")
    return info


LABELS = re.compile(r"(?i)\b(FAIT|PHRASE ENTENDUE|ANALYSE|PUNCHLINE|HISTORIQUE|PR[ÉE]C[ÉE]DENT)\s*:\s*")


# précédents historiques : les IA gratuites en INVENTENT (« le scandale du club de l'Opéra », « le procès de la Banque de
# France en 2008 »…). Seuls passent ceux de cette liste (affaires réelles, connues de tous) ou un nom dit dans la vidéo.
PRECEDENTS_SURS = ("armes de destruction massive", "Irak", "Panama Papers", "Pandora Papers", "LuxLeaks", "Paradise Papers",
                   "Cahuzac", "Fillon", "emplois fictifs", "Benalla", "McKinsey", "Mediator", "sang contaminé", "Clearstream",
                   "Bettencourt", "Karachi", "Crédit Lyonnais", "Tapie", "Watergate", "Snowden", "NSA", "Uber Files",
                   "Dieselgate", "Enron", "Lehman", "subprimes", "Tchernobyl", "Dreyfus", "Rainbow Warrior", "Elf",
                   "Bygmalion", "Sarkozy-Kadhafi", "financement libyen", "Gilets jaunes", "Epstein", "Cambridge Analytica",
                   "Pegasus", "Qatargate", "Mazars")
_SURS = re.compile("(?i)" + "|".join(re.escape(x) for x in PRECEDENTS_SURS))
_PREC = re.compile(r"(?i)\b(scandale|affaire|procès|révélations?|club|cercle|plan|dossier)\s+(?:du|de la|des|de l['’]|d['’]|de)\s*"
                   r"[«\"“]?\s*([^.,;:!?»\"”]{3,50})")
_RAPPEL = re.compile(r"(?i)(rappel|souvien|même (type|principe|logique|schéma)|comme lors|déjà (été )?dénoncé|on a vu|"
                     r"parallèle|précédent|à l['’]image d|tout comme)")


# « je » réservé au commentateur : quand l'IA fait parler l'auteur de la vidéo à la 1re personne (« Je présente ici une carte
# du pouvoir »), la phrase est remise à la 3e personne (« L'auteur présente ici… »)
_JE_AUTEUR = {"présente": "présente", "montre": "montre", "dresse": "dresse", "décris": "décrit", "explique": "explique",
              "raconte": "raconte", "révèle": "révèle", "dévoile": "dévoile", "expose": "expose", "retrace": "retrace",
              "déroule": "déroule", "remonte": "remonte", "cite": "cite", "énumère": "énumère", "démontre": "démontre",
              "détaille": "détaille", "énumère": "énumère", "retrace": "retrace"}
# (pas de « je dénonce / j'accuse / je vais vous montrer » : ce sont aussi des phrases du commentateur lui-même)
_JE_RE = re.compile(r"(?i)\b(je|j['’])\s*(" + "|".join(sorted((re.escape(k) for k in _JE_AUTEUR), key=len, reverse=True)) + r")\b")


_IRR = {"suis": "est", "ai": "a", "vais": "va", "peux": "peut", "veux": "veut", "dois": "doit", "sais": "sait", "fais": "fait",
        "dis": "dit", "vois": "voit"}


def _conj3(v: str) -> str:
    """1re personne → 3e personne du présent (« sers » → « sert », « présente » → « présente », « prends » → « prend »)."""
    lv = v.lower()
    if lv in _IRR:
        return _IRR[lv]
    if lv.endswith("ds"):
        return v[:-1]
    if lv.endswith(("s", "x")):
        return v[:-1] + "t"
    return v


# « Selon la chaîne X, je sers… » : après « selon / d'après <source>, », le « je » est forcément l'auteur de la vidéo
_SELON_JE = re.compile(r"(?i)((?:^|(?<=[.!?…]\s))(?:selon|d['’]après)\b[^.!?…]{0,80}?,\s*)(je|j['’])\s*([a-zàâçéèêëîïôûùüÿœ]+)")


def jeAuteur(t: str, lang_code: str) -> tuple[str, int]:
    if lang_code != "fr" or not t:
        return t, 0
    n = [0]

    def rep_selon(m):
        # « Selon moi, je… », « Selon la vidéo, je n'ai aucun moyen de vérifier… » : c'est bien le commentateur
        if re.match(r"(?i)(selon|d['’]après)\s+moi\b", m.group(1)) or m.group(3).lower() in (
                "n", "ne", "me", "m", "le", "la", "les", "l", "vous", "te", "y", "en", "lui", "leur"):
            return m.group(0)
        n[0] += 1
        return m.group(1) + "l'auteur de la vidéo " + _conj3(m.group(3))
    t = _SELON_JE.sub(rep_selon, t)

    def rep(m):
        n[0] += 1
        v = _JE_AUTEUR[m.group(2).lower()]
        debut = m.start() == 0 or re.search(r"[.!?…]\s*$", t[:m.start()])
        return ("L'auteur de la vidéo " if debut else "l'auteur de la vidéo ") + v
    return _JE_RE.sub(rep, t), n[0]


def _rappel(ph: str) -> bool:
    """Phrase qui rappelle une affaire passée : affaire connue, « le scandale du… », ou date d'au moins 2 ans."""
    an = datetime.date.today().year
    return bool(_SURS.search(ph) or (_PREC.search(ph) and _RAPPEL.search(ph))
                or any(int(a) <= an - 2 for a in re.findall(r"\b(1[0-9]\d\d|20\d\d)\b", ph)))


# ORIGINE INVENTÉE (« l'extrait provient d'un reportage de Radio-Canada ») : un média, une émission ou un auteur nommé comme
# ORIGINE de la vidéo n'est gardé que s'il figure dans le titre, la chaîne ou la transcription. Sinon la phrase est retirée.
_ORIG = re.compile(r"(?i:\b(?:reportage|émission|documentaire|enquête|interview|journal|extrait|séquence|vidéo|images?)\b)[^.!?…]{0,40}?"
                   r"(?i:\b(?:de|d['’]|du|par|sur|signée?s?|diffusée?s?(?: par| sur)?|tirée?s?(?: de| d['’])?|provient (?:de|d['’]|du)))\s*"
                   r"((?:[A-ZÉÈÀÂÎÔÛ][\w'’.&-]+)(?:[ -](?:[A-ZÉÈÀÂÎÔÛ0-9][\w'’.&-]+))*)")


def sansOrigineInventee(t: str, reference: str) -> tuple[str, int]:
    ref = (reference or "").lower()
    garde, ote = [], 0
    for ph in re.split(r"(?<=[.!?…])\s+", str(t or "")):
        m = _ORIG.search(ph)
        if m and "«" not in ph:
            nom = m.group(1).strip(" .")
            mots = [w for w in re.findall(r"[\w'’-]{3,}", nom.lower()) if w not in ("selon", "cette", "vidéo")]
            if mots and not any(w in ref for w in mots):
                ote += 1
                continue
        garde.append(ph)
    return " ".join(x for x in garde if x).strip(), ote


# PROTECTION JURIDIQUE : une accusation forte (illégal, complices, fraude, poison…) jamais dite comme un fait établi —
# sans « selon / d'après / si c'est vrai… » dans la phrase, elle est précédée de « Si ce que montre cette vidéo est vrai, »
_ACCUSE = re.compile(r"(?i)\b(ill[ée]ga(l|le|ux|les)|complices?|fraude|frauduleu|criminel|crime|empoisonn|mafi|corrompu|escroqu|"
                     r"tromperie|mensonge d'[ÉE]tat|hors[- ]la[- ]loi|hors[- ]loi)")
_ATTRIB = re.compile(r"(?i)\b(selon|d['’]apr[èe]s|si c['’]est|si c['’][ée]tait|si ce que|si (c|ce|cela|ça)\b.*\b(vrai|av[ée]r[ée]|exact)|"
                     r"aurai(en)?t|pr[ée]sum|affirme|accuse|dit-il|montre|la vid[ée]o|cette cha[îi]ne|le reportage|l['’][ée]leveur)")


_RESERVE = re.compile(r"(?i)(aucun moyen de (?:le|la|les|l['’])?\s*v[ée]rifi|(?:pas|rien|ni) (?:pu |peux |pouvoir )?(?:le |la |les |l['’])?v[ée]rifier|sans que je puisse (?:le |la |les |l['’])?v[ée]rifi|"
                      r"si (?:c['’]est|ce que (?:dit|montre|affirme|raconte)[^,.!?]{0,40}(?:est|dit)) vrai|si cette (?:vid[ée]o|cha[îi]ne) dit vrai)")
_INCISE = re.compile(r"(?i)\s*[—–(,]\s*(?:et |mais |ce que )?[^—–(),.!?]{0,30}?(?:aucun moyen de (?:le|la|les|l['’])?\s*v[ée]rifier|sans que je puisse (?:le |la |les |l['’])?v[ée]rifier|je (?:ne )?peux pas (?:le |la |les |l['’])?v[ée]rifier)\s*[—–),]?")
_DEBUT = re.compile(r"(?i)^(?:et |alors |mais )?si (?:c['’]est vrai|ce que (?:dit|montre|affirme|raconte)[^,.!?]{0,40}(?:est vrai|dit vrai)|cette (?:vid[ée]o|cha[îi]ne) dit vrai),?\s*(?:alors\s+)?")


def uneSeuleReserve(t: str, etat: list) -> tuple[str, int]:
    """« Je peux pas vérifier » / « si c'est vrai » : gardé la PREMIÈRE fois dans la vidéo (etat[0]), retiré ensuite (demande du 01/01/2027)."""
    out, n = [], 0
    for ph in re.split(r"(?<=[.!?…])\s+", str(t or "")):
        if ph.lstrip().startswith(("«", "[", "▶")) or not _RESERVE.search(ph):
            out.append(ph)
            continue
        if not etat[0]:
            etat[0] = True
            out.append(ph)
            continue
        p2 = _DEBUT.sub("", _INCISE.sub(" ", ph)).strip()
        p2 = re.sub(r"\s+([,.!…])", r"\1", re.sub(r"\s{2,}", " ", p2))
        n += 1
        if _RESERVE.search(p2) or len(p2.split()) < 4:
            if len(ph.split()) <= 16:
                continue                    # la phrase n'était que la réserve
            p2, n = ph, n - 1               # phrase longue qu'on ne sait pas alléger proprement : intacte
        out.append(p2[:1].upper() + p2[1:])
    return " ".join(x for x in out if x), n


_NOMME = re.compile(r"\b(?!(?:Et|Mais|Ce|Cette|Le|La|Les|Un|Une|Il|Elle|Donc|Alors|Chez|Pour|Dans)\b)[A-ZÉÈÀÂÎÔÛ][a-zà-ÿ'’-]{2,}(?:\s+[A-ZÉÈÀÂÎÔÛ][\w'’-]+)+")       # « Prénom Nom » dans la phrase
_CONDAMNE = re.compile(r"(?i)(?<!pas )(?<!jamais )\b(condamnée?s?\s+(?:à|pour|en|par|d[ée]finitivement)|reconnue?s?\s+coupables?|plaid[ée]\s+coupable)")


def accusationsAttribuees(t: str, etat: list | None = None) -> tuple[str, int]:
    """Une accusation forte : la réserve générale n'est posée qu'UNE fois par vidéo. Ensuite, seule une personne NOMMÉE (prénom + nom) et
    pas condamnée garde « D'après cette vidéo, » — c'est la seule protection conservée. Le reste n'est plus adouci."""
    etat = etat if etat is not None else [False]
    out, n = [], 0
    for ph in re.split(r"(?<=[.!?…])\s+", str(t or "")):
        if (_ACCUSE.search(ph) and not _ATTRIB.search(ph) and not ph.rstrip().endswith("?") and not _CONDAMNE.search(ph)
                and not ph.lstrip().startswith(("«", '"', "[")) and (not etat[0] or _NOMME.search(ph))):
            m = re.match(r"^([^:]{3,45}:\s*)(.+)$", ph)          # « Le verdict tombe : … » → après les deux-points
            tete, corps = (m.group(1), m.group(2)) if m else ("", ph)
            if not _NOMME.match("x " + corps) and not re.match(r"[A-ZÉÈÀÂÎÔÛ][\w'’-]+\s+[A-ZÉÈÀÂÎÔÛ]", corps):
                corps = corps[:1].lower() + corps[1:]
            ajout = "après cette vidéo, " if etat[0] else "après ce que montre cette vidéo, "
            ph, n = tete + ("D'" if not tete else "d'") + ajout + corps, n + 1
            etat[0] = True
        out.append(ph)
    return " ".join(out), n


def _oral_fr(t: str) -> str:
    """Coquilles de « parlé » écrites au prompteur (« c't'une » → « c'est une »)."""
    # « c't'une », « c't une », « c'tune » → « c'est une »
    return re.sub(r"(?i)\bc['’]t(?:['’]|\s+|(?=[aeiouéèêh]))", "c'est ", str(t or "")).replace("c'est  ", "c'est ").replace("c'est est ", "c'est ")


def precedentsJustes(textes: dict, sujet: str, entendu: str = "") -> int:
    """(01/01/2027 : plus de liste fermée d'affaires.) Un rappel historique, quel qu'il soit, n'est gardé que s'il est EXACT et colle au sujet (même mécanisme) — une IA juge
    toutes les phrases concernées en UN appel ; en cas de doute ou d'IA indisponible, la phrase est retirée (prudence)."""
    phr, low = [], (entendu or "").lower()
    for k, t in textes.items():
        for i, ph in enumerate(re.split(r"(?<=[.!?…])\s+", str(t or ""))):
            # une date déjà dite dans la source commentée n'est pas un rappel écrit de mémoire
            ans = re.findall(r"\b(?:1[0-9]\d\d|20\d\d)\b", ph)
            if _rappel(ph) and not (ans and all(a in low for a in ans) and not _RAPPEL.search(ph)):
                phr.append((k, i, ph))
    if not phr:
        return 0
    liste = "\n".join(f"{n}. {ph}" for n, (_, _, ph) in enumerate(phr))
    try:
        j = llm.ask_json(f"""SUJET de la vidéo commentée : {sujet}
Chaque phrase ci-dessous rapproche le sujet d'une affaire passée. Pour chacune : le rappel est-il FACTUELLEMENT EXACT (ce qui s'est
vraiment passé dans cette affaire) ET pertinent (même mécanisme : même type de faute, de mensonge ou de danger) ?
{liste}
Réponds en JSON : {{"retirer": [numéros des phrases inexactes ou hors sujet]}}""", temperature=0.0) or {}
        retirer = {int(x) for x in (j.get("retirer") or []) if str(x).isdigit()}
    except Exception:
        retirer = set(range(len(phr)))
    par = {}
    for n, (k, i, _) in enumerate(phr):
        if n in retirer:
            par.setdefault(k, set()).add(i)
    for k, idx in par.items():
        textes[k] = " ".join(ph for i, ph in enumerate(re.split(r"(?<=[.!?…])\s+", str(textes[k] or ""))) if i not in idx).strip()
    return sum(len(v) for v in par.values())


def ecrire(lang: dict, style: str, these: str, ouv: dict, ps: list, mots_cible: int, info: dict | None = None,
           transcription: str = "", wpm: float = 0, citation_mots: int = 0, croise: dict | None = None) -> dict:
    dec = DECLENCHEUR.get(lang["code"], DECLENCHEUR["fr"])
    info = info or {}
    src = (f"la chaîne « {info['chaine']} »" if info.get("chaine") else "l'auteur de cette vidéo")
    per = min(220, max(40, int(mots_cible * 0.8 / max(1, len(ps)))))   # une réaction n'est jamais un monologue
    liste = "\n".join(f"[{k + 1}] « {p['citation'][:500]} »" for k, p in enumerate(ps))
    prompt = f"""Tu écris le texte de prompteur d'un commentateur YouTube qui RÉAGIT à une vidéo (langue : {lang['nom']}), dans le
style de sa chaîne : DU FEU — indignation, alerte, humour noir, ironie glaciale{(', satire mordante' if style == 'satirique' else ', regard d’expert qui démonte')} ;
LANGAGE COURANT : les mots de tous les jours, comme quelqu'un qui raconte ça, en colère, à des gens chez lui — jamais le phrasé d'un présentateur de JT ni d'un livre (« il convient de », « en effet », « par ailleurs », « en outre » interdits) ; en arabe : ARABE PARLÉ TRÈS SIMPLE (عربية محكية بسيطة), comme dans un podcast ou un talk-show, compris dans tout le monde arabe — ni arabe littéraire, ni dialecte régional marqué ; mots de tous les jours, phrases courtes, tournures parlées (« يعني », « شوفوا », « تخيّلوا », « خلّيني أقول لكم », « الحقيقة ») ; INTERDIT : « إنّ » en tête de phrase, « لقد », « قد » + passé, « حيث إنّ », « إذ », « ثمّة », « بيد أنّ », « وعليه », « وفي سياق متصل », « تجدر الإشارة إلى », « من جهة أخرى », la langue d'un bulletin d'informations.
jamais un texte tiède qui répète la version officielle.{structure.regles_public(lang["code"])} Le spectateur vient de voir {"les ouvertures choc, l'une après l'autre" if ouv.get("suite") else "l'ouverture choc"} : « {" » / « ".join(o["citation"][:300] for o in [ouv] + list(ouv.get("suite") or []))} ».
VIDÉO COMMENTÉE : titre « {info.get('titre') or '?'} »{(', chaîne « ' + info['chaine'] + ' »') if info.get('chaine') else ''}.
SUJET : déduis-le du titre et de TOUTE la transcription ci-dessous, et écris-le dans "sujet" (une phrase). Tout le script parle de
CE sujet. Un mot dit en passant (ex. « l'IA » dans une phrase d'introduction) n'est PAS le sujet : n'en fais jamais un fil
conducteur. N'invente aucune conséquence, aucun contrat, aucun bénéfice, aucun lien entre personnes que la vidéo ou un fait public
avéré ne dit pas : « à qui ça profite » devient alors une QUESTION, jamais une affirmation.
PROTECTION (obligatoire, sans tiédir le ton) : le commentateur (« je ») n'est PAS l'auteur de la vidéo ; ce que fait ou dit
l'auteur s'écrit TOUJOURS à la 3e personne (« l'auteur présente… », jamais « je présente… »). Tout ce qui vient de la vidéo
est attribué : « selon {src} », « d'après cette vidéo », « l'auteur affirme »… Le hook reste une attaque à chaud, indignée, MAIS
attribuée (« Selon {src}, … ») ; la réaction du passage 1 dit clairement, une fois, que ces affirmations viennent de {src} et que tu n'as « aucun
moyen de les vérifier ». UNE SEULE FOIS dans tout le script : ensuite plus jamais « je peux pas vérifier », « si c'est vrai », « sous réserve ».
Une accusation contre une personne nommée PAS condamnée dit qui l'accuse, en trois mots (« {src} l'accuse de… »), puis tu cognes. Une personne CONDAMNÉE
est nommée pour ce qu'elle est. Ta colère vise le système ET les responsables, par leur nom. L'HUMOUR de l'auteur reste de l'humour : une blague, une image ou une
exagération (« je vais faire un petit bracelet électronique ») n'est JAMAIS prise au premier degré ni transformée en thèse
(surveillance, complot…) ; au mieux, tu en souris en une demi-phrase. La protection ne refroidit JAMAIS le ton : indignation, colère, ironie
glaciale restent entières, portées par les faits et les questions qui dérangent, pas par des précautions. Pas de ton de professeur ni de
résumé neutre : chaque réaction mord.
ORDRE DE LECTURE : la 1re phrase de ton hook est lue EN TOUT PREMIER ; une citation célèbre ultra choc vient juste après elle (ajoutée
automatiquement, n'en écris pas d'autre) ; puis le reste de ton hook. Donc la 1re phrase se comprend SEULE et porte LE fait le plus dur
(qui, quoi, combien, 25 mots au plus), et la 2e peut rebondir sur la citation.
TON DE LA CHAÎNE (toutes langues) : ultra noir, critique, anxiogène — un « black assessment » : ce qui se passe vraiment, ce que
ça annonce, le pire scénario PLAUSIBLE présenté comme une hypothèse (« si rien ne change… », « mon analyse, et c'est une
analyse… »), jamais comme un fait. Le NON de la chaîne : on refuse la version officielle confortable.
VALEUR AJOUTÉE (c'est elle qui fait garder les gens jusqu'au bout — et ce que les algorithmes récompensent) : chaque réaction
apporte au moins UNE chose que le spectateur ne savait pas et qui n'est PAS dans la vidéo : le CONTEXTE géopolitique (qui pèse
sur qui, quelles alliances, quels intérêts, quelles dépendances), les CONNEXIONS entre ce fait et d'autres faits publics avérés
(même pays, même région, même mécanisme, même période), l'HISTOIRE datée qui y a mené, le « pourquoi maintenant » et le
« à qui ça profite » (en QUESTION s'il n'est pas prouvé). Jamais une revue de presse, jamais une paraphrase de la vidéo.
{('Angle du commentateur : ' + these) if these else ''}
REGISTRE : chaque réaction enchaîne ce qu'on vient d'entendre -> pourquoi c'est grave (contradiction, précédent, question qui
dérange) -> une phrase finale qui claque (humour noir ou alarme), à l'oral, SANS jamais écrire d'étiquette (« FAIT : »,
« ANALYSE : », « PUNCHLINE : »). Contre-lectures : ce que la version officielle oublie ; un précédent historique seulement
s'il éclaire VRAIMENT ce sujet : n'importe quelle affaire, scandale, procès, guerre ou décision RÉELS, de tout pays et de toute époque, dont tu es CERTAIN
(nom, date, issue) ; les moins connus du public valent mieux que les mêmes toujours cités. Chaque rappel est vérifié ensuite, un rappel inventé est retiré ; dans le doute, une question à la
place. Zéro phrase neutre.
{croise["consigne"] if croise else ""}{ouverture.REGLE}
Écris :
- "hook" : 3 à 6 phrases COURTES, ultra-choc : ta réaction à chaud à l'ouverture, sur le SUJET (pas sur
  un détail dit en passant), attribuée à la vidéo, ce qui est révoltant ou
  inquiétant, et la promesse PRÉCISE de ce qui vient plus tard (tirée d'un passage ci-dessous, sans le dévoiler) ; aucune salutation ;
- "intro" : 80 à 150 mots ; sa PREMIÈRE phrase est le fait le plus choquant que la vidéo affirme (attribué), jamais une explication ;
  ENSUITE un fait nouveau par phrase, comme une enquête, le décor glissé dedans (jamais un exposé : qui parle, dans quel contexte, l'histoire datée qui mène à ce moment, ce que le spectateur ignorait), et
  pourquoi le spectateur doit s'en soucier ; termine par une question ouverte au public ;
- pour CHAQUE passage numéroté ci-dessous, dans l'ordre :
  - "annonce" : 20 à 50 mots, à l'oral, naturels, qui préparent le passage (qui parle, de quoi, ce qu'il faut guetter) et
    donnent envie de l'entendre ; NE cite PAS le passage ; n'écris JAMAIS « le premier passage / segment / extrait » ni
    aucun numéro ;
  - "titre" : 3 à 7 mots, le titre affiché à l'écran pendant que la vidéo attend ce passage : il dit EXACTEMENT ce que
    dit CE passage (rien d'autre), en {lang['nom']} ;
  - "traduction" : {('la traduction fidèle du passage en ' + lang['nom'] + ' (la vidéo est dans une autre langue)') if lang.get('video') not in (None, '?', lang['code']) else 'chaîne vide'} ;
  - "reaction" : environ {per} mots de réaction juste après l'avoir entendu (analyse, contradiction, ironie, chiffres,
    question au public) ; ne commence jamais par répéter la citation ; ouvre par ce qui choque, le contexte vient après en 2
    phrases d'affilée au plus ; jamais de rappel « pour ceux qui arrivent » (le bandeau à l'écran le fait) ; dans au moins une réaction
    sur deux, un précédent historique SÛR (daté, vérifiable, jamais inventé) et ce qu'il apprend sur la suite ;
    phrases d'oral : une idée par phrase, 20 mots au plus dans les premières phrases de chaque réaction (le public arrive du
    flux Shorts en plein milieu et part en 30 s s'il ne comprend pas) ;
- "conclusion" : 80 à 140 mots, le verdict qui découle de tout ce qui précède, une dernière punchline, puis une question OUVERTE au
  public (jamais « écrivez X si… », jamais « likez / partagez / abonnez-vous / dans les commentaires »).
N'invente aucun fait.
Un suicide que la vidéo rapporte se dit sobrement, attribué ; jamais le moyen ni le détail de l'acte, jamais d'humour ni de punchline
dessus, jamais présenté comme une issue. N'écris JAMAIS les mots
« {dec} » toi-même (ils sont ajoutés automatiquement).
{hors_contexte.REGLE} (Ne s'applique pas à "traduction", qui reste fidèle.)
Réponds UNIQUEMENT en JSON : {{"sujet": "...", "hook": "...", "intro": "...", "blocs": [{{"n": 1, "titre": "...", "annonce": "...", "traduction": "...", "reaction": "..."}}], "conclusion": "..."}}

PASSAGES :
{liste}

TRANSCRIPTION COMPLÈTE DE LA VIDÉO (pour comprendre le sujet ; ne la cite pas au-delà des passages) :
{croise["contexte"] if croise else transcription[:200000]}"""
    cib = rythme.cibles(len(ps), wpm or config.WPM, citation_mots)      # ⏱ extraits à 30 s, 1 min, 1 min 30 de ta parole
    prompt = rythme.adapter_consigne(prompt, cib)
    j = {}

    def normal(r):   # réponses tolérées : blocs en dict {"1": {...}}, clés accentuées (« réaction »), liste seule
        if isinstance(r, list):
            r = {"blocs": r}
        if not isinstance(r, dict):
            return {}
        r = {_cle(k): v for k, v in r.items()}
        bl = r.get("blocs") or r.get("passages") or r.get("blocks") or []
        if isinstance(bl, dict):
            bl = [dict(v, n=v.get("n") or k) if isinstance(v, dict) else v for k, v in bl.items()]
        r["blocs"] = [{_cle(k): v for k, v in b.items()} for b in bl if isinstance(b, dict)]
        return r

    def bons(r):     # blocs complets ET annonce naturelle (jamais « le premier passage », « le 3e extrait »…)
        return sum(1 for b in (r.get("blocs") or []) if isinstance(b, dict) and b.get("reaction")
                   and b.get("annonce") and not NUMEROTE.search(str(b["annonce"])))
    for essai in range(3):      # réponse incomplète ou annonces numérotées : nouvel essai, on garde la meilleure
        r = normal(llm.ask_json(prompt, temperature=0.6 if essai == 0 else 0.4))
        nb = bons(r)
        if (nb, bool(r.get("intro"))) > (bons(j), bool(j.get("intro"))):
            j = r
        if nb == 0:
            print(f"   ? réponse reçue : clés {sorted(r)[:8]}, blocs {len(r.get('blocs') or [])}"
                  + (f", 1er bloc {sorted(r['blocs'][0])[:6]}" if r.get("blocs") else ""))
        if nb >= len(ps) and r.get("intro"):
            break
        print(f"   ! réponse incomplète ou annonces numérotées ({nb}/{len(ps)} bons blocs) : nouvel essai" if essai < 2
              else f"   ! {len(ps) - nb} bloc(s) à revoir : à improviser (marqués dans le script)")
    def _n(b):
        try:
            return int(b.get("n") or 0)
        except (TypeError, ValueError):
            return 0
    blocs = {_n(b): b for b in (j.get("blocs") or []) if isinstance(b, dict)}
    if all(blocs.get(k + 1) for k in range(cib["n"])):
        debut = {"hook": j.get("hook"), "intro": j.get("intro"), "blocs": [blocs[k + 1] for k in range(cib["n"])]}
        print("   prévu — " + rythme.ligne(rythme.temps(cib, debut["hook"], debut["intro"], debut["blocs"])))
        rythme.caler(cib, debut, lang["nom"], llm.ask_json, transcription)
        j["hook"], j["intro"] = debut["hook"], debut["intro"]
    pat = re.compile(re.escape(dec), re.I)
    clean = lambda t: LABELS.sub("", pat.sub("", " ".join(str(t or "").split()))).strip()     # noqa: E731
    for b in blocs.values():    # dernier filet : une annonce encore numérotée est remplacée par le titre du passage
        if NUMEROTE.search(str(b.get("annonce") or "")):
            b["annonce"] = ""
    intro = sansQuemande(clean(j.get("intro")))
    # filet : la mise à distance est TOUJOURS dite une fois — dans la réaction 1 (l'introduction est trop courte pour ça)
    if lang["code"] == "fr" and blocs.get(1) and str(blocs[1].get("reaction") or "").strip() and not re.search(
            r"(?i)v[ée]rifi", " ".join([str(j.get("hook") or ""), intro, str(blocs[1].get("reaction"))])):
        ph_ = re.split(r"(?<=[.!?…])\s+", str(blocs[1]["reaction"]).strip(), maxsplit=1)
        blocs[1]["reaction"] = " ".join([ph_[0], f"Ça vient de {src}, et j'ai aucun moyen de le vérifier."] + ph_[1:]).strip()
    print(f"   sujet retenu : {str(j.get('sujet') or '?')[:150]}")
    nori = [0]
    reference = " ".join([str(info.get("titre") or ""), str(info.get("chaine") or ""), transcription or ""])

    def sur(t):
        r, n2 = sansOrigineInventee(t, reference)
        nori[0] += n2
        return _oral_fr(r) if lang["code"] == "fr" else r
    nje = [0]

    def sur0(t):
        r, n = jeAuteur(t, lang["code"])
        nje[0] += n
        return r
    _sur = sur

    def sur(t):          # noqa: F811  — précédents inventés retirés, puis « je » de l'auteur remis à la 3e personne
        return sur0(_sur(t))
    for b in blocs.values():
        b["reaction"] = oral.finition_orale(oral.phrases_courtes(sur(clean(b.get("reaction")))))
        b["annonce"] = sur0(clean(b.get("annonce")))
    res = {"hook": sur(sansQuemande(clean(j.get("hook")))), "intro": sur(intro), "conclusion": sur(sansQuemande(clean(j.get("conclusion"))))}
    # précédents de la liste sûre mais mal employés (« le Mediator, c'est l'automédication ») : vérifiés en UN appel
    textes = {"hook": res["hook"], "intro": res["intro"], "conclusion": res["conclusion"],
              **{f"r{k}": b["reaction"] for k, b in blocs.items()}}
    npj = precedentsJustes(textes, str(j.get("sujet") or info.get("titre") or ""), reference)
    if npj:
        res.update({k: textes[k] for k in ("hook", "intro", "conclusion")})
        for k, b in blocs.items():
            b["reaction"] = textes[f"r{k}"]
        print(f"   {npj} rapprochement(s) avec une affaire passée retiré(s) : inexact ou hors sujet")
    if lang["code"] == "fr":
        nacc, nres, etat, dit = 0, 0, [False], [False]
        ordre = [(res, "hook"), (res, "intro")] + [(blocs[k], "reaction") for k in sorted(blocs)] + [(res, "conclusion")]
        for d_, k_ in ordre:                       # dans l'ordre où tu le lis : la réserve reste à sa première place
            d_[k_], n_ = uneSeuleReserve(d_[k_], dit); nres += n_
            d_[k_], n_ = accusationsAttribuees(d_[k_], etat); nacc += n_
        if nres:
            print(f"   {nres} réserve(s) répétée(s) retirée(s) (« je peux pas vérifier », « si c'est vrai » : une seule fois par vidéo)")
        if nacc:
            print(f"   {nacc} accusation(s) rattachée(s) à la vidéo commentée (1re fois, ou personne nommée non condamnée)")
    if nori[0]:
        print(f"   {nori[0]} phrase(s) retirée(s) : origine de la vidéo (média, émission) citée sans apparaître dans le titre ni la vidéo")
    if nje[0]:
        print(f"   {nje[0]} « je » de l'auteur de la vidéo remis à la 3e personne (« l'auteur de la vidéo … »)")
    return {"hook": res["hook"], "intro": res["intro"],
            "conclusion": res["conclusion"],
            "blocs": [{"annonce": clean((blocs.get(k + 1) or {}).get("annonce")),
                       "traduction": clean((blocs.get(k + 1) or {}).get("traduction")),
                       "titre": clean((blocs.get(k + 1) or {}).get("titre"))[:70],
                       "reaction": clean((blocs.get(k + 1) or {}).get("reaction"))} for k in range(len(ps))]}


# jamais d'appel « likez / partagez / abonnez-vous », « écrivez X si… », « dans les commentaires » (règle de la chaîne) :
# la phrase qui le porte est retirée
QUEMANDE = re.compile(r"(?i)\b(lik(ez|e)|partag(ez|e)|abonn(ez|e)|abonnement|cloche|commentaires?|écrivez|ecrivez|subscribe|"
                      r"like and|share th|comment below|iscriv|condivid|اشترك|تعليق)")
def _court(t: str, n: int) -> str:
    """Texte raccourci à n caractères au plus, coupé entre deux mots (« … » si coupé)."""
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;: ") + " …"


def sansQuemande(t: str) -> str:
    return " ".join(p for p in re.split(r"(?<=[.!?…؟])\s+", str(t or "")) if p and not QUEMANDE.search(p)).strip()


def run(a, video: str, video_nom: str, out_root: str) -> str:
    """Point d'entrée : écrit les fichiers dans prompter/<date>_commentaire-<vidéo>/ et renvoie ce dossier."""
    t0 = time.time()
    print(f"[1/4] Vidéo commentée : {video_nom}")
    # la vidéo commentée peut être en anglais, en arabe… : sa langue est DÉTECTÉE (jamais forcée) ; ton script, lui,
    # est dans TA langue (choix « langue », auto = français) — passages écoutés en VO, sous-titrés par le Montage
    words, code = transcrire(video, "auto")
    if len(words) < 30:
        raise SystemExit("Transcription de la vidéo commentée vide ou presque : vidéo sans parole ?")
    print(f"   transcription : {len(words)} mots, parole jusqu'à {_fmt(words[-1]['t1'])}")
    if (a.langue or "auto").lower() == "auto":
        a.langue = "fr"
    lang = dict(config.lang_cfg(a.langue, ""))
    lang["video"] = (LANGUE_BRUTE[0] or code or "?")[:2].lower()
    # 🌍 (26/12/2026) LANGUE DIFFÉRENTE DE TON SCRIPT → la vidéo est d'abord TRADUITE (voix off dans ta langue, voix
    # d'origine à peine audible, gros sous-titres en haut) ; le script est écrit d'après CE QU'ON ENTEND dans la version
    # traduite, et le Montage coupe ses extraits dans la version traduite. Même langue : rien ne change.
    TRADUCTION.clear()
    from . import commentaire_short as court
    from . import croise
    etrangere = lang["video"] not in ("?", "") and lang["video"] != lang["code"] and os.getenv("TRADUCTION_AUTO", "oui") != "non"
    # ⚔ (31/12/2026) DEUX VIDÉOS : la 1re est le référentiel, la 2e lui répond point par point. Les extraits choisis sont réunis dans
    # UN fichier, dans l'ordre du script : la suite de la chaîne le traite comme une vidéo commentée ordinaire
    cr, v2 = None, os.getenv("VIDEO_2", "")
    if v2:
        if not os.path.exists(v2):
            raise SystemExit(f"2e vidéo introuvable : {v2}")
        cr = croise.preparer(a, video, video_nom, words, phrases(words), lang, v2, os.getenv("VIDEO_2_NOM") or os.path.basename(v2),
                             lang["video"] if etrangere else "")
        if not cr:
            avis = ("⚠ DEUXIÈME VIDÉO NON UTILISÉE : l'IA n'a trouvé aucun passage qui réponde vraiment à la première (rien n'est inventé). "
                    "Le script commente la première vidéo seule.")
            print("   " + avis)
            if os.getenv("GITHUB_STEP_SUMMARY"):
                open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(f"### {avis}\n\n")
    # 📏 (31/12/2026) VIDÉO LONGUE (jusqu'à plusieurs heures) : l'IA lit TOUTE la transcription et choisit ; seuls les extraits choisis sont
    # traduits et envoyés au Montage (une heure entière à doubler dépasserait les quotas de voix et l'heure de travail du prompteur)
    longue = not cr and words[-1]["t1"] > (croise.LONGUE_VO if etrangere else croise.LONGUE)
    if etrangere and not cr and not longue:
        from . import traduction_video
        src = lang["video"]
        print(f"   🌍 vidéo en « {src} », ton script en « {lang['code']} » : traduction de la vidéo d'abord")
        dbl = os.getenv("VIDEO_DOUBLAGE", "")
        nv, mots_t, n_ph = traduction_video.traduire(video, words, src, lang["code"], phrases, transcrire,
                                                     dbl if dbl and os.path.exists(dbl) else None)
        if len(mots_t) < 30:
            raise SystemExit("Vidéo traduite : transcription vide ou presque — relance le prompteur.")
        TRADUCTION.update({"origine": video_nom, "langue_origine": src, "fichier": nv, "phrases": n_ph,
                           "doublage_youtube": bool(dbl and os.path.exists(dbl))})
        video, video_nom, words = nv, os.path.basename(nv), mots_t
        lang["video"] = lang["code"]          # on écoute maintenant la vidéo dans TA langue : pas de « traduction » à lire
        lang["video_origine"] = src
    S = phrases(words)
    dur_v = words[-1]["t1"]
    print(f"   {len(S)} phrases, {_fmt(dur_v)}, vidéo en « {lang['video']} » → ton script en {lang['nom']}")
    mots = round(a.duree * a.wpm)
    if cr:
        TRADUCTION.update({"origine": video_nom, "langue_origine": "deux vidéos", "fichier": cr["video"], "phrases": 0,
                           "doublage_youtube": False, "croise": cr["paires"]})
        video, video_nom, words, S = cr["video"], cr["nom"], cr["words"], cr["S"]
        lang["video"] = lang["code"]
    if court.actif() and cr:
        return court.video(a, out_root, lang, S, words, cr["ouv"], cr["ps"], cr["info"], video_nom, DECLENCHEUR.get(lang["code"], DECLENCHEUR["fr"]),
                           TRADUCTION, t0, cr)
    if court.actif():       # ⚡ SHORT : ouverture choc + un passage, script d'une minute, montage 9:16
        print("[2/4] Short : choix de l'ouverture choc et du passage le plus fort…")
        ouv, ps = choisir(S, lang, court.PASSAGES_MAX, a.these, une_ouverture=True)
        if longue:
            ouv = dict(court.raccourcir(ouv, words, court.OUV_MAX), suite=[])
            ps = [court.raccourcir(p, words, court.PASSAGE_MAX) for p in ps[:court.PASSAGES_MAX]]
            video, video_nom, words, S = croise.reunir(video, video_nom, words, S, ouv, ps, lang, etrangere, TRADUCTION)
        return court.video(a, out_root, lang, S, words, ouv, ps, infos_video(TRADUCTION.get("origine") or video_nom),
                           video_nom, DECLENCHEUR.get(lang["code"], DECLENCHEUR["fr"]), TRADUCTION, t0)
    n = max(4, min(14, round(a.duree / 2)))           # ≈ un passage toutes les 2 min de ton commentaire
    n = min(n, max(3, round(dur_v / 35)))              # …mais jamais plus que la vidéo commentée n'en contient de forts
                                                       # (vidéo de 3 min : 5 au plus — sinon blagues et apartés y passent)
    if cr:                                             # deux vidéos croisées : déjà choisi, vérifié et limité
        ouv, ps = cr["ouv"], cr["ps"]
    else:
        print(f"[2/4] Choix de l'ouverture et de {n} passages…")
        ouv, ps = choisir(S, lang, n, a.these)
    # RÈGLES YOUTUBE (contenu réutilisé / droits d'auteur) : TON commentaire doit dominer, les extraits restent courts.
    #  • ouvertures enchaînées : 30 s au total au plus (la 1re, la plus forte, est toujours gardée) ;
    #  • tous les extraits réunis : au plus 25 % de la durée de ton commentaire (les derniers passages sautent sinon).
    suite, tot = [], ouv["end"] - ouv["start"]
    for o in ouv.get("suite") or []:
        if tot + (o["end"] - o["start"]) <= OUV_MAX_TOTAL:
            suite.append(o); tot += o["end"] - o["start"]
        else:
            print(f"   ouverture {_fmt(o['start'])} écartée : plus de {OUV_MAX_TOTAL:.0f} s d'extraits d'affilée (règles YouTube)")
    ouv["suite"] = suite if not cr else ouv.get("suite") or []
    cap = float("inf") if cr else max(60.0, EXTRAITS_MAX_PART * a.duree * 60)
    while len(ps) > 3 and tot + sum(p["end"] - p["start"] for p in ps) > cap:   # 3 gardés : un extrait par minute au début
        x = ps.pop()
        print(f"   passage {_fmt(x['start'])} écarté : extraits > {EXTRAITS_MAX_PART:.0%} de ton commentaire (règles YouTube)")
    while len(ps) > 1 and tot + sum(p["end"] - p["start"] for p in ps) > cap * 1.25:
        x = ps.pop()
        print(f"   passage {_fmt(x['start'])} écarté : extraits > {EXTRAITS_MAX_PART:.0%} de ton commentaire (règles YouTube)")
    print(f"   {1 + len(ouv.get('suite') or [])} ouverture(s) choc : " + ", ".join(f"{_fmt(o['start'])} ({o['end'] - o['start']:.0f} s)" for o in [ouv] + list(ouv.get("suite") or []))
          + f" — {len(ps)} passage(s) vérifié(s)")
    if longue:
        video, video_nom, words, S = croise.reunir(video, video_nom, words, S, ouv, ps, lang, etrangere, TRADUCTION)
    # citation célèbre d'ouverture choisie AVANT d'écrire : sa longueur compte dans les 30 premières secondes (donc courte)
    ctx = {"sujet": f"{os.path.splitext(video_nom)[0]} — {ouv.get('titre', '')}", "these": a.these or "", "lang": lang,
           "points": [{"intitule": p["titre"]} for p in ps], "citation_mots_max": 14}
    try:
        cit = structure.citation(ctx)
    except Exception as e:
        print(f"   ! citation d'ouverture impossible ({str(e)[:60]})")
        cit = None
    cit_txt = structure.citation_text(cit, lang["code"]) if cit else ""
    print("[3/4] Écriture de tes annonces et réactions…")
    info = cr["info"] if cr else infos_video(TRADUCTION.get("origine") or video_nom)   # titre / chaîne : d'après le nom d'ORIGINE (id YouTube)
    print(f"   vidéo : « {info['titre'][:100]} »" + (f" — chaîne « {info['chaine']} »" if info.get("chaine") else " — chaîne inconnue"))
    tx = ecrire(lang, a.style, a.these, ouv, ps, mots, info, " ".join(x["text"] for x in S), a.wpm,
                len(cit_txt.split()), cr)
    tx.update(ouverture.corriger({"hook": tx.get("hook") or "", "intro": tx.get("intro") or ""}, lang["code"], lang["nom"], llm.ask_json, a.wpm,
                                 " / ".join(f"{b.get('titre') or ''} : {b.get('annonce') or ''}" for b in tx["blocs"])), tours=1)[0])
    reste = 0                           # tes phrases : jamais « nous / notre / nos » (la traduction, elle, reste fidèle)
    for o, k in [(tx, "hook"), (tx, "intro"), (tx, "conclusion")] + [(bl, x) for bl in tx["blocs"] for x in ("annonce", "reaction")]:
        if o.get(k):
            o[k], r = hors_contexte.corriger(o[k], lang["code"], llm.ask_json)
            reste += r
    if reste:
        print(f"   ! {reste} « nous / notre / nos » restant(s) dans tes phrases (réécriture IA refusée) — relis-les")
    from . import passages               # 🔥 hook, réactions et conclusion notés, réécrits s'ils sont mous (01/01/2027) — avant la vérification des faits
    try:
        passages.commentaire(tx, " ".join(x["text"] for x in S), lang["nom"], llm.ask_json)
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! passages forts ignorés ({str(e)[:80]})")
    from . import verif_commentaire      # ✅ faits ajoutés vérifiés sur le web avant le prompteur (28/12/2026)
    faits = verif_commentaire.relire_tx(tx, " ".join(p["citation"] for p in [ouv, *(ouv.get("suite") or []), *ps]) + "\n" + " ".join(x["text"] for x in S), lang, llm)
    if cr:
        croise.a_vous_de_juger(ps, tx["blocs"], lang["code"])
    for p, b in zip(ps, tx["blocs"]):   # titre réécrit d'après le passage FINAL (bornes vérifiées) : toujours fidèle
        if b.get("titre"):
            p["titre"] = b["titre"]
    dec = DECLENCHEUR.get(lang["code"], DECLENCHEUR["fr"])
    DEC = dec.upper()
    # --- citation célèbre d'ouverture (réelle, vérifiée, sinon liste sûre), comme les lives ; puis hook de feu, accueil de
    # la chaîne, décor, passages, verdict et signature
    ch = structure.chaine(lang["code"])
    # ⏱ rythme mesuré sur le texte FINAL (après toutes les corrections) : 30 s, 1 min, 1 min 30 de ta parole
    cib = rythme.cibles(len(ps), a.wpm, len(cit_txt.split()))
    ouverture.commentaire(tx, lang["code"], lang["nom"], llm.ask_json, a.wpm)      # ⏱ jamais d'ouverture faible : recontrôlée APRÈS toutes les corrections
    ts = rythme.caler(cib, tx, lang["nom"], llm.ask_json, " ".join(x["text"] for x in S), tours=1, couper=True)
    if ouverture.defauts(f"{tx.get('hook') or ''}\n{tx.get('intro') or ''}", lang["code"], a.wpm):      # le calage a pu couper la promesse : reposée sans IA
        ouverture.commentaire(tx, lang["code"], lang["nom"], None, a.wpm)
        ts = rythme.temps(cib, tx.get("hook"), tx.get("intro"), tx["blocs"])
    k_acc = rythme.rang_accueil(ps, tx, cib)
    tete = ouverture.choc_puis_citation(tx.get("hook") or "", cit_txt)      # le fait d'abord, la citation juste après
    # --- texte du prompteur
    L = [x for t in tete if t for x in (t, "")] + [tx["intro"] or "", ""]
    ann = [f"# Commentaire : {video_nom}", ""] + [f"**OUVERTURE CHOC {k + 1}** ({_fmt(o['start'])}) : « {o['citation']} »"
                                               for k, o in enumerate([ouv] + list(ouv.get("suite") or []))] + ["",
           "## Hook, citation", "", *[t for t in tete if t], "", "## Décor", "", tx["intro"], ""]
    for k, (p, b) in enumerate(zip(ps, tx["blocs"])):
        L += [b["annonce"] or f"{p['titre']}.", "", f"🎬 {DEC} !", "", (f"[ ne pas lire — on entend (VO) : « {_court(p['citation'], 320)} » — en clair : « {_court(b['traduction'], 360)} » ]"
                 if b.get("traduction") else f"[ ne pas lire — on entend{' (' + p['source'] + ')' if p.get('source') else ''} : « {_court(p['citation'], 320)} » ]"), "",
              b["reaction"] or "[ ta réaction, librement ]", ""]
        if k == k_acc and ch.get("accueil"):      # accueil après la 3e réaction : jamais dans les 90 premières secondes
            L += [ch["accueil"], ""]
            ann_accueil = ch["accueil"]
        else:
            ann_accueil = ""
        ann += [f"## {k + 1}. {p['titre']}  ({_fmt(p['start'])} → {_fmt(p['end'])}, {p['end'] - p['start']:.0f} s)", "",
                b["annonce"], "", f"> 🎬 **{DEC} !** — « {p['citation']} »" + (f"\n>\n> *{b['traduction']}*" if b.get("traduction") else ""), "", b["reaction"], ""] + ([ann_accueil, ""] if ann_accueil else [])
    L += [tx["conclusion"] or ""] + (["", ch["signature"]] if ch.get("signature") else [])
    ann += ["## Conclusion", "", tx["conclusion"]] + ([ "", ch["signature"]] if ch.get("signature") else [])
    txt = "\n".join(L).strip() + "\n"
    ligne = rythme.ligne(ts)
    print("   " + ligne)
    ann[1:1] = ["", ligne, ""]
    # --- contrôle : exactement un « écoutez ça » par passage (le Montage s'y fie)
    n_dec = len(re.findall(re.escape(DEC), txt))
    if n_dec != len(ps):
        raise SystemExit(f"Contrôle : {n_dec} « {dec} » dans le script pour {len(ps)} passages — script refusé.")
    nom = re.sub(r"[^\w-]+", "-", os.path.splitext(video_nom)[0])[:40].strip("-") or "video"
    d = os.path.join(out_root, time.strftime("%Y-%m-%d_%Hh%M") + f"_commentaire-{nom}")
    os.makedirs(d, exist_ok=True)
    # 1re ligne « ▶ 🎙 COMMENTAIRE » (jamais lue par le Prompteur) : lu jusqu'au bout, le Prompteur lance tout seul l'envoi de ton
    # enregistrement (caméra du téléphone) → fond vert si besoin → Montage en mode commentaire (24/12/2026)
    tete = {"ar": "▶ 🎙 COMMENTAIRE · اقرأ حتى النهاية : تسجيلك يذهب وحده إلى المونتاج",
            }.get(lang["code"], "▶ 🎙 COMMENTAIRE · lis jusqu'au bout : ton enregistrement (caméra du téléphone) part tout seul au montage")
    from . import conformite                     # ✅ conformité finale (27/12/2026) : jamais d'invitation d'ado
    txt, n_conf = conformite.nettoyer(txt)
    try:
        from . import charte
        charte.verifier(txt, lang["code"], d, genre="commentaire")
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        print(f"   ! contrôle charte ignoré ({str(e)[:80]})")
    if n_conf:
        print(f"   conformité : {n_conf} phrase(s) retirée(s) ou raccourcie(s)")
    if not faits["ok"]:
        tete += "\n\n" + verif_commentaire.ALERTE.get(lang["code"], verif_commentaire.ALERTE["fr"])
    open(os.path.join(d, "script_teleprompter.txt"), "w", encoding="utf-8").write(tete + "\n\n" + txt)
    open(os.path.join(d, "verification.md"), "w", encoding="utf-8").write(verif_commentaire.rapport(faits))
    open(os.path.join(d, "script_annote.md"), "w", encoding="utf-8").write("\n".join(ann) + "\n")
    data = {"version": 1, "video": video_nom, "langue": lang["code"], "declencheur": dec,
            "ouverture": {k: ouv[k] for k in ("start", "end", "titre", "citation")},
            # 1 à 3 ouvertures choc (du plus fort au moins fort) : le montage les enchaîne toutes au début, dans cet ordre
            "ouvertures": [{k: o[k] for k in ("start", "end", "titre", "citation", "source") if k in o} for o in [ouv] + list(ouv.get("suite") or [])],
            "passages": [{"n": k + 1, **{x: p[x] for x in ("start", "end", "titre", "citation")}, **({"source": p["source"]} if p.get("source") else {}),
                          "annonce": tx["blocs"][k]["annonce"]} for k, p in enumerate(ps)],
            "script": txt,      # le texte lu : les montages calent chaque extrait dessus, même si « écoutez ça » est mal entendu
            "transcription": words}
    json.dump(data, open(os.path.join(d, "passages.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"mode": "commentaire", "video": video_nom, "duree": a.duree, "langue": lang["code"]},
              open(os.path.join(d, "requete.json"), "w", encoding="utf-8"), ensure_ascii=False)
    if TRADUCTION:       # le workflow dépose la vidéo traduite dans Drive montage-joints (le Montage coupe là-dedans)
        json.dump(dict(TRADUCTION, fichier_nom=video_nom), open(os.path.join(d, "video_traduite.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    est = len(txt.split()) / a.wpm
    msg = (f"**Commentaire de « {video_nom} »**\n\nScript : {len(txt.split())} mots ≈ {est:.1f} min de parole "
           f"+ {sum(p['end'] - p['start'] for p in ps) / 60:.1f} min de passages · {len(ps)} « {dec} » · "
           f"ouverture choc à {_fmt(ouv['start'])} · {round(time.time() - t0)} s"
           + "\n\n" + ligne
           + (f"\n\n🌍 Vidéo d'origine en « {TRADUCTION['langue_origine']} » (« {TRADUCTION['origine']} ») : TRADUITE avant le script "
              f"({'doublage YouTube' if TRADUCTION.get('doublage_youtube') else 'voix off Gemini'}, voix d'origine à peine audible, "
              f"gros sous-titres en haut) → script écrit d'après la version traduite, extraits coupés dedans."
              if TRADUCTION and not cr and not longue else "")
           + (f"\n\n📏 Vidéo longue ({_fmt(dur_v)}) : lue en entier, seuls les {TRADUCTION['extraits']} extraits choisis sont "
              + ("traduits (voix off + sous-titres) et " if etrangere else "") + "envoyés au Montage. Moments dans la vidéo d'origine : "
              + ", ".join(_fmt(p["source_start"]) for p in ps) if longue else "")
           + ("\n\n⚔ DEUX VIDÉOS CROISÉES — " + cr["plan"]["comp"].get("rapport", "") + "".join(
               f"\n- {_fmt(p['p1']['source_start'])} (1re vidéo)" + (f" ↔ {_fmt(p['p2']['source_start'])} (2e vidéo) : **{'à vous de juger' if p['lien'] == 'meme_affaire' else p['lien'].replace('_', ' ')}** — {p['pourquoi']}"
                                                                   if p["p2"] else " : pas de réponse solide dans la 2e vidéo, commenté seul")
               for p in cr["plan"]["points"]) if cr else "")
           + (f"\n\nIA utilisées : {llm.usage()}" if llm.usage() else ""))
    print("[4/4] " + msg.replace("**", ""))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(msg + "\n")
    return d
