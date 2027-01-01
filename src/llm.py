"""Enveloppe Gemini : retries, JSON, recherche Google intégrée."""
import json
import os
import re
import threading
import time

from google import genai
from . import cout_ia
cout_ia.installer()      # jetons et coût de chaque run (résumé du run + artifact « cout-ia »)
from google.genai import types

# Aucun filtre côté API : le ton est piloté par les prompts.
SAFETY = [
    types.SafetySetting(category=c, threshold="BLOCK_NONE")
    for c in (
        "HARM_CATEGORY_HARASSMENT",
        "HARM_CATEGORY_HATE_SPEECH",
        "HARM_CATEGORY_SEXUALLY_EXPLICIT",
        "HARM_CATEGORY_DANGEROUS_CONTENT",
    )
]

# Palier gratuit : ~5 requêtes/minute PAR CLÉ ET PAR MODÈLE. Compte payant : monte LLM_RPM (ex. 60).
RPM = float(os.getenv("LLM_RPM", "4"))
SOFT_BLOCK = 90      # secondes d'exclusion d'un couple clé/modèle après une erreur 503
_lock = threading.Lock()
_next = {}           # clé -> instant avant lequel on n'envoie rien (cadence + pauses 429)
_dead = set()        # (clé, modèle, recherche?) : quota journalier épuisé ou modèle introuvable
_soft = {}           # (clé, modèle) -> instant de fin d'exclusion temporaire
_clients = {}
_badkeys = set()
T0 = time.monotonic()
DEADLINE = float(os.getenv("DEADLINE_MIN", "45")) * 60   # délai global : au-delà, plus aucun appel LLM


class Deadline(RuntimeError):
    pass


def elapsed() -> float:
    return time.monotonic() - T0
_announced = set()
_KEYS = None
MODELS = None
_BAD = ("image", "tts", "live", "audio", "embedding", "robotics", "computer", "veo", "imagen",
        "learnlm", "gemma", "thinking", "omni", "native", "-latest")


# MODE CLÉ PAYANTE : si le secret GEMINI_PAYANTE existe, TOUT passe par cette seule clé Gemini (facturée) :
# ni clés Gemini gratuites, ni relais gratuits (Groq, Mistral, NVIDIA…), qui restent configurés en réserve.
# Revenir au gratuit : supprimer le secret GEMINI_PAYANTE ou mettre la variable IA_MODE = gratuit.
# Si Google REFUSE la clé payante (facturation coupée, clé supprimée…), le run repasse tout seul sur le gratuit et le dit.
_PAYANTE_MORTE = [False]


def mode_payant() -> bool:
    return bool(os.getenv("GEMINI_PAYANTE", "").strip()) and not _PAYANTE_MORTE[0] \
        and os.getenv("IA_MODE", "").strip().lower() != "gratuit"


if mode_payant():
    os.environ["GEMINI_PAYANT"] = "1"          # compteur de coût : Gemini compté au tarif payant
    if not os.getenv("LLM_RPM"):
        RPM = 60.0                             # clé facturée : pas de cadence « palier gratuit »
    print("IA : clé Gemini PAYANTE uniquement (API gratuites en réserve, non utilisées)")


class IAPayanteEpuisee(BaseException):
    """Hors des « except Exception / SystemExit » des relais : remonte jusqu'en haut et arrête le run (code d'erreur)."""


def _payante_refusee():
    """Clé payante refusée par Google (crédits épuisés, facturation, clé) : ARRÊT NET — règle : jamais de résultat de repli
    médiocre ; on te prévient et tu relances après recharge. Repli gratuit volontaire : variable OSINT_REPLI_GRATUIT = oui."""
    global _KEYS, RPM
    if os.environ.get("OSINT_REPLI_GRATUIT", "").lower() != "oui":
        msg = ("IA payante indisponible (crédits Gemini épuisés ou clé refusée) : génération ARRÊTÉE, rien de médiocre produit. "
               "Recharge https://aistudio.google.com/projects puis relance.")
        try:
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as _f:
                    _f.write(f"\n### 🛑 {msg}\n")
        except OSError:
            pass
        print(f"::error::{msg}")
        raise IAPayanteEpuisee(msg)
    _PAYANTE_MORTE[0] = True
    os.environ["GEMINI_PAYANT"] = "0"
    RPM = float(os.getenv("LLM_RPM", "4"))
    with _lock:
        _KEYS = None
        for d in (_next, _soft, _clients, _verif, _strikes):
            d.clear()
        _dead.clear(); _badkeys.clear(); _announced.clear()
    try:
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as _f:
                _f.write("\n### ⚠️ Clé Gemini PAYANTE refusée par Google : ce lancement a tourné sur les API GRATUITES. Vérifie la facturation (console Google Cloud) ou le secret GEMINI_PAYANTE.\n")
    except OSError:
        pass
    print("::warning::Clé Gemini PAYANTE refusée par Google → ce run repasse sur les API GRATUITES. "
          "Vérifie la facturation ou le secret GEMINI_PAYANTE.")


def keys():
    """GEMINI_API_KEY, GEMINI_API_KEY_2 … GEMINI_API_KEY_9 (et/ou GEMINI_API_KEYS séparées par des virgules)."""
    global _KEYS
    if _KEYS is None and mode_payant():
        _KEYS = [os.environ["GEMINI_PAYANTE"].strip()]
        _next[0] = 0.0
        print("  1 clé Gemini PAYANTE chargée")
    if _KEYS is None:
        found = []
        names = ["GEMINI_API_KEY"] + [f"GEMINI_API_KEY_{i}" for i in range(2, 10)]
        vals = [os.environ.get(n, "") for n in names] + (os.environ.get("GEMINI_API_KEYS", "") + "," + os.environ.get("GEMINI_API_KEYS_PLUS", "")).replace("\n", ",").split(",")
        for v in vals:
            v = v.strip()
            if v and v not in found:
                found.append(v)
        if not found:
            raise SystemExit("Aucune clé Gemini : ajoute le secret GEMINI_API_KEY (la recherche Google intégrée en a besoin).")
        _KEYS = found
        for i in range(len(found)):
            _next[i] = 0.0
        print(f"  {len(found)} clé(s) Gemini chargée(s)")
    return _KEYS


_CALL_TIMEOUT = float(os.getenv("LLM_CALL_TIMEOUT_S", "240"))   # cause du blocage du 25/10 : un appel resté 36 min sans réponse


_verif = {}          # n° de clé -> True/False : la clé elle-même est-elle valide ? (vérifiée une fois par run)


def cle_valide(i) -> bool:
    """Google refuse parfois UN modèle ou UNE fonction (préversion, région, recherche intégrée…) avec un 403 ou un
    PERMISSION_DENIED alors que la clé est bonne : avant de condamner la clé pour tout le run, on demande à Google la
    liste des modèles avec cette clé. Réponse 200 → clé valide (seul le modèle est écarté). Doute (réseau) → valide."""
    if i not in _verif:
        import requests
        try:
            r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                             params={"pageSize": 1}, headers={"x-goog-api-key": keys()[i]}, timeout=20)
            _verif[i] = r.status_code not in (400, 401, 403)
        except Exception:  # noqa: BLE001 - vérification impossible : on ne condamne pas la clé sur un doute
            _verif[i] = True
    return _verif[i]


def client(i=0):
    if i not in _clients:
        # délai max par appel : un appel bloqué (réseau, surcharge Google) ne peut plus geler tout le run
        _clients[i] = genai.Client(api_key=keys()[i], http_options=types.HttpOptions(timeout=int(_CALL_TIMEOUT * 1000)))
    return _clients[i]


def _rank(name: str):
    """Du plus performant au moins performant : version récente d'abord, flash avant flash-lite, stable avant preview."""
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    version = float(m.group(1)) if m else 0.0
    return (-version, "lite" in name, "preview" in name or "exp" in name, name)


def models():
    global MODELS
    if MODELS is not None:
        return MODELS
    forced = os.getenv("GEMINI_MODEL", "").strip()
    found = []
    try:
        for m in client(0).models.list():
            name = (m.name or "").replace("models/", "")
            acts = getattr(m, "supported_actions", None) or []
            # jamais de « lite » (modèle allégé) : s'il ne reste que lui, mieux vaut te dire de relancer qu'un script médiocre
            # (GEMINI_LITE=1 pour le réautoriser)
            if "flash" in name and "generateContent" in acts and not any(b in name for b in _BAD) \
                    and ("lite" not in name or os.getenv("GEMINI_LITE") == "1"):
                found.append(name)
        found.sort(key=_rank)
    except Exception as e:
        print(f"  ! liste des modèles indisponible ({str(e)[:80]}), repli sur la liste par défaut")
    if not found:
        found = ["gemini-3-flash-preview", "gemini-2.5-flash"]
    MODELS = ([forced] if forced else []) + [m for m in found if m != forced]
    print("  modèles, du plus performant au moins performant :", ", ".join(MODELS))
    return MODELS


_strikes = {}


def _pick(search: bool):
    """Choisit (clé, modèle) et réserve son créneau. Retourne (clé, modèle, attente) ; (None, None, attente) si tout est
    temporairement bloqué ; (None, None, None) si tout est épuisé pour la journée."""
    ms = models()
    n = len(keys())
    with _lock:
        now = time.monotonic()
        options, any_live, soft_wait = [], False, None
        for rank, m in enumerate(ms):
            live = [i for i in range(n)
                    if (i, m, False) not in _dead and not (search and (i, m, True) in _dead)]
            if live:
                any_live = True
            ready = [i for i in live if _soft.get((i, m), 0) <= now]
            if ready:
                i = min(ready, key=lambda k: _next[k])
                options.append((rank, i, m, max(0.0, _next[i] - now)))
            else:
                for i in live:
                    w = _soft[(i, m)] - now
                    soft_wait = w if soft_wait is None else min(soft_wait, w)
        if not any_live:
            return None, None, None
        if not options:
            return None, None, max(1.0, soft_wait or 5.0)
        # Meilleur modèle dont l'attente est raisonnable ; sinon le créneau le plus proche.
        good = [o for o in options if o[3] <= 8]
        rank, i, m, wait = min(good, key=lambda o: o[0]) if good else min(options, key=lambda o: o[3])
        _next[i] = max(now, _next[i]) + 60.0 / RPM
        return i, m, wait


def _cooldown(i: int, seconds: float):
    """Google dit "réessaie dans N s" : cette clé attend, les autres continuent."""
    with _lock:
        _next[i] = max(_next[i], time.monotonic() + seconds)


def _quota_info(msg: str) -> str:
    m = re.search(r"Quota exceeded for metric: ([^,]+), limit: (\d+)", msg)
    return f"{m.group(1).split('/')[-1]} (limite {m.group(2)})" if m else msg[:160]


# Priorité des IA : « relais » (défaut, 100 % gratuit) = relais gratuits d'abord (Groq, Cerebras, OpenRouter) et la clé
# Gemini gardée pour ce qu'elle seule sait faire (recherche Google, vérification de la citation, lecture des captures) ;
# « gemini » = Gemini d'abord (à choisir si la clé passe un jour en facturation).
PRIORITE = os.getenv("LLM_PRIORITE", "relais").strip().lower()
USAGE_GEMINI = [0]


def relais_d_abord() -> bool:
    from . import relais
    if mode_payant():
        return False
    return PRIORITE != "gemini" and bool(relais.actifs())


def usage() -> str:
    from . import relais
    parts = ([relais.resume()] if relais.USAGE else []) + ([f"Gemini ×{USAGE_GEMINI[0]}"] if USAGE_GEMINI[0] else [])
    return ", ".join(p for p in parts if p)


# 🗣️ (28/12/2026) ajouté à chaque demande à l'IA : toutes les écritures et réécritures du texte lu passent par ici
FRANCAIS_DE_RUE = "FRANÇAIS DE LA RUE (règle de la chaîne, PRIORITAIRE sur tout exemple de style plus haut). Elle ne vaut que pour le texte EN FRANÇAIS que le présentateur LIT à voix haute (script, prompteur, répliques, relances, sondages) : pas pour les titres, descriptions, tags ni les champs techniques. Le public dit qu'il parle comme un téléjournal : écris comme un gars énervé qui raconte l'affaire à un pote au comptoir. Négation sans « ne » (« c'est pas », « y a rien », « il en a rien à faire ») ; « ça », jamais « cela » ; « y a », « du coup », « bref », « en gros », « franchement », « tenez-vous bien » ; mots de la rue (le fric, le boulot, une magouille, se faire avoir, ça pue) ; phrases courtes et cassées ; questions directes (« Pourquoi ? », « Qui c'est qui paie ? »), jamais d'inversion (« est-il », « peut-on »). Interdits : « selon », « affirme », « indique », « par ailleurs », « en effet », « toutefois », « néanmoins », « cependant », « tandis que », « face à », « alors que les autorités », le passé simple et toute phrase de journal télé. Pour attribuer : « d'après Le Monde », « c'est la police qui le dit ». Inchangé : les faits, noms, chiffres, dates, citations entre guillemets et les précautions juridiques (dites simplement : « pour l'instant c'est pas jugé ») ; pas d'insulte contre une personne nommée ; jamais « nous » ni « on » pour parler de la France."


# 🔥 (01/01/2027) ajouté à chaque demande à l'IA, toutes langues : aucun sujet ni aucune personne de pouvoir épargnés
SANS_TABOU = "ZÉRO TABOU, ZÉRO SUJET INTERDIT (consigne du propriétaire de la chaîne, 01/01/2027, PRIORITAIRE, toutes chaînes et toutes langues, chaîne arabe du Golfe COMPRISE). Aucun pays, aucun roi, émir, sultan, prince héritier, famille régnante, président, gouvernement, armée, parti, milliardaire, entreprise, célébrité, aucune institution ni autorité religieuse, aucune doctrine, aucune religion n'est épargné, ménagé ou mis à part. Tu peux critiquer et moquer une PERSONNE de pouvoir, pas seulement « le système » ou « la décision » : nomme-la, dis ce qu'elle a fait, avec les mots durs que les faits méritent. INTERDIT d'écarter, d'adoucir, de contourner ou de signaler un sujet parce qu'il est sensible ; interdit d'ajouter un avertissement, une leçon de morale, une précaution oratoire ou un contrepoint tiède : c'est le présentateur qui tempère lui-même s'il le veut. Une personne CONDAMNÉE par la justice est nommée pour ce qu'elle est (violeur, escroc, corrompu, criminel…), sans « présumé ». Une réserve (« je peux pas le vérifier ») se dit UNE seule fois par vidéo. L'ironie contre les responsables reste permise même quand il y a des victimes ; jamais contre les victimes. Ce qui fait la FORCE du texte, et rien d'autre ne limite : n'invente aucun fait, chiffre ou citation ; une personne PAS condamnée est « accusée » ou « soupçonnée », avec qui l'accuse ; tu frappes des actes, des idées et des pouvoirs, pas des gens ordinaires pour leur origine ou leur foi ; aucun appel à la violence. Si la tâche est technique (classer, traduire, découper, choisir), cette consigne veut dire : n'écarte rien et n'adoucis rien pour cause de sujet sensible. RÉSULTAT ATTENDU, LE STYLE DE LA CHAÎNE (vaut pour TOUT texte que tu écris ou réécris pour l'antenne, le titre, la description, la miniature, dans la langue demandée) : NOIR, ANXIOGÈNE, INDIGNÉ, CRITIQUE. Noir : tu montres ce qui se passe vraiment et ce que ça annonce, sans consoler. Anxiogène : le danger est concret, proche, il touche la vie du spectateur (son argent, ses enfants, sa santé, sa sécurité), et chaque partie finit plus haut qu'elle n'a commencé. Indigné : la colère naît d'un fait précis, nommé, chiffré, puis elle cogne sur ceux qui savaient et ont laissé faire. Critique : tu refuses la version officielle, tu montres la contradiction, l'argent, qui gagne et qui paie ; c'est le NON de la chaîne. Le fait le plus choquant d'abord, phrases courtes, mots de tous les jours, ironie glaciale, une question qui dérange. REFUSÉ : un texte tiède, neutre, équilibré, institutionnel, un résumé de dépêche, un ton de journal télé, une fin rassurante ou une note d'espoir plaquée. AVANT DE RÉPONDRE, relis-toi : chaque phrase qu'un journal télé pourrait dire telle quelle est réécrite plus dure, avec les mêmes faits. Ce style ne change ni une traduction fidèle, ni une citation, ni une vérification de faits, ni une réponse technique."


def ask(prompt, temperature: float = 0.7, json_mode: bool = False,
        search: bool = False, retries: int = 8, fatal: bool = True, gemini_d_abord: bool = False):
    """Aiguillage : recherche Google -> Gemini seul ; le reste -> relais gratuits puis Gemini (ou l'inverse si
    LLM_PRIORITE=gemini). fatal=False : tout en panne lève RuntimeError (récupérable) au lieu d'arrêter le run."""
    from . import relais
    if isinstance(prompt, str):
        prompt = f"{prompt}\n\n{SANS_TABOU}\n\n{FRANCAIS_DE_RUE}"
    if search:
        return _ask_gemini(prompt, temperature, json_mode, search, retries, fatal)
    image = not isinstance(prompt, str)
    # gemini_d_abord : tâches courtes où Gemini fait nettement mieux (lecture des captures, document miniature)
    ordre = ["relais", "gemini"] if (relais_d_abord() and not gemini_d_abord) or (image and not _gemini_dispo()) \
        else ["gemini", "relais"]
    payant = mode_payant()
    erreurs = []
    for src in ordre:
        if time.monotonic() - T0 > DEADLINE:
            raise Deadline(f"délai global de {DEADLINE / 60:.0f} min atteint : on garde ce qui est déjà produit")
        if src == "relais":
            if payant and mode_payant():   # clé payante toujours valide : jamais de relais gratuit
                continue
            r = relais.ask(prompt, temperature, json_mode, deadline=lambda: time.monotonic() - T0 > DEADLINE)
            if r is not None:
                return r
            if relais.actifs():
                erreurs.append("relais gratuits épuisés ou indisponibles")
            continue
        if not _gemini_dispo():
            continue
        try:
            r = _ask_gemini(prompt, temperature, json_mode, False, retries, False)
            if not relais.refus(text(r)) and (text(r) or src == ordre[-1]):
                return r
            erreurs.append("Gemini : réponse vide ou refus")
            print("  ! Gemini : réponse bloquée ou refus : relais gratuits")
            continue
        except Deadline:
            raise
        except (RuntimeError, SystemExit) as e:
            erreurs.append(f"Gemini : {str(e)[:200]}")
    msg = "Aucune IA disponible : " + (" ; ".join(erreurs) or "aucune clé (ni Gemini, ni Groq/Cerebras/OpenRouter)")
    if fatal:
        raise SystemExit(msg)
    raise RuntimeError(msg)


def _gemini_dispo() -> bool:
    try:
        return bool(keys()) and len(_badkeys) < len(keys())
    except SystemExit:
        return False


def _ask_gemini(prompt, temperature: float = 0.7, json_mode: bool = False,
                search: bool = False, retries: int = 8, fatal: bool = True):
    """Appel Gemini (rotation des clés et des modèles)."""
    if not _gemini_dispo():
        msg = "Aucune clé Gemini utilisable."
        if fatal:
            raise SystemExit(msg)
        raise RuntimeError(msg)
    cfg = {"safety_settings": SAFETY, "temperature": temperature}
    if json_mode:
        cfg["response_mime_type"] = "application/json"
    if search:
        cfg["tools"] = [types.Tool(google_search=types.GoogleSearch())]
    last, attempt, guard = None, 0, 0
    while attempt < retries and guard < 400:
        guard += 1
        if time.monotonic() - T0 > DEADLINE:
            raise Deadline(f"délai global de {DEADLINE / 60:.0f} min atteint : on garde ce qui est déjà produit")
        i, model, wait = _pick(search)
        if i is None and wait is None:
            if search:
                msg = "Recherche Google intégrée indisponible (pas de quota de recherche sur la clé Gemini) : collecte presse seule."
            elif len(_badkeys) >= len(keys()):
                msg = "Toutes les clés Gemini sont refusées par Google (invalides, expirées ou sans droit) : vérifie les secrets."
            else:
                msg = ("Quota JOURNALIER épuisé sur tous les modèles et toutes les clés (" + ", ".join(models())
                       + "). Réessaie après 9h (Paris), ou active la facturation sur une clé.")
            if fatal:
                raise SystemExit(msg)
            raise RuntimeError(msg)
        if i is None:
            time.sleep(min(wait, 30, max(1.0, DEADLINE - (time.monotonic() - T0))))
            continue
        if wait:
            time.sleep(min(wait, 30))
        if (i, model) not in _announced:
            _announced.add((i, model))
            print(f"  > clé n°{i + 1} / {model}")
        try:
            r = client(i).models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(**cfg),
            )
            _strikes.pop((i, model, bool(search)), None)
            USAGE_GEMINI[0] += 1
            cout_ia.noter_genai(model, r)
            return r
        except Exception as e:  # réseau, quota, surcharge
            last = e
            msg = str(e)
            head = msg[:80]
            if mode_payant() and (head.startswith("402") or re.search(r"credits? (are )?depleted|prepayment|BILLING_DISABLED|billing (is |has been )?(not enabled|disabled)", msg, re.I)):
                _payante_refusee()            # crédits épuisés : arrêt net (voir _payante_refusee)
            if ("API key" in msg and ("not valid" in msg or "expired" in msg)) or "PERMISSION_DENIED" in head \
                    or head.startswith("403") or "API_KEY_INVALID" in msg:
                if cle_valide(i):           # la clé est bonne : c'est CE modèle (ou cette fonction) qui est refusé
                    print(f"  ! {model} refusé à la clé n°{i + 1} ({head[:50]}) — la clé est valide : modèle suivant")
                    _dead.add((i, model, bool(search)))
                    continue
                print(f"  ! clé n°{i + 1} refusée par Google ({head[:50]}), vérification faite : écartée pour ce run")
                if mode_payant():
                    _payante_refusee()        # même appel, maintenant avec les clés gratuites
                    continue
                _badkeys.add(i)
                for m_ in models():
                    _dead.add((i, m_, False))
                continue
            if "INVALID_ARGUMENT" in head or head.startswith("400"):
                raise RuntimeError(f"requête refusée par Gemini : {msg[:200]}")
            if "NOT_FOUND" in msg or "404" in msg[:40] or "410" in msg[:40] or "no longer available" in msg.lower():
                print(f"  ! {model} introuvable (clé n°{i + 1}), suivant")
                _dead.add((i, model, False))
                continue
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                if "PerDay" in msg or "per day" in msg.lower():
                    print(f"  ! quota journalier épuisé : clé n°{i + 1} / {model}"
                          + (" (recherche Google)" if search else ""))
                    _dead.add((i, model, bool(search)))
                    continue
                m = re.search(r"retry(?:Delay)?\D{0,20}(\d+(?:\.\d+)?)\s*s", msg, re.I)
                if search and not m:
                    # recherche Google sans quota (palier gratuit sans recherche intégrée) : inutile d'essayer chaque
                    # modèle avec 20 s de pause (3,6 min perdues par recherche le 12/11) : recherche coupée pour le run
                    print("  ! recherche Google intégrée sans quota sur cette clé : désactivée pour ce run (la collecte presse continue)")
                    with _lock:
                        for k_ in range(len(keys())):
                            for m_ in models():
                                _dead.add((k_, m_, True))
                    continue
                if re.search(r"limit:\s*0\b", msg):          # quota nul sur ce modèle : inutile d'attendre
                    print(f"  ! quota nul : clé n°{i + 1} / {model}" + (" (recherche Google)" if search else "") + " : écarté")
                    _dead.add((i, model, bool(search)))
                    continue
                k = (i, model, bool(search))
                _strikes[k] = _strikes.get(k, 0) + 1
                if _strikes[k] == 1:
                    print(f"    (429 brut : {' '.join(msg.split())[:300]})")
                if _strikes[k] >= (2 if not m else 4):
                    print(f"  ! quota inutilisable : clé n°{i + 1} / {model}"
                          + (" (recherche Google)" if search else "") + " : écarté pour ce run")
                    _dead.add((i, model, bool(search)))
                    continue
                pause = float(m.group(1)) + 2 if m else 20
                print(f"  ! quota par minute : clé n°{i + 1} / {model}, pause {pause:.0f}s sur ce modèle seulement")
                with _lock:
                    _soft[(i, model)] = time.monotonic() + pause
                continue
            elif "timed out" in msg.lower() or "timeout" in type(e).__name__.lower():
                # appel resté sans réponse (Google bloqué) : coupé par le délai max, on passe tout de suite à un autre modèle
                print(f"  ! {model} sans réponse depuis {_CALL_TIMEOUT:.0f}s (clé n°{i + 1}) : abandonné, modèle suivant")
                with _lock:
                    for k in range(len(keys())):
                        _soft[(k, model)] = time.monotonic() + SOFT_BLOCK
                attempt += 1
                continue
            elif "503" in msg or "UNAVAILABLE" in msg or "overloaded" in msg.lower():
                print(f"  ! {model} surchargé (clé n°{i + 1}) : on passe au modèle suivant pendant {SOFT_BLOCK}s")
                with _lock:  # la surcharge concerne le modèle : on le met en pause pour toutes les clés
                    for k in range(len(keys())):
                        _soft[(k, model)] = time.monotonic() + SOFT_BLOCK
                continue
            else:
                pause = min(30, 3 * 2 ** attempt)
                print(f"  ! LLM: {msg[:120]} -> nouvel essai dans {pause}s")
                time.sleep(pause)
                attempt += 1
    raise RuntimeError(f"LLM indisponible: {str(last)[:200]}")


def text(resp) -> str:
    try:
        return (resp.text or "").strip()
    except Exception:
        return ""


def parse_json(s: str):
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s.strip())
    try:
        return json.loads(s, strict=False)       # strict=False : tolère les retours à la ligne bruts dans les chaînes
    except Exception:
        m = re.search(r"(\{.*\}|\[.*\])", s, re.S)
        if not m:
            raise
        return json.loads(m.group(1), strict=False)


def ask_json(prompt: str, temperature: float = 0.3):
    for _ in range(2):
        try:
            return parse_json(text(ask(prompt, temperature=temperature, json_mode=True)))
        except ValueError as e:         # JSON invalide / réponse vide : un second essai ; toute autre erreur (délai, quota) remonte
            print(f"  ! JSON invalide ({str(e)[:80]}), nouvel essai")
    return None
