# filmlab — phase 1 : labo pellicule sur ordinateur

Simulation de Kodak Gold 200 (et d'autres pellicules) à partir des données des fiches techniques,
avec export d'un profil compact destiné au futur module CHDK de l'IXUS 750.

## Chaîne simulée

1. Lumière de la scène (spectre reconstitué sous D55) → exposition des 3 couches du film (sensibilités spectrales publiées)
2. Exposition → densités du négatif (courbes publiées + coupleurs DIR entre couches)
3. Négatif → tirage sur papier Kodak Portra Endura (lumière d'agrandisseur, sensibilités et colorants du papier)
4. Papier sous éclairage D50 → sRGB ; point noir calé comme un scanner de labo
5. Effets : grain (loi de Selwyn, plus fort dans les tons moyens), halo rouge, vignettage

## Utilisation

Avec [uv](https://docs.astral.sh/uv/) (installe Python et les dépendances) :

```powershell
uv run filmlab CHEMIN\VERS\DCIM\104CANON -o sortie --compare --halation 0.6 --vignette 0.2
```

Sous Windows, si le dossier du projet a un chemin très long, numpy peut échouer à l'import
(limite MAX_PATH) : placer l'environnement ailleurs avec
`$env:UV_PROJECT_ENVIRONMENT = "C:\venvs\filmlab"`.

Réglages : `--film` (kodak_gold_200, kodak_portra_400, kodak_ultramax_400, fujifilm_c200),
`--exposure` / `--print-ev` (IL), `--grain`, `--dir` (saturation), `--halation`, `--vignette`,
`--decontrast` (atténue la courbe de contraste déjà présente dans un JPEG ; 1 pour du RAW).

Profil compact + mesure de fidélité :

```powershell
uv run python tools/export_and_validate.py test_images out/compact kodak_gold_200
```

## Profil compact (.flm, ~42 Ko)

Matrice 3x3, table log, courbes de densité, matrice DIR, table de grain et table 3D 17³ du tirage,
tout en entiers (le processeur de l'appareil n'a pas de calcul flottant). `compact.py` contient un
simulateur qui fait exactement les calculs prévus en C.

Fidélité mesurée face au modèle complet (sans grain) : ΔE2000 moyen 0,4 (mire) et 0,6 (portrait),
95e centile ≈ 1,1–1,3 → différence invisible.

## Profils pour l'appareil

- `tools/make_film_profiles.py` : profils FRW2 du module CHDK « Film », pour n'importe quel modèle CHDK (`--chdk-src`, `--platform`, `--list`) (domaine RAW, table 3D 17³),
  avec vérification de fidélité (`--check`). Code : `src/filmlab/rawprofile.py`.
- `tools/check_c_module.py` : compare le code C du module à la référence Python, bit pour bit.
- `tools/make_chdk_curves.py` : courbes CHDK par canal (version 0, sans module).
- `tools/make_test_images.py` : mire de test ; le portrait de test se génère à partir de l'image
  d'exemple de spektrafilm (non incluse ici).

## Crédits et licence

Code : GPL-3.0-or-later (voir `LICENSE`) — le modèle s'inspire des méthodes de spektrafilm, publié sous GPLv3.

Données pellicule/papier : [spektrafilm](https://github.com/andreavolpato/spektrafilm) (Andrea Volpato), CC BY-SA 4.0.
Les profils dérivés (.flm, .FLM, .CV, tables) restent sous CC BY-SA 4.0. Voir `data/profiles/CREDITS.txt`.

## Reste à faire (phases suivantes)

- Phase 2 : calibrer l'appareil (charte de couleurs) pour remplacer la chaîne Canon modélisée
- Caler le grain et le contraste sur une vraie pellicule Gold (phase 6)
