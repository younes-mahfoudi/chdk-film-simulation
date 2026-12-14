# Simulation de pellicule dans un Canon IXUS 750

Un Canon Digital IXUS 750 (PowerShot SD550, 2005) qui photographie « en Kodak Gold » directement
dans l'appareil, sans retouche sur ordinateur.

Le projet ajoute à [CHDK](https://chdk.fandom.com/wiki/CHDK) (le logiciel libre qui se charge depuis
la carte SD des compacts Canon) un module **« Film »** : un menu où l'on choisit une pellicule, et un
calcul appliqué à l'image brute du capteur juste avant que l'appareil fabrique le JPEG.

Pellicules disponibles : Kodak Gold 200, Kodak UltraMax 400, Kodak Portra 160 et 400, Kodak Ektar 100,
Fuji Superia 400, Fuji C200, Fuji Pro 400H. Réglages : grain (Off / Léger / Normal / Fort) et
vignettage.

> État : le module compile et son calcul est vérifié sur PC, bit pour bit. Les premiers essais sur
> l'appareil sont en cours ; le rendu sera calé sur l'appareil avec une charte de couleurs (phase 2).

## Autres compacts Canon

Le module n'est pas limité à l'IXUS 750 : il gère les RAW 10, 12 et 14 bits et les quatre ordres de
couleurs de capteur (RGGB, GRBG, GBRG, BGGR), soit les **164 modèles** du portage CHDK 1.7.0
(liste : [`chdk_ixus750/MODELES-CHDK.txt`](chdk_ixus750/MODELES-CHDK.txt)). Seul l'IXUS 750 a
été essayé sur un vrai appareil ; pour les autres, c'est à tester.

Pour un autre modèle (son nom CHDK, par ex. `g12`, et ses versions de firmware) :

1. Profils : `cd filmlab && uv run python tools/make_film_profiles.py --chdk-src CHDK --platform g12 --check`
   (fichiers dans `filmlab/out/film_profiles/g12/`, à copier dans `CHDK/FILMS/` sur la carte).
   Chaque profil contient le nom du modèle : le module n'affiche que ceux faits pour l'appareil.
2. CHDK + module : `PLATFORM=g12 VERSIONS=100g chdk_ixus750/build.sh`.

Les profils sont calculés avec la matrice couleur que CHDK fournit pour chaque modèle et une
approximation du traitement Canon ; un calibrage avec une charte de couleurs les rendra plus justes.

## Comment ça marche

1. **Modèle de pellicule (sur PC, `filmlab/`)** : à partir des données publiées des pellicules
   (sensibilités spectrales, courbes de densité, coupleurs entre couches) et du papier de tirage,
   on simule toute la chaîne : exposition du négatif, développement, grain, tirage sur papier.
2. **Profil pour l'appareil** : le modèle est réduit à une table 3D (17³) qui transforme directement
   le RAW du capteur, en tenant compte de la chaîne de traitement Canon (balance des blancs, matrice
   couleur, contraste). Un profil = un fichier `.FLM` de 32 Ko.
3. **Module CHDK (`chdk_ixus750/film_module/`)** : calcul entier (le processeur ARM946 n'a pas de
   calcul flottant) par carré de 2×2 pixels : table 3D, grain, vignettage. Le même code C est
   compilé sur PC et comparé à la référence Python.

## Structure

| Dossier | Contenu |
|---|---|
| `PLAN-simulation-film-IXUS750.md` | Plan de développement en 8 phases |
| `filmlab/` | Modèle de pellicule en Python, outils de génération et de vérification |
| `chdk_ixus750/film_module/` | Module CHDK (C), intégration dans les sources CHDK, test PC |
| `chdk_ixus750/films/` | Profils `.FLM` de l'IXUS 750, prêts pour la carte (`CHDK/FILMS/`) |
| `chdk_ixus750/MODELES-CHDK.txt` | Modèles CHDK et caractéristiques de leur capteur |
| `chdk_ixus750/courbes/` | Version 0 : courbes CHDK par canal (`CHDK/CURVES/`) |
| `chdk_ixus750/INSTALLATION-ET-TEST.md` | Installation sur l'appareil et protocole de test |

## Compiler

- Profils : `cd filmlab && uv run python tools/make_film_profiles.py --check`
- Test du code C contre Python (10, 12 et 14 bits, 4 ordres de couleurs) : compiler
  `chdk_ixus750/film_module/test/test_film.c` avec gcc, puis
  `uv run python tools/check_c_module.py test_film.exe`
- CHDK + module : `chdk_ixus750/build.sh` (voir les variables en tête du script : sources CHDK 1.7.0
  et compilateur GNU Arm Embedded 10.3 ; `PLATFORM` pour un autre modèle)

## Licences

| Partie | Licence |
|---|---|
| Module CHDK (`chdk_ixus750/film_module/`) | GPL-2.0, comme CHDK (`LICENSE` du dossier) |
| `filmlab/` (code Python) | GPL-3.0-or-later (`filmlab/LICENSE`), le modèle s'inspirant de spektrafilm (GPLv3) |
| Profils de pellicule (`filmlab/data/profiles/`, `chdk_ixus750/films/`, `chdk_ixus750/courbes/`) | CC BY-SA 4.0, données de [spektrafilm](https://github.com/andreavolpato/spektrafilm) (Andrea Volpato) |

Les paquets CHDK compilés (binaires) ne sont pas dans le dépôt. S'ils sont distribués, la GPL de
CHDK s'applique : les sources sont celles de CHDK 1.7.0 plus `chdk_ixus750/film_module/`.

## Crédits

- [CHDK](https://chdk.fandom.com/wiki/CHDK) et le portage IXUS 750 / SD550, par la communauté CHDK
- [spektrafilm](https://github.com/andreavolpato/spektrafilm), d'Andrea Volpato : données et méthode
  de simulation des pellicules et papiers
- [colour-science](https://www.colour-science.org/) pour les calculs colorimétriques
