# 📓 NotebookLM — dépose ici ta matière

- **Audios** : m4a, mp3, wav, ogg, opus, aac, flac, webm, mp4 (dialogues NotebookLM, notes vocales…) — 100 Mo max par fichier.
- **Textes** : txt, md.
- 0, 1 ou plusieurs de chaque (au moins un fichier). **Aucun nom à respecter.**

Puis : onglet **Actions → NotebookLM → Run workflow**.

Le workflow transcrit les audios, fait du dialogue **ton** monologue, fusionne tout par corrélation, dans le style de la chaîne
(citation choc, feu, langue parlée de tous les jours, sans censure), et sort le paquet habituel : prompteur avec repères ▶,
écrans OBS synchronisés (release « ecrans-… »), découpe Shorts / vidéos, titres, description, miniature. L'après-live se lance
tout seul à la clôture. Les fichiers traités sont rangés dans `NotebookLM/traites/` (jamais repris deux fois, jamais supprimés).

**Depuis Termux** (une ligne, depuis le dossier du dépôt) :
`cp ~/storage/downloads/MON_AUDIO.m4a NotebookLM/ && git add NotebookLM && git commit -m "NotebookLM" && git push && gh workflow run notebooklm.yml`
