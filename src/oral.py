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
