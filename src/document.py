"""📄 DOCUMENT À COMMENTER (27/12/2026) — lecture d'un PDF ou de photos d'un document (rapport, loi, article de presse,
courrier, capture…) : texte LIGNE PAR LIGNE avec la position de chaque ligne sur sa page (pour que le Montage affiche et
surligne EXACTEMENT le passage que tu lis).

  • PDF avec texte : lu tel quel (positions exactes) ; page scannée (presque sans texte) → lue par Gemini comme une photo ;
  • photo : remise droite (redressement de la feuille si elle est nettement visible, rotation EXIF), puis lue par Gemini
    (texte mot pour mot + cadre de chaque ligne) ;
  • les pages utilisées sont exportées en JPEG (celles-là mêmes dont les positions sont données) → le Montage n'a rien à
    recalculer : positions et images vont ensemble.

Représentation : pages = [{"n", "src", "w", "h", "lignes": [{"t": texte, "b": [x0, y0, x1, y1] en fractions 0–1}]}]."""
from __future__ import annotations

import os
import re
import unicodedata
from difflib import SequenceMatcher

from . import llm

IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff")
PDF_EXT = (".pdf",)
MAX_PAGES_TEXTE = 400        # PDF texte : lu en entier jusque-là
MAX_PAGES_OCR = 30           # pages scannées / photos lues par Gemini (coût) : au-delà, ignorées (dit dans le journal)
RENDU_LARGEUR = 2000         # largeur des pages exportées (px) : nette en plein écran 1080p et zoomée sur un passage


def est_document(nom: str) -> bool:
    return os.path.splitext(nom.lower())[1] in IMG_EXT + PDF_EXT


# ------------------------------------------------------------------ normalisation (comparaison texte du doc ↔ citation)
def norm_tokens(t: str) -> list[str]:
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("œ", "oe").replace("æ", "ae").replace("’", "'")
    return re.findall(r"[a-z0-9\u0600-\u06ff]+", t)


# ------------------------------------------------------------------ photos : remise à plat
def _ouvrir_image(path: str):
    from PIL import Image, ImageOps
    try:
        if path.lower().endswith((".heic", ".heif")):
            try:
                import pillow_heif  # noqa: F401
                pillow_heif.register_heif_opener()
            except ImportError:
                pass
        im = Image.open(path)
        im = ImageOps.exif_transpose(im)
        return im.convert("RGB")
    except Exception as e:  # noqa: BLE001
        print(f"   ! image illisible ({os.path.basename(path)}) : {str(e)[:80]}")
        return None


def redresser(im):
    """Feuille photographiée de biais : si ses 4 coins sont nettement visibles (grand quadrilatère clair), elle est remise
    à plat (vue « scanner ») ; sinon l'image est gardée telle quelle (jamais de déformation hasardeuse)."""
    import cv2
    import numpy as np
    a = np.array(im)
    h, w = a.shape[:2]
    k = 900.0 / max(h, w)
    sm = cv2.resize(a, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    g = cv2.GaussianBlur(cv2.cvtColor(sm, cv2.COLOR_RGB2GRAY), (5, 5), 0)
    ed = cv2.dilate(cv2.Canny(g, 40, 120), np.ones((3, 3), np.uint8))
    cs, _ = cv2.findContours(ed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in sorted(cs, key=cv2.contourArea, reverse=True)[:5]:
        ap = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(ap) == 4 and cv2.isContourConvex(ap):
            best = ap.reshape(4, 2).astype("float32") / k
            break
    if best is None:
        return im
    aire = cv2.contourArea(best)
    if aire < 0.35 * w * h or aire > 0.97 * w * h:      # trop petit (un détail) ou déjà toute l'image : rien à faire
        return im
    s, d = best.sum(1), np.diff(best, axis=1).ravel()
    tl, br, tr, bl = best[np.argmin(s)], best[np.argmax(s)], best[np.argmin(d)], best[np.argmax(d)]
    W = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    H = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    if W < 300 or H < 300:
        return im
    M = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], "float32"), np.array([[0, 0], [W, 0], [W, H], [0, H]], "float32"))
    from PIL import Image
    print("   feuille remise à plat (photo prise de biais)")
    return Image.fromarray(cv2.warpPerspective(a, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE))


def _taille(im, largeur=RENDU_LARGEUR):
    from PIL import Image
    if im.width > largeur:
        im = im.resize((largeur, round(im.height * largeur / im.width)), Image.LANCZOS)
    return im


# ------------------------------------------------------------------ lecture par Gemini (photo / page scannée)
OCR_PROMPT = """Cette image est une page de document (rapport, loi, article de presse, courrier, capture d'écran…).
Transcris TOUT le texte lisible, LIGNE PAR LIGNE, dans l'ordre de lecture, MOT POUR MOT dans sa langue d'origine (aucune
correction, aucune traduction, aucun résumé). Ignore les éléments purement décoratifs. Pour CHAQUE ligne, donne son cadre
"box" = [ymin, xmin, ymax, xmax] en entiers de 0 à 1000 (proportion de la hauteur / largeur de l'image).
Réponds en JSON : {"langue": "code ISO à 2 lettres du texte", "lignes": [{"t": "texte de la ligne", "box": [ymin, xmin, ymax, xmax]}]}"""


def lire_image_gemini(path: str) -> tuple[list, str]:
    from google.genai import types
    with open(path, "rb") as fh:
        part = types.Part.from_bytes(data=fh.read(), mime_type="image/jpeg")
    for essai in range(2):
        try:
            r = llm.ask([part, OCR_PROMPT], temperature=0.0, json_mode=True, retries=4, fatal=False, gemini_d_abord=True)
            j = llm.parse_json(llm.text(r))
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "IAPayanteEpuisee":
                raise
            print(f"   ! lecture de la page impossible ({str(e)[:90]})")
            continue
        if isinstance(j, list):
            j = {"lignes": j}
        out = []
        for x in (j or {}).get("lignes") or []:
            if not isinstance(x, dict):
                continue
            t = " ".join(str(x.get("t") or "").split())
            b = x.get("box") or x.get("box_2d")
            if not t or not isinstance(b, (list, tuple)) or len(b) != 4:
                continue
            try:
                y0, x0, y1, x1 = [min(1000.0, max(0.0, float(v))) / 1000.0 for v in b]
            except (TypeError, ValueError):
                continue
            if x1 - x0 < 0.005 or y1 - y0 < 0.003:
                continue
            out.append({"t": t, "b": [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]})
        if out:
            return out, str((j or {}).get("langue") or "")[:2].lower()
    return [], ""


# ------------------------------------------------------------------ chargement
def charger(fichiers: list[str], travail: str) -> dict:
    """Lit le document (un PDF, ou plusieurs photos = plusieurs pages, dans l'ordre des noms). Retourne
    {"pages": [...], "langue": code, "nb_pages": n, "ocr": nb pages lues par Gemini}."""
    import pymupdf
    os.makedirs(travail, exist_ok=True)
    pages, langues, n_ocr = [], [], 0
    for f in fichiers:
        ext = os.path.splitext(f.lower())[1]
        if ext in PDF_EXT:
            try:
                doc = pymupdf.open(f)
            except Exception as e:  # noqa: BLE001
                print(f"   ! PDF illisible ({os.path.basename(f)}) : {str(e)[:80]}")
                continue
            if doc.needs_pass:
                print(f"   ! PDF protégé par un mot de passe : {os.path.basename(f)} ignoré")
                continue
            print(f"   PDF « {os.path.basename(f)} » : {doc.page_count} page(s)")
            for i, pg in enumerate(doc):
                if i >= MAX_PAGES_TEXTE:
                    print(f"   ! PDF de plus de {MAX_PAGES_TEXTE} pages : la suite est ignorée")
                    break
                W, H = pg.rect.width, pg.rect.height
                lignes = []
                for bl in pg.get_text("dict").get("blocks", []):
                    for ln in bl.get("lines", []):
                        t = " ".join("".join(s.get("text", "") for s in ln.get("spans", [])).split())
                        if not t:
                            continue
                        x0, y0, x1, y1 = ln["bbox"]
                        lignes.append({"t": t, "b": [round(max(0, x0 / W), 4), round(max(0, y0 / H), 4),
                                                     round(min(1, x1 / W), 4), round(min(1, y1 / H), 4)]})
                entree = {"n": len(pages) + 1, "src": f, "pdf_page": i, "w": W, "h": H, "lignes": lignes, "lu": "texte"}
                if sum(len(x["t"]) for x in lignes) < 40:      # page scannée : lue comme une photo
                    if n_ocr >= MAX_PAGES_OCR:
                        continue
                    img = os.path.join(travail, f"p{len(pages) + 1:03d}.jpg")
                    pix = pg.get_pixmap(matrix=pymupdf.Matrix(RENDU_LARGEUR / W, RENDU_LARGEUR / W))
                    pix.save(img)
                    lg, lang = lire_image_gemini(img)
                    n_ocr += 1
                    entree.update(lignes=lg, lu="ocr", img=img)
                    if lang:
                        langues.append(lang)
                pages.append(entree)
        elif ext in IMG_EXT:
            if n_ocr >= MAX_PAGES_OCR:
                print(f"   ! plus de {MAX_PAGES_OCR} photos : {os.path.basename(f)} ignorée")
                continue
            im = _ouvrir_image(f)
            if im is None:
                continue
            im = _taille(redresser(im))
            img = os.path.join(travail, f"p{len(pages) + 1:03d}.jpg")
            im.save(img, quality=92)
            lg, lang = lire_image_gemini(img)
            n_ocr += 1
            if lang:
                langues.append(lang)
            pages.append({"n": len(pages) + 1, "src": f, "w": im.width, "h": im.height, "lignes": lg, "lu": "ocr", "img": img})
            print(f"   photo « {os.path.basename(f)} » : {len(lg)} ligne(s) lue(s)")
    langue = max(set(langues), key=langues.count) if langues else ""
    return {"pages": pages, "langue": langue, "nb_pages": len(pages), "ocr": n_ocr}


def texte_pages(D: dict, max_car: int = 120000) -> str:
    """Le texte du document, page par page (« [p.3] … »), pour l'IA — coupé à max_car caractères."""
    out, n = [], 0
    for p in D["pages"]:
        bloc = f"[p.{p['n']}]\n" + "\n".join(x["t"] for x in p["lignes"])
        if n + len(bloc) > max_car:
            out.append(f"[… document coupé à la page {p['n']} pour l'IA ({D['nb_pages']} pages au total)]")
            break
        out.append(bloc)
        n += len(bloc)
    return "\n\n".join(out)


def exporter_page(p: dict, travail: str) -> str:
    """Image JPEG de la page (celle dont les positions sont données)."""
    if p.get("img") and os.path.exists(p["img"]):
        return p["img"]
    import pymupdf
    img = os.path.join(travail, f"p{p['n']:03d}.jpg")
    doc = pymupdf.open(p["src"])
    pg = doc[p["pdf_page"]]
    z = RENDU_LARGEUR / pg.rect.width
    pg.get_pixmap(matrix=pymupdf.Matrix(z, z)).save(img)
    p["img"] = img
    return img


# ------------------------------------------------------------------ retrouver une citation dans le document
def localiser(D: dict, citation: str, page: int | None = None, seuil: float = 0.82) -> dict | None:
    """Retrouve la citation (mot pour mot, à la ponctuation près) dans le document. Retourne
    {"page", "texte" (le texte EXACT du document), "lignes": [{"i", "b" (cadre de la partie citée de la ligne)}]} ou None.
    Cherche d'abord sur la page indiquée, puis ses voisines, puis partout."""
    cible = norm_tokens(citation)
    if len(cible) < 3:
        return None
    ordre = list(range(len(D["pages"])))
    if page:
        k = page - 1
        ordre = sorted(ordre, key=lambda i: (abs(i - k) > 1, abs(i - k)))
    meilleur = None
    for pi in ordre:
        p = D["pages"][pi]
        toks, pos = [], []                       # jetons de la page + (ligne, début, fin du mot dans la ligne)
        for li, ln in enumerate(p["lignes"]):
            for m in re.finditer(r"[^\W_]+", ln["t"]):
                for t in norm_tokens(m.group()):
                    toks.append(t)
                    pos.append((li, m.start(), m.end()))
        if not toks:
            continue
        n = len(cible)
        firsts = {cible[0], cible[1] if n > 1 else cible[0]}
        for j in range(len(toks)):
            if toks[j] not in firsts:
                continue
            for dl in (0, -1, 1, -2, 2):
                L = n + dl
                if L < 3 or j + L > len(toks):
                    continue
                r = SequenceMatcher(None, cible, toks[j:j + L], autojunk=False).ratio()
                if not meilleur or r > meilleur[0]:
                    meilleur = (r, pi, j, j + L, pos)
        if meilleur and meilleur[0] >= 0.97:
            break
        if meilleur and meilleur[0] >= seuil and page and abs(meilleur[1] - (page - 1)) <= 1:
            break
    if not meilleur or meilleur[0] < seuil:
        return None
    r, pi, a, b, pos = meilleur
    p = D["pages"][pi]
    par_ligne = {}
    for k in range(a, b):
        li, c0, c1 = pos[k]
        lo, hi = par_ligne.get(li, (c0, c1))
        par_ligne[li] = (min(lo, c0), max(hi, c1))
    lignes, morceaux = [], []
    dern = max(par_ligne)
    for li in sorted(par_ligne):
        c0, c1 = par_ligne[li]
        t = p["lignes"][li]["t"]
        if li == dern:          # ponctuation / unité collée à la fin de la citation (« 117 % », « 70 M€ », « brut. »)
            m = re.match(r"(?:\s?[%€$£‰]|[.,;:!?…»)\]\"”’]+)+", t[c1:])
            if m:
                c1 += len(m.group(0))
        x0, y0, x1, y1 = p["lignes"][li]["b"]
        n = max(1, len(t))
        # partie citée de la ligne : proportionnelle aux caractères (citation qui commence / finit en milieu de ligne)
        fx0 = x0 + (x1 - x0) * (c0 / n) if c0 > 0 else x0
        fx1 = x0 + (x1 - x0) * (c1 / n) if c1 < n else x1
        lignes.append({"i": li, "b": [round(fx0, 4), y0, round(fx1, 4), y1]})
        morceaux.append(t[c0:c1])
    texte = " ".join(morceaux).strip()
    texte = re.sub(r"(\w)- (\w)", r"\1\2", texte)            # césure de fin de ligne
    return {"page": p["n"], "score": round(r, 3), "texte": texte, "lignes": lignes}
