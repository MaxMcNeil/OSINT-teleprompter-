"""(Copie identique dans liveYOUTUBE-AUTO/scripts, Push-overlay/scripts/lib et OSINT-teleprompter-/src : garder les 3 pareilles.)
RÉFÉRENCEMENT YOUTUBE COMMUN À TOUS LES WORKFLOWS (règle du 23/12/2026, pour Claude et tous les WF).

Appliqué au dernier moment, juste avant l'envoi à YouTube (Shorts, Premières, posts 🐑, directs programmés, fiches à
coller) — quel que soit le workflow qui a écrit la fiche :
  1. MOTS INTERNES RETIRÉS des tags et hashtags : « warroom / war room », « faceless », « explainer », « prompteur »,
     « osint », « overlay »… (noms de tes outils : aucune recherche YouTube ne les tape, ils diluent le sujet).
  2. LES 3 VILLES PRINCIPALES du ou des pays dont parle la vidéo (2 pays au plus), en tags ET en hashtags, dans la langue
     de la chaîne : on capte les recherches locales (« Riyad », « الرياض »…). Chaîne FR : jamais de villes d'Afrique /
     Maghreb (règle du 04/12/2026 : public européen) ; La Mecque / Médine jamais utilisées (symboles religieux).
  3. LIMITES YOUTUBE respectées : tags ≤ 500 caractères (sinon YouTube refuse tout), 15 hashtags au plus (au-delà YouTube
     les ignore TOUS), virgule latine « , » entre les tags (jamais « ، »).
  4. CHAPITRES remis au format que YouTube reconnaît : premier à 00:00, au moins 3, ordre croissant, 10 s minimum entre
     deux ; « Chapitre 3 : » retiré du titre (place gagnée pour les mots-clés). Des chapitres invalides sont ignorés par
     YouTube : on les répare, et s'il en reste moins de 3 valides, le bloc est laissé tel quel avec un avertissement.
Jamais bloquant : la moindre erreur → fiche d'origine."""
from __future__ import annotations

import re
import sys
import unicodedata

# pays → (motifs de détection, villes FR, villes AR). Villes : les 3 plus grandes / plus recherchées.
PAYS = {
    "fr": (r"\bfran[cç](e|ais|aise)\b|\bparis\b|فرنسا|الفرنسي", ["Paris", "Marseille", "Lyon"], ["باريس", "مرسيليا", "ليون"]),
    "sa": (r"\barabie saoudite\b|\bsaoudien|\briyad|السعودي|الرياض|المملكة العربية", ["Riyad", "Djeddah", "Dammam"], ["الرياض", "جدة", "الدمام"]),
    "om": (r"\boman\b|\bomanais|\bmascate\b|عُمان|عمان|العماني|مسقط", ["Mascate", "Salalah", "Sohar"], ["مسقط", "صلالة", "صحار"]),
    "kw": (r"\bkowe[iï]t|الكويت|الكويتي", ["Koweït City", "Hawalli", "Al Ahmadi"], ["مدينة الكويت", "حولي", "الأحمدي"]),
    "ae": (r"\b[ée]mirats|\bduba[iï]\b|\babou dabi\b|الإمارات|الاماراتي|الإماراتي|دبي|أبوظبي", ["Dubaï", "Abou Dabi", "Charjah"], ["دبي", "أبوظبي", "الشارقة"]),
    "qa": (r"\bqatar|\bdoha\b|قطر|القطري|الدوحة", ["Doha", "Al Rayyan", "Al Wakrah"], ["الدوحة", "الريان", "الوكرة"]),
    "bh": (r"\bbahre[iï]n|\bmanama\b|البحرين|البحريني|المنامة", ["Manama", "Muharraq", "Riffa"], ["المنامة", "المحرق", "الرفاع"]),
    "fi": (r"\bfinland|\bfinlande\b|\bfinlandais|\bhelsinki\b|فنلندا", ["Helsinki", "Espoo", "Tampere"], ["هلسنكي", "إسبو", "تامبيري"]),
    "be": (r"\bbelgique\b|\bbelge|\bbruxelles\b|بلجيكا", ["Bruxelles", "Anvers", "Liège"], ["بروكسل", "أنتويرب", "لييج"]),
    "ch": (r"\bsuisse\b|\bgen[eè]ve\b|\bzurich\b|سويسرا", ["Genève", "Zurich", "Lausanne"], ["جنيف", "زيورخ", "لوزان"]),
    "qc": (r"\bqu[ée]bec|\bqu[ée]b[ée]cois|\bmontr[ée]al\b|كيبك", ["Montréal", "Québec", "Laval"], ["مونتريال", "كيبك", "لافال"]),
    "us": (r"\b[ée]tats-unis\b|\bam[ée]ricain|\bwashington\b|\btrump\b|أمريكا|الأمريكي|الولايات المتحدة|واشنطن", ["New York", "Washington", "Los Angeles"], ["نيويورك", "واشنطن", "لوس أنجلوس"]),
    "gb": (r"\broyaume-uni\b|\bbritanni|\blondres\b|\banglais(e)?\b|بريطانيا|البريطاني|لندن", ["Londres", "Manchester", "Birmingham"], ["لندن", "مانشستر", "برمنغهام"]),
    "de": (r"\ballemagne\b|\ballemand|\bberlin\b|ألمانيا|الألماني|برلين", ["Berlin", "Munich", "Hambourg"], ["برلين", "ميونخ", "هامبورغ"]),
    "es": (r"\bespagne\b|\bespagnol|\bmadrid\b|\bbarcelone\b|إسبانيا|الإسباني|مدريد|برشلونة", ["Madrid", "Barcelone", "Valence"], ["مدريد", "برشلونة", "فالنسيا"]),
    "it": (r"\bitalie\b|\bitalien|\brome\b|إيطاليا|الإيطالي|روما", ["Rome", "Milan", "Naples"], ["روما", "ميلانو", "نابولي"]),
    "ru": (r"\brussie\b|\brusse(s)?\b|\bpoutine\b|\bmoscou\b|روسيا|الروسي|موسكو|بوتين", ["Moscou", "Saint-Pétersbourg", "Kazan"], ["موسكو", "سانت بطرسبرغ", "قازان"]),
    "ua": (r"\bukrain|\bkiev\b|\bkyiv\b|\bzelensky|أوكرانيا|الأوكراني|كييف", ["Kiev", "Kharkiv", "Odessa"], ["كييف", "خاركيف", "أوديسا"]),
    "il": (r"\bisra[ëe]l|\btel[- ]aviv\b|\bnetanyahou|إسرائيل|الإسرائيلي|تل أبيب|نتنياهو", ["Tel Aviv", "Haïfa", "Jérusalem"], ["تل أبيب", "حيفا", "القدس"]),
    "ps": (r"\bgaza\b|\bpalestin|\bcisjordanie\b|غزة|فلسطين|الفلسطيني|الضفة", ["Gaza", "Ramallah", "Hébron"], ["غزة", "رام الله", "الخليل"]),
    "ir": (r"\biran\b|\biranien|\bt[ée]h[ée]ran\b|إيران|الإيراني|طهران", ["Téhéran", "Mashhad", "Ispahan"], ["طهران", "مشهد", "أصفهان"]),
    "iq": (r"\birak\b|\birakien|\bbagdad\b|العراق|العراقي|بغداد", ["Bagdad", "Bassorah", "Mossoul"], ["بغداد", "البصرة", "الموصل"]),
    "ye": (r"\by[ée]men\b|\byéménite|\bhouthi|اليمن|اليمني|الحوثي|صنعاء", ["Sanaa", "Aden", "Taïz"], ["صنعاء", "عدن", "تعز"]),
    "sy": (r"\bsyrie\b|\bsyrien|\bdamas\b|سوريا|السوري|دمشق", ["Damas", "Alep", "Homs"], ["دمشق", "حلب", "حمص"]),
    "lb": (r"\bliban\b|\blibanais|\bbeyrouth\b|\bhezbollah\b|لبنان|اللبناني|بيروت|حزب الله", ["Beyrouth", "Tripoli", "Saïda"], ["بيروت", "طرابلس", "صيدا"]),
    "jo": (r"\bjordanie\b|\bjordanien|\bamman\b|الأردن|الأردني|عمّان", ["Amman", "Zarqa", "Irbid"], ["عمّان", "الزرقاء", "إربد"]),
    "tr": (r"\bturquie\b|\bturc(s|que)?\b|\berdogan\b|\bistanbul\b|تركيا|التركي|أردوغان|إسطنبول", ["Istanbul", "Ankara", "Izmir"], ["إسطنبول", "أنقرة", "إزمير"]),
    "cn": (r"\bchine\b|\bchinois|\bp[ée]kin\b|الصين|الصيني|بكين", ["Pékin", "Shanghai", "Shenzhen"], ["بكين", "شنغهاي", "شنتشن"]),
    "pk": (r"\bpakistan|باكستان|الباكستاني", ["Karachi", "Lahore", "Islamabad"], ["كراتشي", "لاهور", "إسلام آباد"]),
    "in": (r"\binde\b|\bindien(ne)?s?\b|\bmodi\b|الهند|الهندي", ["New Delhi", "Bombay", "Bangalore"], ["نيودلهي", "مومباي", "بنغالور"]),
    "eg": (r"\b[ée]gypte\b|\b[ée]gyptien|\ble caire\b|مصر|المصري|القاهرة", ["Le Caire", "Alexandrie", "Gizeh"], ["القاهرة", "الإسكندرية", "الجيزة"]),
}
AFRIQUE = {"eg"}                 # chaîne FR : jamais de villes d'Afrique / Maghreb (public européen)
INTERNES = re.compile(r"war\s*-?\s*room|warroom|faceless|explainer|prompt(eu|e)r|teleprompter|osint|overlay|push-overlay|"
                      r"montage[- ]?lv|غرفة الحرب|غرفة العمليات", re.I)
CHAP = re.compile(r"^[\s\u200b\u200e\u200f\ufeff]*((?:\d{1,2}:)?\d{1,2}:\d{2})\s+[-–—:·|]?\s*(.+?)\s*$")
HASHL = re.compile(r"^[\s\u200b\u200e\u200f\ufeff]*(#[^\s#]+\s*)+$")


def _sec(ts: str) -> int:
    p = [int(x) for x in ts.split(":")]
    return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1]


def _ts(s: int, long: bool) -> str:
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if long else f"{s // 60:02d}:{s % 60:02d}"


def _hashtag(t: str) -> str:
    return "#" + re.sub(r"[^\w]", "", t.replace(" ", ""), flags=re.U)


def pays(texte: str, chaine: str) -> list:
    """Codes des pays dont parle le texte, du plus cité au moins cité (2 au plus)."""
    t = unicodedata.normalize("NFC", (texte or "").lower())
    score = {c: len(re.findall(m, t, re.I)) for c, (m, _, _) in PAYS.items()}
    if chaine == "fr":
        for c in AFRIQUE:
            score[c] = 0
    out = [c for c, n in sorted(score.items(), key=lambda x: -x[1]) if n > 0][:2]
    if not out and chaine == "fr":
        out = ["fr"]                     # chaîne FR sans pays cité : le sujet est la France
    return out


def chapitres(desc: str) -> tuple:
    """Répare le bloc de chapitres (format YouTube). Renvoie (description, note)."""
    lignes = desc.split("\n")
    idx = [i for i, l in enumerate(lignes) if CHAP.match(l)]
    if len(idx) < 2:
        return desc, ""
    items = []
    for i in idx:
        m = CHAP.match(lignes[i])
        titre = re.sub(r"^(chapitre|chapter|الفصل)\s*\d+\s*[:.\-–—]\s*", "", m.group(2), flags=re.I).strip()
        items.append([_sec(m.group(1)), titre[:90]])
    items.sort(key=lambda x: x[0])
    if items[0][0] <= 20:
        items[0][0] = 0                  # YouTube exige le premier chapitre à 00:00
    else:
        items.insert(0, [0, "Introduction" if not re.search(r"[\u0600-\u06FF]", items[0][1]) else "المقدمة"])
    propres = [items[0]]
    for s, t in items[1:]:
        if s - propres[-1][0] >= 10 and t:
            propres.append([s, t])
    if len(propres) < 3:
        return desc, "chapitres : moins de 3 chapitres valides → bloc laissé tel quel (YouTube ne les affichera pas)"
    long = propres[-1][0] >= 3600
    bloc = [f"{_ts(s, long)} {t}" for s, t in propres]
    ens, out = set(idx), []
    for i, l in enumerate(lignes):
        if i == idx[0]:
            out += bloc
        elif i not in ens:
            out.append(l)
    return "\n".join(out), f"chapitres : {len(propres)} au format YouTube"


def optimiser(titre: str, description: str, tags: list, chaine: str) -> tuple:
    """(description, tags, notes). Jamais bloquant."""
    notes = []
    try:
        chaine = "ar" if str(chaine).startswith("ar") else "fr"
        tags = [" ".join(str(t).replace("#", " ").split()) for t in (tags or [])]
        avant = len(tags)
        tags = [t for t in dict.fromkeys(tags) if len(t) >= 2 and not INTERNES.search(t)]
        lignes = []
        retires = 0
        for l in (description or "").split("\n"):
            if HASHL.match(l):
                h = [x for x in l.split() if not INTERNES.search(x)]
                retires += len(l.split()) - len(h)
                if h:
                    lignes.append(" ".join(h))
            elif "," in l and not CHAP.match(l) and len(l) < 1500 and INTERNES.search(l) and l.count(",") >= 3:
                parts = [p.strip() for p in l.split(",")]
                k = [p for p in parts if not INTERNES.search(p)]
                retires += len(parts) - len(k)
                lignes.append(", ".join(k))
            else:
                lignes.append(l)
        desc = "\n".join(lignes)
        if retires or avant - len(tags):
            notes.append(f"mots internes retirés : {retires + avant - len(tags)}")
        # villes du ou des pays du sujet
        codes = pays(f"{titre}\n{titre}\n{desc[:6000]}\n{' '.join(tags)}", chaine)
        villes = [v for c in codes for v in PAYS[c][2 if chaine == "ar" else 1]]
        if villes:
            low = {t.lower() for t in tags}
            tags = tags + [v for v in villes if v.lower() not in low]
            # ligne de tags dans la description (règle : tags aussi dans la description, virgule latine)
            ls = desc.split("\n")
            cand = [i for i, l in enumerate(ls) if l.count(",") >= 3 and not HASHL.match(l) and not CHAP.match(l)]
            if cand:
                i = max(cand, key=lambda j: ls[j].count(","))
                deja = {p.strip().lower() for p in ls[i].replace("،", ",").split(",")}
                ls[i] = ls[i].replace("،", ",").rstrip(" ,") + "".join(f", {v}" for v in villes if v.lower() not in deja)
            desc = "\n".join(ls)
            # hashtags : la ligne de hashtags existante (sinon une nouvelle), 15 au plus
            ls = desc.split("\n")
            hi = [i for i, l in enumerate(ls) if HASHL.match(l)]
            nouveaux = [_hashtag(v) for v in villes]
            if hi:
                i = hi[-1]
                exist = ls[i].split()
                tous = [h for h in exist] + [h for h in nouveaux if h.lower() not in {x.lower() for x in exist}]
            else:
                i, tous = None, nouveaux
            # total des hashtags de la description ≤ 15 (au-delà YouTube les ignore tous) : on retire d'abord les derniers
            autres = sum(len(ls[j].split()) for j in hi if j != i)
            while autres + len(tous) > 15 and len(tous) > len(nouveaux):
                k = next((j for j in range(len(tous) - 1, -1, -1) if tous[j] not in nouveaux), None)
                if k is None:
                    break
                tous.pop(k)
            if i is None:
                ls.append(" ".join(tous))
            else:
                ls[i] = " ".join(tous)
            desc = "\n".join(ls)
            notes.append(f"villes ({'+'.join(codes)}) : {', '.join(villes)}")
        # tags ≤ 500 caractères : les villes sont gardées, on retire les tags les plus en fin de liste
        while sum(len(t) + (2 if " " in t else 0) + 1 for t in tags) > 490 and len(tags) > len(villes):
            j = next((k for k in range(len(tags) - 1, -1, -1) if tags[k] not in villes), None)
            if j is None:
                break
            tags.pop(j)
        desc, n = chapitres(desc)
        if n:
            notes.append(n)
        return desc, tags, notes
    except Exception as e:  # noqa: BLE001 - jamais bloquant
        return description, tags, [f"référencement ignoré ({str(e)[:60]})"]


def fiche(chemin: str, chaine: str) -> None:
    """Réécrit une fiche « Titre: / Description : / Tags: » sur place."""
    raw = open(chemin, encoding="utf-8").read()
    titre = (re.search(r"^Titre[ \t]*:[ \t]*(.*)$", raw, re.M | re.I) or [None, ""])[1]
    mt = re.search(r"^(Tags|Mots-clés(?: YouTube)?)[ \t]*:[ \t]*(.*)$", raw, re.M | re.I)
    tags = [t.strip() for t in re.split(r"[,،]", mt.group(2))] if mt else []
    i = re.search(r"^Description\s*:\s*\n?", raw, re.M | re.I)
    if not i:
        return
    corps = raw[i.end():]
    corps_sans = "\n".join(l for l in corps.split("\n") if not re.match(r"^(Tags|Mots-clés(?: YouTube)?|Langue)\s*:", l, re.I))
    desc, tags2, notes = optimiser(titre, corps_sans, tags, chaine)
    autres = [l for l in corps.split("\n") if re.match(r"^(Langue)\s*:", l, re.I)]
    out = raw[:i.start()].rstrip("\n").split("\n")
    out = [l for l in out if not re.match(r"^(Tags|Mots-clés(?: YouTube)?)\s*:", l, re.I)]
    # pas de ligne Tags dans la fiche d'origine → on n'en crée pas (le direct garde alors les tags réglés dans Studio)
    texte = "\n".join(out) + "\nDescription :\n" + desc.strip() + "\n" + "\n".join(autres + ([f"Tags: {', '.join(tags2)}"] if mt else [])) + "\n"
    open(chemin, "w", encoding="utf-8").write(texte)
    print("Référencement : " + (" · ".join(notes) or "rien à changer"))


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "json":   # pour les workflows Node : {"titre","description","tags","chaine"} sur stdin
        import json
        try:
            j = json.load(sys.stdin)
            d, t, n = optimiser(j.get("titre", ""), j.get("description", ""), j.get("tags", []), j.get("chaine", "fr"))
            print(json.dumps({"description": d, "tags": t, "notes": n}, ensure_ascii=False))
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"erreur": str(e)}))
    elif len(sys.argv) >= 4 and sys.argv[1] == "fiche":
        try:
            fiche(sys.argv[2], sys.argv[3])
        except Exception as e:  # noqa: BLE001
            print(f"Référencement ignoré ({e})")


# ---------------------------------------------------------------- règles par PAYS (chaîne arabe), 25/12/2026
# Titre : sultanat d'Oman → commence TOUJOURS par « سلطنة عمان: » (un « عمان… » déjà en tête est remplacé, jamais doublé).
# Playlist : la vidéo va dans la playlist du pays traité (retrouvée par son NOM sur la chaîne, aucun identifiant à retenir).
PREFIXE_TITRE_AR = {"om": "سلطنة عمان: "}
PLAYLISTS_AR = {
    "om": "سلطنة عمان: نبض الشارع العماني",
    "sa": "السعودية صوت المواطن السعودي",
    "eg": "مصر اليوم: سياسة وتحليلات",
    "ae": "دول مجلس التعاون الخليجي", "kw": "دول مجلس التعاون الخليجي", "qa": "دول مجلس التعاون الخليجي", "bh": "دول مجلس التعاون الخليجي",
}
PLAYLIST_AR_DEFAUT = "جيوسياسية الخليج : تحولات وملفات شائكة"


def pays_principal(titre: str, description: str, chaine: str) -> str:
    """Pays du sujet : d'abord celui du TITRE, sinon le plus cité dans la description ; « » si aucun."""
    try:
        c = pays(titre, chaine) or pays(f"{titre}\n{description}", chaine)
        return c[0] if c else ""
    except Exception:  # noqa: BLE001
        return ""


def titre_pays(titre: str, description: str, chaine: str) -> str:
    if chaine != "ar":
        return titre
    pre = PREFIXE_TITRE_AR.get(pays_principal(titre, description, chaine))
    t = (titre or "").strip()
    if not pre or t.startswith(pre.strip()):
        return t
    base = pre.split(":")[0].strip()                       # « سلطنة عمان »
    t = re.sub(r"^(سلطنة\s+)?عُ?مان\s*[:：-]?\s*", "", t)   # « عمان والغلاء: … » → « والغلاء: … »
    t = re.sub(r"^و(?=\S)", "", t)                        # → « الغلاء: … »
    if ":" in t[:30]:                                      # jamais deux « : » dans le titre : le 2e devient un tiret
        t = t.replace(":", " —", 1)
    return (f"{base}: {t}" if t else base)[:100]


def playlist_pays(titre: str, description: str, chaine: str) -> str:
    if chaine != "ar":
        return ""
    return PLAYLISTS_AR.get(pays_principal(titre, description, chaine), PLAYLIST_AR_DEFAUT)
