"""CAHIER DES CHARGES SHORT (29/12/2026) : ce que le code vérifie sur chaque texte de Short, au lieu de faire confiance à l'IA."""
import re

MOTS_MIN, MOTS_MAX = 50, 140          # passage lu : ≈ 20 à 55 s
TEXTE_MAX = 80                        # commentaire : ta voix (≈ 30 s) + 15 s d'extraits
SALUT = re.compile(r"^\W*(bonjour|bonsoir|salut|coucou|bienvenue|hello|chers amis|mes amis|ciao|buongiorno|مرحبا|أهلا|اهلا|السلام عليكم|صباح الخير|مساء الخير|أهلاً|مرحباً)\b", re.I)
ABO = re.compile(r"abonne[sz]?[- ](toi|vous)|\babonnez\b|\blikez\b|lâche[sz]? un (like|pouce)|mette[zs] un (like|pouce)|\bpartage[sz]? (la|cette|ce|le) (vid|live|direct|short)|"
                 r"(activez|active) la cloche|clochette|(é|e)crivez\s+[«\"\d]|subscribe|iscriviti|اشتركوا? (في|بال)|فعّ?لوا? الجرس|ضعوا? (إ|ا)عجاب|شاركوا? (الفيديو|المقطع)", re.I)
PHRASE = re.compile(r"(?<=[.!?…؟])\s+")


def mots(t) -> int:
    return len(str(t or "").split())


def nettoyer(texte: str) -> str:
    """Retire les phrases de salutation d'ouverture et tout appel à s'abonner / liker / partager."""
    ph = [p for p in PHRASE.split(str(texte or "").strip()) if p and not ABO.search(p)]
    while ph and SALUT.match(ph[0]):
        reste = re.sub(r"^\W*[^,!.:…]{0,30}[,!.:…]\s*", "", ph[0], count=1)
        if reste and reste != ph[0] and mots(reste) >= 4:
            ph[0] = reste[:1].upper() + reste[1:]
        else:
            ph.pop(0)
    return " ".join(ph)


def passage_ok(texte: str) -> str:
    """Passage d'un live marqué SHORT : "" s'il est conforme, sinon la raison."""
    n = mots(texte)
    if not MOTS_MIN <= n <= MOTS_MAX:
        return f"{n} mots (il en faut {MOTS_MIN} à {MOTS_MAX}, soit 20 à 55 s)"
    if SALUT.match(texte):
        return "commence par une salutation"
    if ABO.search(texte):
        return "contient un appel à s'abonner / liker / partager"
    return ""


def defauts_commentaire(j: dict) -> list:
    """Script d'un Short « commentaire » : liste des règles non respectées (renvoyée à l'IA pour réécriture)."""
    blocs = j.get("blocs") or []
    paroles = [j.get("hook"), j.get("conclusion")] + [x.get(k) for x in blocs for k in ("annonce", "reaction")]
    out = []
    total = sum(mots(t) for t in paroles)
    if total > TEXTE_MAX:
        out.append(f"texte lu trop long : {total} mots, {TEXTE_MAX} maximum (hook + annonces + réactions + conclusion)")
    if any(SALUT.match(str(t or "")) for t in paroles[:1]):
        out.append("le hook commence par une salutation : commence par le fait choc")
    if any(ABO.search(str(t or "")) for t in paroles):
        out.append("retire tout appel à s'abonner, liker, partager ou écrire un commentaire précis")
    n = mots(j.get("accroche"))
    if not 3 <= n <= 6:
        out.append(f"\"accroche\" fait {n} mots : 3 à 6 mots")
    if not re.search(r"[?؟]|^\W*(pourquoi|comment|quel|qui |que |لماذا|كيف|ماذا|من |ما |هل)", str(j.get("titre") or ""), re.I):
        out.append("\"titre\" doit être une question ou une analyse (« Pourquoi… ? », « Quel impact… ? »)")
    h = len(re.findall(r"#\w+", str(j.get("description") or "")))
    if not 4 <= h <= 6:
        out.append(f"\"description\" contient {h} hashtags : 4 à 6")
    return out
