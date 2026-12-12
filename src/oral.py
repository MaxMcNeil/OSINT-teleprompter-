"""Phrases d'oral courtes (mesuré au tableau de bord : le public arrive du flux Shorts en plein milieu et part en ~30 s).

Dans les ~300 premiers mots d'un passage, une phrase de plus de 30 mots est coupée à une conjonction SÛRE (« , et » / « , mais » /
« ; ») la plus proche du milieu. Aucun mot n'est changé ni retiré ; jamais dans une citation ni une question ; jamais devant un
participe (« , et endommageant… »). Langues à alphabet latin seulement (l'arabe n'est pas touché)."""
import re

_CONJ = re.compile(r", (et|mais) |\s?; ")


def phrases_courtes(texte, limite=300):
    if not texte or re.search(r"[؀-ۿ]", texte):
        return texte
    out, vus = [], 0
    for p in re.split(r"(?<=[.!?…])\s+", texte.strip()):
        n = len(p.split())
        avant, vus = vus, vus + n
        if avant > limite or n <= 30 or "«" in p or '"' in p or p.rstrip().endswith("?"):
            out.append(p)
            continue
        cands = list(_CONJ.finditer(p))
        if not cands:
            out.append(p)
            continue
        m = min(cands, key=lambda c: abs(c.start() - len(p) / 2))
        g, d = p[:m.start()], p[m.end():]
        if len(g.split()) < 8 or len(d.split()) < 8 or re.match(r"\S+ant\b", d, re.I):
            out.append(p)
            continue
        suite = (m.group(1).capitalize() + " " + d) if m.group(1) else (d[:1].upper() + d[1:])
        out.append(f"{g}. {suite}")
    return " ".join(out)


# FINITION ORALE (12/12/2026, constat sur la War Room du jour) : étiquettes lues à l'antenne (« Contexte. », « Mécanisme. »,
# « Projection. »), tics d'IA (« À mon sens… », « Je pense… » dans chaque paragraphe), attribution orpheline (« Selon Democracy Now! »).
_ETIQ_SEULE = re.compile(r"^(?:le |la |l'|mon |ma )?(contexte|m[ée]canisme|projection|analyse|historique|parall[èe]le(?: historique)?|"
                         r"corr[ée]lations?|d[ée]cryptage|enjeux?|bilan|perspective|conclusion|r[ée]v[ée]lation|accroche)\s*[.:]\s*", re.I)
_TIC = re.compile(r"^(?:à mon sens|à mon avis|selon moi|je pense (?:également |aussi )?que|je pense|je crois que|mon analyse est la suivante|"
                  r"il me semble que)\s*[:,]?\s*", re.I)
_ORPH = re.compile(r"^(?:selon|d['’]apr[èe]s|source|sources)\b[^,;:.!?…]{0,40}[.!?…]$", re.I)


def finition_orale(texte, max_tics=1):
    """Retire étiquettes et attributions orphelines ; « à mon sens / je pense » gardé max_tics fois (la phrase reste, sans la formule).
    Langues à alphabet latin seulement (l'arabe n'est pas touché)."""
    if not texte or re.search(r"[؀-ۿ]", texte):
        return texte
    tics, out = 0, []
    for p in re.split(r"(?<=[.!?…])\s+(?=[A-ZÀ-Ý«\"“0-9])", texte.strip()):
        x = _ETIQ_SEULE.sub("", p)
        if _TIC.match(x):
            tics += 1
            if tics > max_tics:
                x = _TIC.sub("", x)
        x = x[:1].upper() + x[1:] if x else x
        if not x or len(x.split()) < 2 or (_ORPH.match(x.strip()) and len(x.split()) <= 6):
            continue
        out.append(x)
    return " ".join(out)
