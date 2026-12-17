"""Relais IA gratuits (API compatibles OpenAI) : Groq -> Mistral -> Cerebras -> Cohere -> OpenRouter (« :free ») -> OVHcloud (sans compte).

Chaque fournisseur est facultatif (sans clé, il est ignoré). Les modèles disponibles sont lus en direct chez chaque
fournisseur, puis classés selon nos préférences : un modèle retiré par le fournisseur ne casse jamais un run.
Quota du jour épuisé -> modèle écarté pour le run ; limite par minute -> courte pause puis modèle suivant ;
requête trop grosse pour un modèle -> on retient sa limite et on passe au suivant.
"""
from __future__ import annotations

import base64
import os
import re
import threading
import time
from collections import Counter

import requests

_TIMEOUT = float(os.getenv("LLM_CALL_TIMEOUT_S", "240"))
_lock = threading.Lock()


def _cles(*noms):
    out = []
    for n in noms:
        for v in os.environ.get(n, "").replace("\n", ",").split(","):
            v = v.strip()
            if v and v not in out:
                out.append(v)
    return out


FOURNISSEURS = [
    {"nom": "Groq", "url": "https://api.groq.com/openai/v1/chat/completions",
     "liste": "https://api.groq.com/openai/v1/models",
     "cles": ("GROQ_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS_PLUS"),
     "pref": [r"kimi-k2", r"gpt-oss-120b", r"llama-3\.3-70b", r"llama-4-maverick"],   # grands modèles seulement (jamais 20b / scout)
     "vision": [r"llama-4-scout", r"llama-4-maverick"],
     "defaut": ["moonshotai/kimi-k2-instruct-0905", "openai/gpt-oss-120b", "llama-3.3-70b-versatile"]},
    # MISTRAL (offre gratuite « Experiment », sans carte) : Large puis Medium, très bons en français
    {"nom": "Mistral", "url": "https://api.mistral.ai/v1/chat/completions",
     "liste": "https://api.mistral.ai/v1/models",
     "cles": ("MISTRAL_API_KEYS", "MISTRAL_API_KEY"),
     "pref": [r"^mistral-large-latest$", r"^mistral-medium-latest$"],
     "vision": [],
     "defaut": ["mistral-large-latest", "mistral-medium-latest"],
     "seulement_pref": True},
    {"nom": "Cerebras", "url": "https://api.cerebras.ai/v1/chat/completions",
     "liste": "https://api.cerebras.ai/v1/models",
     "cles": ("CEREBRAS_API_KEYS", "CEREBRAS_API_KEY"),
     "pref": [r"qwen-3-235b.*instruct", r"gpt-oss-120b", r"llama-3\.3-70b"],
     "vision": [],
     "defaut": ["gpt-oss-120b", "llama-3.3-70b"]},
    # COHERE (clé gratuite « Trial », ~1000 appels / mois) : Command A, très bon en arabe
    {"nom": "Cohere", "url": "https://api.cohere.ai/compatibility/v1/chat/completions",
     "liste": "https://api.cohere.ai/compatibility/v1/models",
     "cles": ("COHERE_API_KEYS", "COHERE_API_KEY"),
     # command-a-plus (2026) « réfléchit » dans sa réponse (17/12 : 30 000 mots de « Nous devons produire… » au lieu du
     # texte) → Command A classique seulement
     "pref": [r"^command-a-\d"],
     "vision": [],
     "defaut": ["command-a-03-2025"],
     # en JSON, Command A part en boucle jusqu'à la limite (vu le 04/12 : 22 réponses coupées, 0 bloc utilisable) → textes seulement
     "seulement_pref": True, "sans_json": True},
    {"nom": "OpenRouter", "url": "https://openrouter.ai/api/v1/chat/completions",
     "liste": "https://openrouter.ai/api/v1/models",
     "cles": ("OPENROUTER_API_KEYS", "OPENROUTER_API_KEY"),
     "pref": [r"deepseek/deepseek-chat", r"kimi-k2", r"qwen3-235b", r"deepseek/deepseek-r1", r"gpt-oss-120b",
              r"llama-3\.3-70b",
              # catalogue gratuit de fin 2026 (l'ancien a disparu) : du plus fort au plus léger
              r"nemotron-3-ultra", r"inkling-2", r"ling-3", r"particle-1", r"ernie-5(?!.*(flash|lite|mini))"],
     "vision": [r"llama-4", r"gemma-3-27b", r"qwen.*vl", r"mistral-small"],
     "defaut": ["deepseek/deepseek-chat-v3-0324:free", "meta-llama/llama-3.3-70b-instruct:free"],
     "gratuit_seulement": True},
    # OVHCLOUD AI Endpoints : SANS AUCUN COMPTE (2 requêtes / min par modèle) → roue de secours ; clé facultative OVH_AI_TOKEN
    {"nom": "OVHcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions",
     "liste": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/models",
     "cles": ("OVH_AI_TOKEN",),
     "pref": [r"gpt-oss-120b", r"qwen3.*(235|397)b", r"llama-3_3-70b"],
     "vision": [],
     "defaut": ["gpt-oss-120b", "Qwen3.5-397B-A17B", "Meta-Llama-3_3-70B-Instruct"],
     "anonyme": True, "seulement_pref": True},
]
_EXCLURE = re.compile(r"whisper|guard|tts|playai|embed|distil|compound|orpheus|safeguard|allam", re.I)

_modeles = {}            # fournisseur -> liste ordonnée (texte), et nom+"|vision" -> liste vision
_morts = set()           # (fournisseur, clé, modèle) : quota du jour épuisé / modèle retiré / clé refusée
_cles_ko = set()         # (fournisseur, clé)
_pause = {}              # (fournisseur, modèle) -> instant de fin de pause
_taille_max = {}         # (fournisseur, modèle) -> taille de prompt (caractères) refusée : on n'envoie plus au-dessus
USAGE = Counter()
_vides = Counter()         # (fournisseur, modèle) -> réponses vides


def _cf(f):
    """Clés du fournisseur ; [""] pour un fournisseur utilisable sans compte (OVHcloud), sauf OVH_DESACTIVE=1."""
    c = _cles(*f["cles"])
    return c or ([""] if f.get("anonyme") and os.getenv("OVH_DESACTIVE") != "1" else [])


def _auth(cle):
    return {"Authorization": f"Bearer {cle}"} if cle else {}


def actifs():
    return [f for f in FOURNISSEURS if _cf(f)]


def _classer(ids, prefs):
    out = []
    for p in prefs:
        for i in ids:
            if re.search(p, i, re.I) and i not in out and not _EXCLURE.search(i):
                out.append(i)
    return out


def modeles(f, vision=False):
    k = f["nom"] + ("|vision" if vision else "")
    if k in _modeles:
        return _modeles[k]
    ids = []
    try:
        h = {} if f.get("gratuit_seulement") else _auth(_cf(f)[0])
        r = requests.get(f["liste"], headers=h, timeout=30)
        data = r.json().get("data", []) if r.status_code == 200 else []
        for m in data:
            mid = m.get("id", "")
            if f.get("gratuit_seulement") and not mid.endswith(":free"):
                continue
            if vision and f.get("gratuit_seulement"):
                mods = ((m.get("architecture") or {}).get("input_modalities") or [])
                if "image" not in mods:
                    continue
            ctxl = m.get("context_length") or 0
            if f.get("gratuit_seulement") and not vision and ctxl and ctxl < 32000:
                continue                # contexte trop court pour nos prompts (faits + consignes)
            ids.append(mid)
    except Exception as e:
        print(f"  ! {f['nom']} : liste des modèles indisponible ({str(e)[:60]}), liste par défaut")
    prefs = f["vision"] if vision else f["pref"]
    choix = _classer(ids or f["defaut"], prefs) if prefs else []
    if not vision and ids and not f.get("seulement_pref"):          # modèles de discussion non prévus (nouveautés du fournisseur) : en dernier recours
        reste = [i for i in ids if i not in choix and not _EXCLURE.search(i)
                 and not re.search(r"vision|scout|maverick|ocr|image|audio|speech|rerank|moderation|omni|nano|decider|code|-vl", i, re.I)
                 # taille inconnue (ex. « toolcall », « flint ») = pas de garantie de qualité : seulement les grandes familles connues
                 and (max([float(x) for x in re.findall(r"(\d+(?:\.\d+)?)b\b", i.lower())] or [0]) >= 70
                      or re.search(r"deepseek|kimi|qwen3.*235|gpt-oss-120b|nemotron.*ultra|mistral-large|glm-[4-9]", i, re.I))
                 and not re.search(r"lite|mini|small|tiny|lightning|flash-8b|gemma|20b", i, re.I)]   # jamais un petit modèle de repli
        choix += sorted(reste, key=lambda i: -max([int(x) for x in re.findall(r"(\d+)b", i.lower())] or [0]))
    _modeles[k] = choix
    if choix:
        print(f"  relais {f['nom']}{' (images)' if vision else ''} : " + ", ".join(choix[:5]))
    return choix


def _messages(prompt, json_mode):
    sys_msg = ("Tu réponds UNIQUEMENT par du JSON valide, sans texte ni balise autour."
               if json_mode else "Tu réponds directement par le texte demandé, sans préambule ni commentaire.")
    if isinstance(prompt, str):
        return [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]
    parts = []
    for x in prompt:                                  # contenu multimodal façon Gemini (textes + types.Part image)
        if isinstance(x, str):
            parts.append({"type": "text", "text": x})
            continue
        inline = getattr(x, "inline_data", None)
        if inline is not None and getattr(inline, "data", None):
            b64 = base64.b64encode(inline.data).decode()
            parts.append({"type": "image_url", "image_url": {"url": f"data:{inline.mime_type or 'image/jpeg'};base64,{b64}"}})
        elif getattr(x, "text", None):
            parts.append({"type": "text", "text": x.text})
    return [{"role": "system", "content": sys_msg}, {"role": "user", "content": parts}]


def _taille(prompt):
    if isinstance(prompt, str):
        return len(prompt)
    return sum(len(x) if isinstance(x, str) else 3000 for x in prompt)


class Reponse:
    def __init__(self, texte, source):
        self.text = texte
        self.source = source


def _nettoyer(t):
    t = re.sub(r"<think>.*?</think>", "", t or "", flags=re.S)
    return t.strip()


_REFUS = re.compile(
    r"^\W*(je (suis désolé|ne peux pas|ne suis pas en mesure|refuse)|désolé,? (mais )?je ne|i('m| am) sorry,? but|"
    r"i (can't|cannot|won't|am unable to)|i'm (not able|unable) to|as an ai|en tant qu'(ia|intelligence artificielle)|"
    r"mi dispiace,? ma|non posso|lo siento,? pero|no puedo|عذر[اً]|لا أستطيع|لا يمكنني|آسف)", re.I)


def refus(texte):
    """Réponse de refus/censure du modèle (et pas le texte demandé) : on passe au modèle suivant."""
    t = (texte or "").strip()
    return bool(t) and len(t) < 1200 and bool(_REFUS.search(t[:200]))


def ask(prompt, temperature=0.7, json_mode=False, deadline=None):
    """Essaie tous les relais gratuits. Retourne une Reponse, ou None si aucun n'a pu répondre.
    Tous les modèles en COURTE pause (limite par minute) : on attend le premier libéré (≤ 60 s) et on réessaie."""
    for _tour in range(4):
        r = _ask1(prompt, temperature, json_mode, deadline)
        if r is not None:
            return r
        prochaines = [t for t in _pause.values() if t > time.monotonic()]
        attente = min(prochaines) - time.monotonic() if prochaines else None
        if attente is None or attente > 60 or (deadline is not None and deadline()):
            return None
        print(f"  relais : tous les modèles saturés pour l'instant, pause {attente:.0f}s")
        time.sleep(max(1.0, attente))
    return None


def _ask1(prompt, temperature=0.7, json_mode=False, deadline=None):
    vision = not isinstance(prompt, str)
    taille = _taille(prompt)
    msgs = _messages(prompt, json_mode)
    for f in actifs():
        if json_mode and f.get("sans_json"):
            continue
        cles = [c for c in _cf(f) if (f["nom"], c) not in _cles_ko]
        for m in modeles(f, vision):
            if taille >= _taille_max.get((f["nom"], m), 10 ** 9):
                continue
            if _pause.get((f["nom"], m), 0) > time.monotonic():
                continue
            r = None
            for c in cles:
                if (f["nom"], c, m) in _morts or (f["nom"], c) in _cles_ko:
                    continue
                for essai in range(3):
                    if deadline is not None and deadline():
                        return None
                    r = _appel(f, c, m, msgs, temperature, json_mode)
                    if isinstance(r, Reponse):
                        if refus(r.text):         # le modèle s'autocensure : un autre modèle écrit à sa place
                            print(f"  ! {f['nom']} {m} : refus du modèle (« {r.text[:60]}… ») : modèle suivant")
                            USAGE[f"refus {m.split('/')[-1]}"] += 1
                            r = "refus"
                            break
                        USAGE[f"{f['nom']} {m.split('/')[-1]}"] += 1
                        return r
                    if r == "attendre":
                        continue
                    break
                if r == "trop_gros":
                    with _lock:
                        _taille_max[(f["nom"], m)] = min(_taille_max.get((f["nom"], m), 10 ** 9), taille)
                if r in ("trop_gros", "pause", "modele_ko", "refus"):
                    break               # inutile d'essayer ce modèle avec une autre clé
    return None


_verif = {}             # (fournisseur, clé) -> True/False : la clé elle-même est-elle valide ?


def _cle_ok(f, cle):
    """Un 401/403 peut viser UN modèle (préversion réservée, politique de données, région…) et pas la clé :
    on demande au fournisseur si la clé est valide avant de l'écarter pour tout le run."""
    k = (f["nom"], cle)
    if k not in _verif:
        url = "https://openrouter.ai/api/v1/key" if f["nom"] == "OpenRouter" else f["liste"]
        try:
            r = requests.get(url, headers=_auth(cle), timeout=20)
            _verif[k] = r.status_code == 200
        except Exception:
            _verif[k] = True        # vérification impossible : on ne condamne pas la clé sur un doute
    return _verif[k]


# texte demandé court (section de 45 mots…) : au-delà de ce plafond, une réponse « coupée » est une IA qui boucle
# (vu le 17/12 : 30 000 mots pour 928 demandés, 4 suites chacune) → jamais de suite demandée, temps et quota épargnés
PLAFOND_MOTS = 0
REFLEXION = re.compile(r"^\s*(?:Nous devons|Il (?:me |nous )?faut (?:produire|écrire|rédiger)|L['’]utilisateur|We need to|"
                       r"Let['’]?s (?:write|craft|produce|think)|Okay,? (?:so|let)|The user|I need to|Je dois (?:produire|écrire|rédiger)|"
                       r"D['’]accord,? (?:je|nous) (?:dois|devons))", re.I)

SUITE = ("Ta réponse précédente a été coupée par la limite de longueur. Écris UNIQUEMENT la suite, en reprenant exactement "
         "au caractère où elle s'arrête : ne répète rien, n'ajoute ni introduction, ni explication, ni balise.")


def _jonction(a, b):
    """Recolle la suite sans doublon au point de jonction."""
    b = re.sub(r"^\s*```\w*\s*", "", b or "")
    for k in range(min(400, len(a), len(b)), 5, -1):
        if a.endswith(b[:k]):
            return a + b[k:]
    return a + b


def _appel(f, cle, m, msgs, temperature, json_mode):
    mt = 8000
    if f["nom"] == "Groq":
        # offre gratuite Groq : la limite par minute compte la question ET la réponse réservée (max_tokens). Réserver
        # 8000 rendait toute longue question « trop grosse » : on réserve ce qui reste ; une réponse coupée est
        # complétée par la suite (SUITE), jamais redemandée en entier
        est = sum(len(str(x.get("content") or "")) for x in msgs) / 3.2
        mt = int(max(1500, min(8000, 7600 - est)))
    body = {"model": m, "messages": msgs, "temperature": max(0.0, min(1.0, temperature)), "max_tokens": mt}
    if "gpt-oss" in m:
        body["reasoning_effort"] = "low"
    if f["nom"] == "OpenRouter":        # modèles « qui réfléchissent » : réflexion courte, sinon réponse vide après 2 min
        body["reasoning"] = {"effort": "low", "exclude": True}
    h = {**_auth(cle), "Content-Type": "application/json"}
    if f["nom"] == "OpenRouter":
        h.update({"HTTP-Referer": "https://github.com/MaxMcNeil/OSINT-teleprompter-", "X-Title": "OSINT-teleprompter"})
    try:
        r = requests.post(f["url"], json=body, headers=h, timeout=_TIMEOUT)
    except Exception as e:
        print(f"  ! {f['nom']} {m} : pas de réponse ({type(e).__name__}) : modèle suivant")
        _pause[(f["nom"], m)] = time.monotonic() + 90
        return "pause"
    txt = r.text[:400]
    low = txt.lower()
    if r.status_code == 200:
        fin = ""
        try:
            j = r.json()
            fin = j["choices"][0].get("finish_reason") or ""
            out = _nettoyer(j["choices"][0]["message"].get("content") or "")
        except Exception:
            out = ""
        n = 0
        while out and fin == "length" and n < 4 and not (PLAFOND_MOTS and len(out.split()) > PLAFOND_MOTS):
            # réponse COUPÉE : on rend au modèle ce qu'il a écrit et on demande SEULEMENT LA SUITE (jamais tout le texte)
            n += 1
            print(f"  ! {f['nom']} {m} : réponse coupée → demande de la suite seulement ({n}/4)")
            b2 = dict(body, messages=list(msgs) + [{"role": "assistant", "content": out}, {"role": "user", "content": SUITE}])
            b2.pop("response_format", None)
            if f["nom"] == "Groq":      # la question grossit du texte déjà écrit : réserve recalculée
                est2 = sum(len(str(x.get("content") or "")) for x in b2["messages"]) / 3.2
                b2["max_tokens"] = int(max(1000, min(8000, 7600 - est2)))
            try:
                r2 = requests.post(f["url"], json=b2, headers=h, timeout=_TIMEOUT)
                j2 = r2.json() if r2.status_code == 200 else {}
                suite = _nettoyer(j2["choices"][0]["message"].get("content") or "") if j2 else ""
                fin = j2["choices"][0].get("finish_reason") or "" if j2 else ""
            except Exception:
                suite = ""
            if not suite:
                break
            out = _jonction(out, suite)
        if out and REFLEXION.search(out[:400]):
            # le modèle écrit son raisonnement au lieu du texte : écarté pour tout le run (jamais dans le script)
            print(f"  ! {f['nom']} {m} : écrit son raisonnement au lieu du texte (« {out[:60].strip()}… ») : écarté pour ce run")
            for k in _cf(f):
                _morts.add((f["nom"], k, m))
            return "modele_ko"
        if out:
            return Reponse(out, f"{f['nom']} {m}")
        # réponse vide : ce modèle ne sait pas faire ce travail (réflexion sans fin, sortie bloquée) → écarté pour le
        # run, au lieu de lui redonner 2 minutes à chaque appel
        _vides[(f["nom"], m)] += 1
        if f["nom"] == "OpenRouter" or _vides[(f["nom"], m)] >= 2:
            print(f"  ! {f['nom']} {m} : réponse vide{f' ({fin})' if fin else ''} : écarté pour ce run")
            for k in _cf(f):
                _morts.add((f["nom"], k, m))
            return "modele_ko"
        print(f"  ! {f['nom']} {m} : réponse vide{f' ({fin})' if fin else ''} : modèle suivant")
        _pause[(f["nom"], m)] = time.monotonic() + 90
        return "pause"
    if r.status_code in (401, 403):
        detail = " ".join(txt.split())[:140]
        if r.status_code == 403 and _cle_ok(f, cle):
            print(f"  ! {f['nom']} {m} : accès refusé à CE modèle ({detail}) — la clé est valide : modèle suivant")
            for k in _cf(f):
                _morts.add((f["nom"], k, m))
            return "modele_ko"
        print(f"  ! {f['nom']} : clé refusée ({r.status_code} : {detail}) : écartée pour ce run — si ça se répète, "
              f"recrée la clé chez {f['nom']} et remets-la dans le secret GitHub {f['cles'][-1]}")
        _cles_ko.add((f["nom"], cle))
        return "cle_ko"
    if r.status_code == 413 or any(x in low for x in ("too large", "context length", "context_length", "reduce the length",
                                                       "maximum context", "request too big", "tokens per minute (tpm): limit")):
        print(f"  ! {f['nom']} {m} : requête trop grosse pour ce modèle : modèle suivant")
        return "trop_gros"
    if r.status_code in (404, 410) or "model_not_found" in low or "decommissioned" in low or "does not exist" in low \
            or "terms acceptance" in low or "does not support" in low:
        print(f"  ! {f['nom']} {m} : modèle indisponible : écarté")
        for k in _cf(f):
            _morts.add((f["nom"], k, m))
        return "modele_ko"
    if r.status_code == 429:
        if any(x in low for x in ("per day", "(tpd)", "(rpd)", "daily", "free-models-per-day", "month", "trial key")):
            print(f"  ! {f['nom']} {m} : quota du jour épuisé : écarté pour ce run")
            _morts.add((f["nom"], cle, m))
            return "jour"
        try:
            wait = float(r.headers.get("retry-after", "") or 0)
        except ValueError:
            wait = 0
        m2 = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", low)
        if m2:
            wait = max(wait, int(m2.group(1) or 0) * 60 + float(m2.group(2)))
        wait = wait or 10
        _pause[(f["nom"], m)] = time.monotonic() + wait + 0.5     # ce modèle seulement : on passe AUSSITÔT à un autre
        print(f"  ! {f['nom']} {m} : limite par minute ({wait:.0f}s) : modèle suivant")
        return "pause"
    print(f"  ! {f['nom']} {m} : erreur {r.status_code} ({' '.join(txt.split())[:120]}) : modèle suivant")
    _pause[(f["nom"], m)] = time.monotonic() + 90
    return "pause"


def trop_gros(taille):
    """True si TOUS les modèles texte des relais ont déjà refusé une requête de cette taille (limite par requête)."""
    ms = [(f["nom"], m) for f in actifs() for m in _modeles.get(f["nom"], [])]
    return bool(ms) and all(taille >= _taille_max.get(k, 10 ** 9) for k in ms)


def resume():
    return ", ".join(f"{k} ×{v}" for k, v in USAGE.most_common())
