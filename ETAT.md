# État — OSINT-teleprompter-

Ce qui bloque, pourquoi, quand ça se débloque et quoi faire.

<!-- workflows:start -->
## Workflows

_Vérifié le 26/12/2026 à 13:37 (heure italienne), automatiquement à la fin de chacun de tes lancements (aucune exécution planifiée)._

- ✅ **diagnostic Drive (temporaire)** : dernier lancement réussi (27/11 à 14:27) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/46007247379)
- ❌ **diag GDELT (temporaire)** : dernier lancement en échec (24/12 à 11:35, failure) — dernier succès le 24/12 à 11:32 · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/51566850236)
  - **Cause** : un fichier, une Release ou une ressource attendue est introuvable (étape « d → Run K=/usr/share/keyrings/cloudflare-warp-archive-keyring.gpg »)
  - **Quoi faire** : vérifie le nom / le lien du fichier fourni au workflow
  - Message : `Included Software: https://github.com/actions/runner-images/blob/ubuntu24/20261129.29/images/ubuntu/Ubuntu2404-Readme.md`
- ✅ **diag-ia (essai, jamais sur main)** : dernier lancement réussi (02/12 à 12:55) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/46875867758)
- ✅ **diag origine (TEMPORAIRE, branche)** : dernier lancement réussi (04/12 à 11:28) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/47316235481)
- ✅ **diag-recherche (essai, jamais sur main)** : dernier lancement réussi (03/12 à 07:07) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/47047584264)
- ✅ **diag-tiktok (essai, jamais sur main)** : dernier lancement réussi (02/12 à 22:01) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/46969675361)
- ✅ **essai flux monde (temporaire)** : dernier lancement réussi (25/11 à 12:38) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/45606283267)
- ❌ **Générer le script du live** : dernier lancement en échec (26/12 à 13:37, failure), 2 échecs d'affilée — dernier succès le 25/12 à 23:23 · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/51948497775)
  - **Cause** : clé ou jeton refusé par Gemini (Google IA) (invalide, expiré ou supprimé) (étape « generate → Générer »)
  - **Quoi faire** : vérifie / renouvelle le secret de Gemini (Google IA) dans Settings → Secrets
  - Message : `File "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/concurrent/futures/_base.py", line 401, in __get_result`
- ℹ️ **NotebookLM** : jamais lancé (ou en cours)
- ✅ **Test IA locale (banc d'essai)** : dernier lancement réussi (17/12 à 21:21) · [voir](https://github.com/MaxMcNeil/OSINT-teleprompter-/actions/runs/50146888593)

<!-- workflows:end -->
