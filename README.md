# osint_live_script

Tu tapes un sujet et une durée. Le dépôt cherche, vérifie, écrit le script du live et sort un document de sources séparé.

## Utilisation (GitHub Actions)

1. **Settings → Secrets and variables → Actions** : ajoute `GEMINI_API_KEY` et `YT_API_KEY`. Clés Gemini supplémentaires (comptes/projets distincts) : `GEMINI_API_KEY_2` … `GEMINI_API_KEY_5`. Le script utilise le meilleur modèle sur toutes les clés, puis descend au suivant quand le quota du jour est épuisé. Optionnel : `X_BEARER_TOKEN` (API X payante, 7 derniers jours).
2. **Actions → Générer le script du live → Run workflow** : sujet, durée en minutes, thèse (optionnelle).
   - **style** : `expert` (par défaut) ou `satirique` (l'ancien style).
   - **titres** (revue de presse) : plusieurs titres séparés par `|`. Un acte par titre, puis « je relie les points ».
   - **capture** : mets ta ou tes captures d'écran (FT, etc.) dans une Release, puis tape son tag (ou `derniere` pour la Release la plus récente) : Gemini lit les titres lui-même. Titres tapés et capture se cumulent. Avec titres ou capture, le sujet devient facultatif ; la langue (auto) est le français, sauf si tu la choisis.

### IA 100 % gratuites

L'écriture (analyse, faits, plan, script, description) passe par des relais gratuits : **Groq**, puis **Cerebras**, puis **OpenRouter** (modèles gratuits), chacun facultatif (secrets `GROQ_API_KEYS`, `CEREBRAS_API_KEYS`, `OPENROUTER_API_KEYS`, plusieurs clés séparées par des virgules). Les modèles sont choisis en direct chez chaque fournisseur (un modèle retiré ne casse rien).
La clé Gemini est gardée pour ce qu'elle seule fait bien : recherche Google intégrée, vérification de la citation, lecture des captures, document miniature. Si les relais tombent, Gemini reprend ; si Gemini est épuisé, les relais prennent le reste (captures lues par Llama 4 Scout chez Groq).
Le résumé de chaque run indique quelles IA ont écrit. Pour repasser Gemini en premier (clé en facturation) : `LLM_PRIORITE: gemini` dans `.github/workflows/generate.yml`.

### Style expert (par défaut)

Squelette imposé : **hook ultra-choc** → **citation** d'un auteur réel (vérifiée par recherche web ; sinon citation d'une liste sûre) → « Bienvenue dans le Journal du NON, et la réponse est Non. » + programme (le meilleur gardé pour la fin) → **actes** (fait dur → analyse d'expert → punchline noire) → **je relie les points** → conclusion qui reprend la citation + signature de la chaîne.
Ton : expert géopolitique, humour noir et alarmiste. Une même vanne ou formule n'est jamais répétée (contrôle automatique). L'accueil et la signature suivent la langue du live : Journal du NON en français, Gulf think-tank en arabe, sans nom de chaîne dans les autres langues (à compléter dans `src/structure.py`, `CHAINES`).
3. Les fichiers sont enregistrés automatiquement dans le dossier `prompter/` de la branche `main` (un sous-dossier par run : `date_heure_sujet`). Plus d'artefact à télécharger. Le nom du dossier se change en un seul endroit : `OUT_DIR` dans `.github/workflows/generate.yml` (deux occurrences).

En local : `pip install -r requirements.txt`, puis
`python -m src.main --sujet "..." --duree 20 --these "..."`

Options : `--wpm 145` (mots par minute), `--langue fr|en|…`, `--no-defense`, `--no-interactions`.

## 🎙 Mode « commentaire d'une vidéo »

Pour une vidéo où tu **commentes la vidéo de quelqu'un d'autre** (guide complet : README du dépôt *Montage-LV-final*).

> ⚠ **La vidéo à commenter va dans GOOGLE DRIVE → dossier `montage-joints`, PAS dans Releases.** Le prompteur ET le
> Montage la cherchent là (dans Releases, elle ne serait jamais trouvée).

1. Dépose la vidéo à commenter dans ton Google Drive, dossier **`montage-joints`** (avec un lien direct dans
   `video_commentee`, dépose-la quand même aussi dans `montage-joints` : le Montage la lit là).
2. **Actions → Générer le script du live → Run workflow** → `mode` = **commentaire d'une vidéo** (durée = durée de
   ton commentaire).
3. Le prompteur transcrit la vidéo, choisit l'**ouverture choc** et les **passages** (8 à 25 s, phrases entières, jamais
   un début en « Et / Mais… »), puis écrit, dans le style de la chaîne (du feu : indignation, alerte, humour noir,
   contre-lectures) : **citation célèbre** réelle et vérifiée → **hook de feu** → accueil de la chaîne → **décor** (qui
   parle, contexte, histoire) → pour chaque passage une annonce naturelle, **🎬 ÉCOUTEZ ÇA !**, ta réaction (fait →
   analyse → punchline) → verdict, question ouverte, signature. Jamais « likez / partagez / abonnez-vous ». Contrôle : exactement un « écoutez ça » par passage, sinon le script est refusé.
   **Vidéo en anglais, arabe… :** ta langue est gardée (`langue` auto = français ; `ar` pour Gulf think-tank) ; les
   passages restent en VO et le script te donne leur traduction (« en clair : … ») ; le Montage les sous-titre dans ta
   langue.
   **La vidéo est une reprise (TikTok…) d'un reportage d'un média ?** Colle **deux liens** dans `video_commentee`,
   séparés par un espace : d'abord la vidéo à commenter, puis la **vidéo d'origine** (YouTube) :
   `https://vm.tiktok.com/… https://youtu.be/…` → le script cite **ce média** (« selon la chaîne *Sur le front avec Hugo
   Clément* »). Sans 2e lien : « selon l'auteur de cette vidéo » — jamais un média deviné par l'IA (une origine inventée,
   ex. « un reportage de Radio-Canada », est retirée automatiquement).
4. Il dépose **`commentaire-passages.json`** dans `montage-joints` pour le Montage. La vidéo commentée **n'est jamais
   déplacée ni supprimée** (le fond vert et le Montage s'en servent ensuite).

Fichiers : `script_teleprompter.txt` (à lire), `script_annote.md` (avec les citations et les minutages),
`passages.json`. Une seule fois avant (Termux) :
`gh secret set RCLONE_CONF --repo MaxMcNeil/OSINT-teleprompter- < "$(rclone config file | tail -1)"`

## Fichiers produits

| Fichier | Contenu |
|---|---|
| `script_teleprompter.txt` | Texte propre à lire, prêt à coller dans le prompteur (sans marqueurs, sans titres, sans timestamps) |
| `script_annote.md` | Même texte avec chapitres et marqueurs `[F12]` |
| `commentaire_epingle.txt` | Liste des sources citées, avec vraies adresses, prête à coller en commentaire épinglé |
| `sources.md` | Chaque affirmation → fait → source, date, lien, fiabilité, + points à vérifier |
| `description.txt` | 4 titres provocateurs + description YouTube prête à coller (accroche, « dans ce live », sources, mention juridique, **tags et hashtags inclus**) |
| `miniature.md` | Tout pour la miniature en un seul document : titre + variantes, texte sur l'image, prompt, prompt négatif, à ne pas faire, top 3 concurrents |
| `miniature.jpg` | Miniature 1280×720 prête à l'emploi (vraie photo libre Wikimedia en priorité, sinon image générée gratuitement), texte incrusté |
| `couverture.md` | Ta requête décomposée en points : faits trouvés et cités par point (rien n'est oublié en silence) |
| `STATUT.txt` | Présent seulement s'il y a un souci : point non traité, script trop court/long, miniature manquante |
| `donnees.json` | Toutes les sources et tous les faits collectés |

## 🔗 Vid-o-presse-finder lancé automatiquement

À la fin de chaque run (champ **video_finder** = `oui` par défaut), le workflow prépare 2 à 5 recherches ciblées
(qui a parlé dans les faits cités au script, cibles, points) et lance **Vid-o-presse-finder** sur ce sujet.
Dans le dossier du run : `FINDER.md` (recherches envoyées + ✅ lancé / ❌ raison) et `finder.json`.
Le lot du Finder garde `ORIGINE.json` → Montage LV final se synchronise dessus.

Jeton requis (une fois) : secret **`CHAINE_TOKEN`** dans ce dépôt (même jeton que la chaîne, avec
« Contents : read and write » sur Vid-o-presse-finder) — ou la GitHub App de la chaîne (`CHAINE_APP_ID` / `CHAINE_APP_KEY`).
Sans jeton : le script est livré normalement et `FINDER.md` contient les recherches à coller à la main.

## Comment ça marche

1. **Collecte** : Google News (5 éditions), balayage de 24 médias/agences (Reuters, AP, AFP, BBC, Guardian, NYT, Le Monde…), GDELT, vraies recherches Google via Gemini, YouTube (recherche, stats, transcriptions), Reddit, Hacker News, X (si clé).
2. **Texte intégral** des meilleurs articles (trafilatura).
3. **Extraction de faits** : seulement ce qui est écrit dans la source. Un chiffre absent de la source est corrigé d'après le texte de la source, ou le fait est écarté si la source ne l'établit pas.
4. **Durée** : `durée × 145 mots/min` = budget de mots.
   - Court : les faits sont classés par importance × choc, ceux d'importance 5 ne sont jamais coupés.
   - Long : un chapitre toutes les ~5 min, chacun avec son angle et son procédé de rythme ; si la matière manque, une recherche plus profonde se relance au lieu de remplir.
   - Calage final à ±4 % : coupe de l'accessoire d'abord, ajout de fond (faits en réserve, analyse) jamais de hors-sujet.
5. **Contrôle** : chaque affirmation porte un marqueur de fait ; `sources.md` signale chiffres non retrouvés, chiffres sans source et sources faibles.

- Si un run échoue, la cause est écrite dans `prompter/…/ERREUR.txt` (ou `prompter/ERREUR_date.txt`) et ce qui a été collecté est quand même enregistré.
- Délai global : au bout de 45 min le script s'arrête proprement et garde ce qui est déjà écrit (`DEADLINE_MIN`).

## Vérification croisée automatique

Pour chaque fait fragile (source faible, allégation, signal), le workflow cherche tout seul une source indépendante plus solide (Google News, Bing) et la fait juger : une source n'est acceptée que si une citation exacte se retrouve dans sa page et si les chiffres concordent. Fait confirmé : la citation pointe vers la source la plus solide. Non confirmé : il reste dans le live (rien n'est supprimé), mais attribué à chaque mention et signalé dans `sources.md`. Contredit : le live présente le fait et sa contradiction. Désactivable : `--no-verify`.

## Limites à connaître

- X n'a pas de recherche gratuite : sans `X_BEARER_TOKEN`, les posts X ne sont vus que via la recherche Google.
- Reddit et les transcriptions YouTube bloquent souvent les IP GitHub Actions ; ils sont tentés, ignorés en cas d'échec.
- Les articles payants sont lus en titre seulement.
- Lis `sources.md` avant de diffuser : c'est lui qui te protège (diffamation, strike YouTube).

## Confidentialité

Les fichiers sont commités sur `main` : si le dépôt est public, scripts, sources et prompts le sont aussi. Passe le dépôt en privé (Settings → General → Danger zone → Change visibility). Settings → Actions → General → Workflow permissions : « Read and write ».

## Sécurité des clés

Ne mets jamais de clé dans le code. Les clés présentes dans l'ancien notebook sont publiques : révoque-les (Google AI Studio et Google Cloud Console) et recrée-les en secrets.
