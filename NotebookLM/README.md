# 📓 NotebookLM — dépose ici ta matière

- **Audios** : m4a, mp3, wav, ogg, opus, aac, flac, webm, mp4 (dialogues NotebookLM, notes vocales…) — jusqu'à 100 Mo ici ; **plus lourd : dans la release « NotebookLM »** (jusqu'à 2 Go, créée toute seule au 1er lancement).
- **Textes** : txt, md.
- 0, 1 ou plusieurs de chaque (au moins un fichier). **Aucun nom à respecter.**

Puis : onglet **Actions → NotebookLM → Run workflow**.

Le workflow transcrit les audios, fait du dialogue **ton** monologue, fusionne tout par corrélation, dans le style de la chaîne
(citation choc, feu, langue parlée de tous les jours, sans censure), et sort le paquet habituel : prompteur avec repères ▶,
écrans OBS synchronisés (release « ecrans-… »), découpe Shorts / vidéos, titres, description, miniature. L'après-live se lance
tout seul à la clôture. Les fichiers traités sont rangés dans `NotebookLM/traites/` ; ceux de la release sont renommés `traite_…` (jamais repris deux fois, jamais supprimés).
Le nombre de Shorts et de vidéos dépend du contenu (seulement les passages vraiment forts).

**Depuis Termux** (une ligne, depuis le dossier du dépôt) :
`cp ~/storage/downloads/MON_AUDIO.m4a NotebookLM/ && git add NotebookLM && git commit -m "NotebookLM" && git push && gh workflow run notebooklm.yml`

**Fichier lourd depuis Termux** (une ligne) :
`gh release upload NotebookLM ~/storage/downloads/MON_AUDIO.m4a -R MaxMcNeil/OSINT-teleprompter- && gh workflow run notebooklm.yml -R MaxMcNeil/OSINT-teleprompter-`
