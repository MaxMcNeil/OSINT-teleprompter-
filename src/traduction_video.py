"""TRADUCTION AUTOMATIQUE DE LA VIDÉO COMMENTÉE (26/12/2026) — seulement quand sa langue ≠ la langue de TON script.

Pourquoi : tu cites ce qu'on ENTEND dans l'extrait monté. Vidéo italienne + script français → la vidéo est d'abord doublée
en français, puis le script est écrit d'après CE doublage, et le Montage coupe ses extraits dans CETTE vidéo doublée :
ce que tu annonces = mot pour mot ce que le public entend. Même langue → rien ne change (traitement classique).

Ce que produit ce module (une vidéo, même format, même durée, même cadence que l'originale) :
  • VOIX OFF dans la langue du script, phrase par phrase, calée sur le moment où la personne parle ; voix d'homme pour un
    homme, de femme pour une femme (Gemini écoute la vidéo), une voix différente par personne ;
  • la VOIX D'ORIGINE reste à peine audible dessous (on sent la vraie personne, on comprend la traduction) ;
  • GROS SOUS-TITRES blancs, contour noir, dans un BANDEAU EN HAUT : l'image est réduite dessous, rien n'est caché, jamais
    sur le visage ; lisibles sur téléphone ;
  • métadonnée « sous-titres incrustés » : le Montage n'ajoute pas une 2e couche de sous-titres.
Doublage YouTube disponible (piste audio officielle dans ta langue) : il remplace la voix de synthèse (aucun appel de voix).

Qualité d'abord (règle de la chaîne) : traduction ET voix par Gemini (clé payante). Si Gemini est indisponible, le run
S'ARRÊTE avec un message clair (tu relances plus tard) — jamais de voix ou de traduction de secours médiocre."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from . import llm

SR = 24000                      # voix Gemini : PCM 16 bits mono 24 kHz
VOL_ORIGINE = float(os.getenv("TRAD_VOL_ORIGINE", "0.10"))   # voix d'origine « à peine audible » (≈ −20 dB)
TEMPO_MAX = 1.18                # au-delà, la phrase est raccourcie (nouvel appel), jamais une voix « accélérée »
TEMPO_ABSOLU = 1.3
BLOC_MAX = 8.0                  # (30/12) un bloc de voix : 8 s au plus, jamais par-dessus une vraie pause (avant : 16 s → la
PAUSE = 0.28                    # voix off dérivait des lèvres) ; PAUSE = silence de la personne qui sépare deux blocs
TEMPO_LENT = 0.90               # voix plus courte que la parole : ralentie un peu, pour finir avec la personne
# caractères que la voix Gemini dit par seconde à débit vif (mesuré le 26/12 : 14,5 était trop → 34 phrases sur 62 accélérées)
CPS = {"fr": 12.0, "en": 12.5, "it": 12.5, "es": 12.5, "de": 11.5, "pt": 12.5, "ar": 10.0}
NOMS = {"fr": "français", "en": "anglais", "it": "italien", "es": "espagnol", "de": "allemand", "pt": "portugais",
        "ar": "arabe"}
VOIX = {"h": ["Charon", "Orus", "Fenrir", "Iapetus", "Algenib"], "f": ["Kore", "Aoede", "Leda", "Despina", "Callirrhoe"]}
_TTS = [None]       # liste des modèles de voix (remplie au 1er appel)


def _run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, timeout=kw.pop("timeout", 1800), **kw)


def _probe(path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:"
                        "stream_side_data=rotation:format=duration", "-of", "json", path],
                       capture_output=True, text=True, timeout=120)
    j = json.loads(r.stdout or "{}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), {})
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = 0
    for sd in v.get("side_data_list") or []:
        rot = int(float(sd.get("rotation") or 0))
    if abs(rot) in (90, 270):
        w, h = h, w
    try:
        n, d = (v.get("r_frame_rate") or "30/1").split("/")
        fps = float(n) / float(d) if float(d) else 30.0
    except Exception:  # noqa: BLE001
        fps = 30.0
    return {"w": w, "h": h, "fps": fps if 10 <= fps <= 61 else 30.0,
            "dur": float((j.get("format") or {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in j.get("streams", []))}


# ------------------------------------------------------------------ 1. traduction (Gemini écoute l'audio)
def _audio_pour_gemini(video, tmp) -> bytes | None:
    p = os.path.join(tmp, "ecoute.mp3")
    try:
        _run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "24k", p])
        b = open(p, "rb").read()
        return b if len(b) < 15 * 1024 * 1024 else None      # requête directe : < 20 Mo (vidéo de plus de ~1 h : texte seul)
    except Exception:  # noqa: BLE001
        return None


def _consigne(tgt, src):
    ar = ("\n- ARABE : arabe parlé simple et clair (comme un doublage d'information), jamais littéraire ampoulé, jamais un "
          "dialecte marqué ; AUCUN mot en lettres latines : noms propres, sigles et marques écrits en lettres arabes comme "
          "ils se prononcent.") if tgt == "ar" else ""
    return f"""Tu es traducteur-adaptateur de DOUBLAGE professionnel. Vidéo en « {src} » → voix off en {NOMS.get(tgt, tgt)}.
Règles :
- FIDÈLE au sens, au ton et à la force des propos (accusations, chiffres, noms, insultes rapportées : rien d'adouci, rien
  d'ajouté, rien d'inventé). C'est une citation : on ne commente pas, on ne résume pas.
- PARLÉ, naturel, comme on le dirait vraiment à voix haute ; phrases complètes.
- LONGUEUR : chaque phrase doit tenir dans sa durée (\"max\" = nombre de caractères au plus). Si besoin, condense sans
  perdre l'information.
- Une phrase longue peut être découpée en MORCEAUX aux pauses de la personne (un morceau sans point final continue dans le
  suivant) : traduis morceau par morceau ; lus à la suite, ils forment une phrase naturelle, sans répétition.
- Noms propres, lieux, sigles : exacts.{ar}"""


def traduire_textes(segs, tgt, src, audio: bytes | None) -> list:
    """[{i, trad, genre, loc}] — une seule demande (par paquets de 80 phrases pour les longues vidéos)."""
    from google.genai import types
    out = {}
    for k in range(0, len(segs), 80):
        lot = segs[k:k + 80]
        demande = [{"i": s["i"], "debut": round(s["t0"], 1), "duree_s": round(s["t1"] - s["t0"], 1),
                    "max": max(12, int((s["t1"] - s["t0"]) * CPS.get(tgt, 14) * 1.05)), "texte": s["text"]} for s in lot]
        prompt = (_consigne(tgt, src) + "\n" + ("""- Tu ENTENDS l'audio joint : pour chaque phrase, \"genre\" = \"h\" ou \"f\" (la voix qui la dit) et
  \"loc\" = numéro de la personne qui parle (0, 1, 2… la même personne garde le même numéro dans toute la vidéo).
""" if audio else """- Pas d'audio : \"genre\" et \"loc\" d'après le contexte (\"h\" et 0 si on ne sait pas).
""") + f"""Phrases (transcription horodatée) :
{json.dumps(demande, ensure_ascii=False)}
Réponds UNIQUEMENT en JSON : [{{"i": 0, "trad": "...", "genre": "h", "loc": 0}}, …] — une entrée par phrase, toutes.""")
        contenu = ([types.Part.from_bytes(data=audio, mime_type="audio/mp3"), prompt] if audio else prompt)
        rep = None
        for _ in range(3):
            try:
                rep = llm.parse_json(llm.text(llm.ask(contenu, temperature=0.2, json_mode=True, gemini_d_abord=True)))
            except ValueError:
                rep = None
            if isinstance(rep, dict):
                rep = rep.get("phrases") or rep.get("items") or next((v for v in rep.values() if isinstance(v, list)), None)
            if isinstance(rep, list) and sum(1 for x in rep if isinstance(x, dict) and str(x.get("trad") or "").strip()) \
                    >= 0.9 * len(lot):
                break
            print("   ! traduction incomplète : nouvel essai")
            rep = None
        if rep is None:
            raise SystemExit("Traduction de la vidéo commentée impossible (Gemini n'a pas rendu une traduction complète) : "
                             "relance le prompteur un peu plus tard. Rien de médiocre n'a été produit.")
        for x in rep:
            if isinstance(x, dict) and str(x.get("trad") or "").strip():
                try:
                    out[int(x["i"])] = {"trad": str(x["trad"]).strip(), "genre": "f" if str(x.get("genre", "h"))[:1].lower() == "f" else "h",
                                        "loc": int(x.get("loc") or 0)}
                except (KeyError, TypeError, ValueError):
                    continue
    return [dict(s, **out[s["i"]]) for s in segs if s["i"] in out]


def raccourcir(items, tgt) -> dict:
    """Phrases trop longues pour leur créneau : une version plus courte (même sens), en une demande."""
    demande = [{"i": x["i"], "max": x["max"], "texte": x["trad"]} for x in items]
    rep = llm.ask_json(_consigne(tgt, tgt) + f"""
Ces phrases de doublage sont TROP LONGUES pour leur créneau. Réécris chacune en {NOMS.get(tgt, tgt)} en \"max\" caractères au
plus, même sens, même force, rien d'inventé :
{json.dumps(demande, ensure_ascii=False)}
Réponds UNIQUEMENT en JSON : [{{"i": 0, "trad": "..."}}, …]""", temperature=0.2)
    if isinstance(rep, dict):
        rep = next((v for v in rep.values() if isinstance(v, list)), [])
    return {int(x["i"]): str(x["trad"]).strip() for x in rep or [] if isinstance(x, dict) and str(x.get("trad") or "").strip()}


# ------------------------------------------------------------------ 1b. le rythme de la personne
def silences(video) -> list:
    """[(début, fin)] des vraies pauses, mesurées sur le son (bande de la voix, seuil calé sur le volume de la vidéo)."""
    try:
        b = "highpass=f=180,lowpass=f=4000"

        def ff(af):
            return subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", video, "-vn", "-af", af, "-f", "null", "-"],
                                  capture_output=True, text=True, timeout=900).stderr
        moy = float(re.search(r"mean_volume:\s*(-?[\d.]+)", ff(b + ",volumedetect")).group(1))
        r = ff(f"{b},silencedetect=n={max(-60, moy - 14):.1f}dB:d={PAUSE}")
        d = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", r)]
        f = [float(x) for x in re.findall(r"silence_end:\s*(-?[\d.]+)", r)]
        return [(max(0.0, x), y) for x, y in zip(d, f + [1e9] * (len(d) - len(f)))]
    except Exception:  # noqa: BLE001 - confort : sans mesure, les horaires des mots suffisent
        return []


def au_rythme(words, segs, sil) -> list:
    """Phrases recoupées aux VRAIES pauses de la personne et recalées sur l'instant où elle reprend la parole."""
    def pause(a, b):              # trou dans les horaires des mots, ou silence mesuré entre les deux
        if b["t0"] - a["t1"] >= PAUSE + 0.1:
            return True
        m0, m1 = (a["t0"] + a["t1"]) / 2, (b["t0"] + b["t1"]) / 2
        return any(min(m1, y) - max(m0, x) >= PAUSE * 0.8 for x, y in sil)
    out = []
    for s in segs:
        mots = [w for w in words if w["t0"] >= s["t0"] - 0.01 and w["t1"] <= s["t1"] + 0.01]
        if s["t1"] - s["t0"] <= 4.0 or len(mots) < 6:
            out.append(dict(s))
            continue
        cur, lots = [mots[0]], []
        for a, b in zip(mots, mots[1:]):
            if len(cur) >= 3 and a["t1"] - cur[0]["t0"] >= 1.6 and mots[-1]["t1"] - b["t0"] >= 1.4 and pause(a, b):
                lots.append(cur)
                cur = []
            cur.append(b)
        lots.append(cur)
        if len(lots) == 1:
            out.append(dict(s))
        else:
            out += [{"i": 0, "t0": x[0]["t0"], "t1": x[-1]["t1"],
                     "text": re.sub(r"\s+([,.;:!?؟،])", r"\1", " ".join(w["w"] for w in x))} for x in lots]
    for i, s in enumerate(out):
        s["i"] = i
        e = next((y for x, y in sil if s["t0"] - 0.35 <= y <= s["t0"] + 0.6 and y < s["t1"] - 0.3), None)
        if e is not None and (i == 0 or e >= out[i - 1]["t1"] - 0.6):
            s["t0"] = round(e, 3)
    return out


# ------------------------------------------------------------------ 2. voix (Gemini TTS)
_VERROU = __import__("threading").Lock()
_API = "https://generativelanguage.googleapis.com/v1beta"


def _modeles_tts() -> list:
    """Modèles de voix Gemini disponibles pour la clé, du meilleur choix au moins bon (appel REST v1beta, comme la doc)."""
    with _VERROU:
        if _TTS[0] is not None:
            return _TTS[0]
        import requests
        forced = os.getenv("GEMINI_TTS_MODEL", "").strip()
        found = []
        try:
            tok = ""
            for _ in range(10):
                r = requests.get(f"{_API}/models", params={"key": llm.keys()[0], "pageSize": 200, "pageToken": tok}, timeout=60)
                j = r.json()
                for m in j.get("models") or []:
                    n = str(m.get("name") or "").replace("models/", "")
                    if "tts" in n and "generateContent" in (m.get("supportedGenerationMethods") or []):
                        found.append(n)
                tok = j.get("nextPageToken") or ""
                if not tok:
                    break
        except Exception as e:  # noqa: BLE001
            print(f"   ! liste des voix indisponible ({str(e)[:80]})")

        def rang(n):   # la plus récente d'abord ; flash (rapide, quotas larges) avant pro ; stable avant preview
            v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
            return ("lite" in n, -(float(v.group(1)) if v else 0), "pro" in n, "preview" in n, n)   # jamais « lite » d'abord
        found.sort(key=rang)
        liste = ([forced] if forced else []) + [m for m in found if m != forced]
        for d in ("gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"):
            if d not in liste:
                liste.append(d)
        _TTS[0] = liste
        print(f"   modèles de voix : {', '.join(liste)}")
        return liste


def _style(tgt, genre):
    return {"fr": "Lis comme un doublage de reportage d'information, débit vif, ton direct et engagé, naturel :",
            "ar": "اقرأ بصوت مذيع دبلجة تقارير إخبارية، بإيقاع سريع ونبرة مباشرة وطبيعية:",
            "it": "Leggi come il doppiaggio di un servizio giornalistico, ritmo vivace, tono diretto e naturale:",
            "en": "Read like the voice-over of a news report, brisk pace, direct and natural tone:"}.get(
        tgt, "Read like the voice-over of a news report, brisk pace, direct and natural tone:")


_MORTS = set()
_VUS = set()
_FORMAT = {}        # modèle → rang de la demande acceptée
MODELE_DE = {}      # texte → modèle de voix qui l'a dit (pour garder UNE seule voix dans toute la vidéo)


def _note(modele, msg):
    """Première erreur de chaque sorte, par modèle : visible dans le run (diagnostic), sans inonder le journal."""
    k = (modele, msg[:40])
    if k not in _VUS:
        _VUS.add(k)
        print(f"   ! voix {modele} : {' '.join(msg.split())[:260]}")


def _verbatim(modele) -> bool:
    """Gemini 3.8 et plus : le champ « text » est lu MOT POUR MOT (doc Google) ; le style va dans speech_metadata.
    31/12/2026 : la consigne était dans le texte → la voix disait « Lis comme un doublage de reportage… » dans la vidéo."""
    m = re.search(r"gemini-(\d+)(?:\.(\d+))?", modele)
    return bool(m) and (int(m.group(1)), int(m.group(2) or 0)) >= (3, 8)


def _demandes(modele, texte, tgt) -> list:
    """Les demandes possibles pour ce modèle, de la meilleure à la plus simple : (morceau, format de la voix)."""
    if _verbatim(modele):
        t = re.sub(r"[<>]", " ", texte)                       # <…> = effets sonores pour ce modèle
        style = {"style": "news report voice-over, brisk pace, direct, natural"}
        return [({"text": t, "speech_metadata": style}, "voice"), ({"text": t, "speech_metadata": style}, "prebuilt"), ({"text": t}, "prebuilt")]
    return [({"text": f"{_style(tgt, '')} {texte}"}, "prebuilt"),
            ({"text": f"Read aloud exactly, word for word, without adding anything:\n{texte}"}, "prebuilt"), ({"text": texte}, "prebuilt")]


def _pcm(d: bytes) -> bytes:
    """Le modèle 3.8 rend un fichier WAV, les autres du son brut : toujours du son brut 24 kHz mono 16 bits."""
    if d[:4] != b"RIFF":
        return d
    import io
    import wave
    try:
        with wave.open(io.BytesIO(d)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (SR, 1, 2):
                return w.readframes(w.getnframes())
    except (wave.Error, EOFError):                             # longueurs non renseignées (flux) : tout ce qui suit « data »
        k = d.find(b"data")
        return d[k + 8:] if k > 0 else d[44:]
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "-ar", str(SR), "-ac", "1", "pipe:1"], input=d, capture_output=True, timeout=60)
    return r.stdout or d[44:]


def _bavarde(pcm: bytes, texte: str, tgt: str) -> bool:
    """La voix dure bien plus longtemps que le texte : elle a lu autre chose (consigne, commentaire)."""
    return len(pcm) / 2 / SR > 3.0 + 1.9 * len(texte) / CPS.get(tgt, 12.0)


def dire(texte, voix, tgt) -> bytes:
    """PCM 24 kHz mono 16 bits (API REST v1beta, format de la doc Gemini TTS ; coût compté par cout_ia).
    • modèle refusé (400/403/404) ou quota du JOUR atteint → écarté, modèle suivant tout de suite ;
    • réponse sans audio (le modèle a « répondu » au lieu de lire) → consigne reformulée, puis modèle suivant pour CETTE phrase ;
    • quota à la minute / surcharge → pause puis nouvel essai ;
    • tout épuisé → arrêt clair (jamais de voix de secours)."""
    import base64
    import requests
    dernier, attente, sans_audio = "", 0, {}
    for essai in range(16):
        vivants = [m for m in _modeles_tts() if m not in _MORTS and sans_audio.get(m, 0) < 3]
        if not vivants:
            break
        modele = vivants[0]
        dem = _demandes(modele, texte, tgt)
        rang = min(max(sans_audio.get(modele, 0), _FORMAT.get(modele, 0)), len(dem) - 1)
        part, fmt = dem[rang]
        corps = {"contents": [{"role": "user", "parts": [part]}],
                 "generationConfig": {"responseModalities": ["AUDIO"],
                                      "speechConfig": {"voiceConfig": {"voice": voix} if fmt == "voice" else {"prebuiltVoiceConfig": {"voiceName": voix}}}}}
        try:
            r = requests.post(f"{_API}/models/{modele}:generateContent", params={"key": llm.keys()[0]}, json=corps,
                              timeout=180)
            if r.status_code == 200:
                j, bavard = r.json(), False
                for c in j.get("candidates") or []:
                    for p in (c.get("content") or {}).get("parts") or []:
                        d = (p.get("inlineData") or p.get("inline_data") or {}).get("data")
                        if d:
                            son = _pcm(base64.b64decode(d))
                            if _bavarde(son, texte, tgt):
                                bavard = True
                                continue
                            MODELE_DE[texte] = modele
                            return son
                if bavard:
                    dernier = "voix bien plus longue que le texte (elle a lu autre chose) : refusée, redemandée autrement"
                    _note(modele, dernier)
                    sans_audio[modele] = sans_audio.get(modele, 0) + 1
                    continue
                fin = ",".join(str(c.get("finishReason")) for c in j.get("candidates") or []) or str(j.get("promptFeedback"))[:80]
                dernier = f"réponse sans audio ({fin})"
                _note(modele, dernier)
                sans_audio[modele] = sans_audio.get(modele, 0) + 1
                continue
            dernier = f"{r.status_code} {r.text[:300]}"
            if r.status_code == 402 or re.search(r"credits? (are )?depleted|prepayment|BILLING_DISABLED|billing (is |has been )?(not enabled|disabled)", r.text, re.I):
                if llm.mode_payant():
                    llm._payante_refusee()
            if r.status_code == 400 and rang + 1 < len(dem) and _verbatim(modele):       # format refusé : le suivant, pour tout le run
                _note(modele, dernier)
                _FORMAT[modele] = max(_FORMAT.get(modele, 0), rang + 1)
                continue
            if r.status_code in (400, 403, 404) or (r.status_code == 429 and re.search(r"PerDay|per day", r.text, re.I)):
                _note(modele, dernier)
                with _VERROU:
                    if modele not in _MORTS:
                        _MORTS.add(modele)
                        print(f"   ! voix {modele} écartée pour ce run : modèle suivant")
                continue
            _note(modele, dernier)
        except Exception as e:  # noqa: BLE001
            dernier = str(e)
        attente += 1
        time.sleep(min(40, 4 * 2 ** min(attente, 4)))
    raise SystemExit(f"Voix off de la traduction impossible (Gemini TTS : {dernier[:200]}). Relance le prompteur plus tard "
                     "(quota journalier ? facturation ?) — rien de médiocre n'a été produit.")


def _nettoyer_et_caler(pcm: bytes, creneau: float, tmp: str, k: int, parole: float = 0.0) -> tuple[bytes, float]:
    """Silences de début/fin retirés ; accélération douce si besoin. → (pcm, tempo appliqué)."""
    a, b = os.path.join(tmp, f"v{k}.raw"), os.path.join(tmp, f"v{k}b.raw")
    open(a, "wb").write(pcm)
    trim = ("silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.03,areverse,"
            "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.06,areverse")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", a, "-af", trim,
          "-f", "s16le", "-ar", str(SR), "-ac", "1", b])
    pcm = open(b, "rb").read()
    dur = len(pcm) / 2 / SR
    tempo = 1.0
    if creneau > 0.3 and dur > creneau:
        tempo = min(TEMPO_ABSOLU, dur / creneau)
    elif parole > 1.2 and 0.3 < dur < parole * 0.95:       # elle finirait avant la personne : un peu plus posée
        tempo = max(TEMPO_LENT, dur / parole)
    if tempo != 1.0:
        _run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", b, "-af",
              f"atempo={tempo:.4f}", "-f", "s16le", "-ar", str(SR), "-ac", "1", a])
        pcm = open(a, "rb").read()
    return pcm, tempo


# ------------------------------------------------------------------ 3. sous-titres (bandeau en haut, gros, lisibles)
def _ass_temps(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _morceaux(texte, max_car):
    """Morceaux de 2 lignes au plus (coupés entre les mots, de préférence après une ponctuation)."""
    mots, lignes, cur = texte.split(), [], ""
    for m in mots:
        if cur and len(cur) + 1 + len(m) > max_car:
            lignes.append(cur)
            cur = m
        else:
            cur = f"{cur} {m}".strip()
    if cur:
        lignes.append(cur)
    return [lignes[i:i + 2] for i in range(0, len(lignes), 2)]


def ecrire_ass(evts, W, H, bandeau, police, taille, max_car, chemin):
    lignes = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: S,{police},{taille},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{max(3, taille // 14)},{max(1, taille // 30)},5,20,20,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""]
    for t0, t1, txt in evts:
        txt = txt.replace("{", "(").replace("}", ")")
        lignes.append(f"Dialogue: 0,{_ass_temps(t0)},{_ass_temps(t1)},S,,0,0,0,,{{\\an5\\pos({W // 2},{bandeau // 2})}}{txt}")
    open(chemin, "w", encoding="utf-8").write("\n".join(lignes) + "\n")


def evenements(phr, max_car, fin_video):
    """phr = [(t0, t1, texte)] → [(t0, t1, '2 lignes')] : temps partagé au prorata des caractères, 1 s au moins."""
    out = []
    for t0, t1, txt in phr:
        ms = _morceaux(txt, max_car)
        tot = sum(len(" ".join(m)) for m in ms) or 1
        t = t0
        for m in ms:
            d = max(1.0, (t1 - t0) * len(" ".join(m)) / tot)
            out.append([t, min(fin_video, t + d), "\\N".join(m)])
            t += d
    out.sort(key=lambda e: e[0])
    for a, b in zip(out, out[1:]):          # jamais deux sous-titres l'un sur l'autre
        if a[1] > b[0]:
            a[1] = max(a[0] + 0.3, b[0])
    return [tuple(e) for e in out if e[1] - e[0] > 0.2]


# ------------------------------------------------------------------ 4. assemblage
def _polices(tgt):
    """Police lisible et complète (l'arabe a besoin de Noto Sans Arabic) — installée si absente."""
    def a(nom):
        return nom.lower() in subprocess.run(["fc-list"], capture_output=True, text=True).stdout.lower()
    if not a("Noto Sans Arabic") or not a("Noto Sans"):
        subprocess.run("sudo apt-get install -y -qq --no-install-recommends fonts-noto-core >/dev/null 2>&1 || "
                       "{ sudo apt-get update -qq && sudo apt-get install -y -qq --no-install-recommends fonts-noto-core; } "
                       ">/dev/null 2>&1", shell=True, timeout=600)
    return "Noto Sans Arabic" if tgt == "ar" else "Noto Sans"


def _detecteur_pret() -> None:
    """Le détecteur de texte n'est installé que pour une vidéo à traduire (les autres runs n'attendent rien)."""
    try:
        import cv2  # noqa: F401
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        import importlib
        import sys
        pip = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
        try:
            _run(pip + ["--no-deps", "rapidocr-onnxruntime==1.4.4"], timeout=240)
            _run(pip + ["opencv-python-headless", "onnxruntime", "numpy", "pyclipper", "shapely", "six", "pillow", "pyyaml",
                        "tqdm"], timeout=400)
            importlib.invalidate_caches()
        except Exception as e:  # noqa: BLE001
            print(f"   ! détecteur de sous-titres non installé ({type(e).__name__}) : ceux d'origine ne seront pas floutés")


def assembler(video, voix_wav, evts_phr, tgt, sortie, tmp, info):
    W, H = info["w"] or 1080, info["h"] or 1920
    W, H = W - W % 2, H - H % 2
    vertical = H > W * 1.15
    # lisible sur TÉLÉPHONE même une fois la vidéo réduite dans le Montage (≈ moitié de l'écran) :
    # ≈ 88 px en 1080×1920 · ≈ 86 px en 1920×1080 ; l'arabe (glyphes plus petits à taille égale) : +18 %
    taille = round(H * (0.046 if vertical else 0.080) * (1.18 if tgt == "ar" else 1.0))
    max_car = max(14, int((W * 0.92) / (taille * (0.40 if tgt == "ar" else 0.54))))
    bandeau = int(taille * 1.28 * 2 + taille * 0.9)
    bandeau += bandeau % 2
    police = _polices(tgt)
    ass = os.path.join(tmp, "st.ass")
    ecrire_ass(evenements(evts_phr, max_car, info["dur"]), W, H, bandeau, police, taille, max_car, ass)
    hv = H - bandeau
    # sous-titres d'origine incrustés (autre langue) : floutés, pour ne jamais avoir deux langues à l'écran
    _detecteur_pret()
    from . import soustitres_origine as SO
    masque = SO.preparer(video, info["dur"], tmp, log=lambda m: print("   " + m))
    vf = (f"[0:v]setsar=1,split[a][b];"
          f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},scale={max(2, W // 8)}:{max(2, H // 8)},"
          f"boxblur=6:2,scale={W}:{H},eq=brightness=-0.18:saturation=0.6[fond];"
          f"[b]scale={W}:{hv}:force_original_aspect_ratio=decrease,setsar=1[img];"
          f"[fond][img]overlay=(W-w)/2:{bandeau}+({hv}-h)/2,"
          f"drawbox=x=0:y=0:w={W}:h={bandeau}:color=black@0.88:t=fill,"
          f"drawbox=x=0:y={bandeau - max(4, H // 270)}:w={W}:h={max(4, H // 270)}:color=0xE8B931@1:t=fill,"
          f"subtitles=filename='{ass}':fontsdir=/usr/share/fonts,fps={info['fps']:.3f},format=yuv420p[v]")
    if info["audio"]:
        af = (f"[0:a]aresample=48000,aformat=channel_layouts=mono,volume={VOL_ORIGINE}[o];"
              f"[1:a]aresample=48000,volume=1.0[t];"
              f"[o][t]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]")
    else:
        af = "[1:a]aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]"

    def rendre(filtres):
        _run(["ffmpeg", "-y", "-v", "error", "-i", video, "-i", voix_wav, "-filter_complex", filtres + ";" + af,
              "-map", "[v]", "-map", "[a]", "-t", f"{info['dur']:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
              "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "+faststart",
              "-metadata", f"comment=Traduit (voix off {tgt}) — sous-titres incrustés", "-metadata:s:a:0", f"language={tgt}",
              sortie], timeout=3600)
    try:
        rendre(SO.filtre(masque, "[0:v]", "[propre]") + ";" + vf.replace("[0:v]", "[propre]", 1) if masque else vf)
    except subprocess.SubprocessError:
        if not masque:
            raise
        print("   ! rendu avec les sous-titres d'origine floutés impossible → refait sans les flouter")
        rendre(vf)


# ------------------------------------------------------------------ point d'entrée
def traduire(video: str, words: list, src: str, tgt: str, phrases_fn, transcrire_fn, doublage: str | None = None, extraits: list | None = None):
    """→ (chemin de la vidéo traduite, mots horodatés de la VERSION TRADUITE, nombre de phrases doublées).
    extraits (liste vide fournie par croise.py) : la vidéo est une suite d'extraits séparés ; la voix ne déborde pas dans l'intervalle, et la
    liste reçoit [(début, fin, texte)] de chaque bloc dit."""
    t_debut = time.time()
    tmp = tempfile.mkdtemp(prefix="trad-")
    info = _probe(video)
    if not info["dur"]:
        raise SystemExit("Vidéo commentée illisible (durée inconnue) : impossible de la traduire.")
    base = os.path.splitext(os.path.basename(video))[0]
    sortie = os.path.join(os.path.dirname(video), f"{base}__{tgt.upper()}.mp4")
    voix_wav = os.path.join(tmp, "voix.wav")
    phr = []
    if doublage:
        # piste audio officielle de YouTube dans ta langue : déjà calée sur l'image → c'est elle la voix
        print(f"   doublage YouTube en « {tgt} » trouvé : il sert de voix (pas de voix de synthèse)")
        _run(["ffmpeg", "-y", "-v", "error", "-i", doublage, "-vn", "-ac", "1", "-ar", "48000", "-af",
              f"apad=whole_dur={info['dur']:.3f}", "-t", f"{info['dur']:.3f}", voix_wav])
        mots_t, _ = transcrire_fn(voix_wav, tgt)
        phr = [(s["t0"], s["t1"], s["text"]) for s in phrases_fn(mots_t)]
        n = len(phr)
    else:
        segs = phrases_fn(words)
        n0 = len(segs)
        segs = au_rythme(words, segs, silences(video)) or segs
        if len(segs) != n0:
            print(f"   rythme : {n0} phrases recoupées en {len(segs)} morceaux aux pauses de la personne")
        audio = _audio_pour_gemini(video, tmp)
        print(f"   traduction de {len(segs)} phrases ({src} → {tgt})" + (" — Gemini écoute la vidéo (voix homme/femme)" if audio else ""))
        items = traduire_textes(segs, tgt, src, audio)
        if len(items) < 0.9 * len(segs):
            raise SystemExit("Traduction incomplète de la vidéo commentée : relance le prompteur plus tard.")
        # voix : une par personne (homme / femme), toujours la même pour la même personne
        rangs, voix_de = {}, {}
        for x in items:
            key = (x["genre"], x["loc"])
            if key not in voix_de:
                r = rangs.get(x["genre"], 0)
                voix_de[key] = VOIX[x["genre"]][r % len(VOIX[x["genre"]])]
                rangs[x["genre"]] = r + 1
            x["voix"] = voix_de[key]
        print("   voix : " + ", ".join(f"personne {l} ({'femme' if g == 'f' else 'homme'}) → {v}" for (g, l), v in voix_de.items()))
        # phrases qui s'enchaînent sans pause, même personne : dites d'une traite (intonation naturelle, 2× moins d'appels)
        grp = []
        for x in items:
            g = grp[-1] if grp else None
            if g and g["voix"] == x["voix"] and x["t0"] - g["t1"] < PAUSE and x["t1"] - g["t0"] <= BLOC_MAX:
                g.update(t1=x["t1"], trad=f"{g['trad']} {x['trad']}")
            else:
                grp.append(dict(x))
        items = grp
        # créneau de chaque phrase : de son début au début de la phrase suivante (ou fin de vidéo)
        for k, x in enumerate(items):
            fin = items[k + 1]["t0"] if k + 1 < len(items) else info["dur"]
            x["creneau"] = max(0.6, fin - x["t0"] - 0.08)
            if extraits is not None:
                x["creneau"] = min(x["creneau"], (x["t1"] - x["t0"]) * 1.25 + 0.8)
            x["max"] = max(12, int(x["creneau"] * CPS.get(tgt, 14)))

        def synth(x):
            return x["i"], dire(x["trad"], x["voix"], tgt)
        with ThreadPoolExecutor(3) as ex:
            pcm = dict(ex.map(synth, items))
        # trop long pour le créneau (> ×1,35) : version plus courte, nouvelle voix — jamais une voix « en accéléré »
        for tour in (1, 2):          # 2 tours au plus : la voix garde un débit naturel
            longs = [x for x in items if len(pcm[x["i"]]) / 2 / SR > x["creneau"] * TEMPO_MAX + 0.2]
            if not longs:
                break
            print(f"   {len(longs)} phrase(s) trop longue(s) pour leur créneau : raccourcies (tour {tour})")
            for x in longs:          # longueur visée d'après la durée RÉELLE de la voix (pas une estimation)
                d = len(pcm[x["i"]]) / 2 / SR
                x["max"] = max(10, int(len(x["trad"]) * x["creneau"] * (1.08 if tour == 1 else 1.0) / max(d, 0.1)))
            courts = raccourcir(longs, tgt)
            refaire = [x for x in longs if courts.get(x["i"])]
            for x in refaire:
                x["trad"] = courts[x["i"]]
            with ThreadPoolExecutor(3) as ex:
                pcm.update(dict(ex.map(synth, refaire)))
        # une seule « couleur » de voix dans la vidéo : si un quota a fait changer de modèle en route, les blocs dits
        # par un autre modèle sont redits par le modèle final (quelques appels de plus)
        faits = [MODELE_DE.get(x["trad"]) for x in items]
        final = next((m for m in reversed(faits) if m and m not in _MORTS), None)
        autres = [x for x, m in zip(items, faits) if final and m and m != final]
        if autres and len(autres) < len(items):
            print(f"   {len(autres)} bloc(s) redit(s) avec {final} (une seule voix dans toute la vidéo)")
            with _VERROU:
                for m in _modeles_tts():
                    if m != final:
                        _MORTS.add(m)
            try:
                with ThreadPoolExecutor(3) as ex:
                    pcm.update(dict(ex.map(synth, autres)))
            except SystemExit as e:   # le modèle final a lui aussi atteint son quota : on garde ce qui est déjà dit
                print(f"   ! harmonisation de la voix impossible ({str(e)[:100]}) : voix déjà produites gardées")
        piste = bytearray(int(info["dur"] * SR) * 2)
        tempos = []
        for k, x in enumerate(items):
            p, tempo = _nettoyer_et_caler(pcm[x["i"]], x["creneau"], tmp, k, x["t1"] - x["t0"])
            tempos.append(tempo)
            a = int(x["t0"] * SR) * 2
            p = p[: max(0, len(piste) - a)]
            piste[a:a + len(p)] = p
            phr.append((x["t0"], x["t0"] + len(p) / 2 / SR, x["trad"]))
        raw = os.path.join(tmp, "voix.raw")
        open(raw, "wb").write(bytes(piste))
        _run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", raw, "-ar", "48000", voix_wav])
        acc = [t for t in tempos if t > 1.02]
        print(f"   {len(items)} blocs de voix doublés ({len(segs)} phrases)" + (f", {len(acc)} légèrement accélérée(s) (max ×{max(acc):.2f})" if acc else ""))
        n = len(items)
        mots_t = None
    print("   montage de la vidéo traduite (bandeau de sous-titres en haut, voix d'origine à peine audible)…")
    assembler(video, voix_wav, phr, tgt, sortie, tmp, info)
    if mots_t is None:
        # le script est écrit d'après ce qu'on ENTEND dans la version traduite (horodatage exact, mot à mot)
        mots_t, _ = transcrire_fn(voix_wav, tgt)
    if not doublage:             # dernier garde-fou : ce qu'on entend doit être ce qui a été écrit, rien de plus
        ecrit = sum(len(p[2].split()) for p in phr)
        if tgt != "ar" and len(mots_t) > 1.6 * ecrit + 15:
            raise SystemExit(f"Voix off non conforme ({len(mots_t)} mots entendus pour {ecrit} écrits) : rien n'est envoyé au Montage. Relance le prompteur.")
    if extraits is not None:
        extraits += phr
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"   vidéo traduite : {os.path.basename(sortie)} ({time.time() - t_debut:.0f} s)")
    return sortie, mots_t, n
