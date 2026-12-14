# CHDK sur l'IXUS 750 — installation et test (phase 3)

CHDK se charge en mémoire depuis la carte SD. **Il ne modifie rien dans l'appareil** :
après extinction, l'appareil redevient normal. Pour le relancer, on refait l'étape 3.

Les paquets ont été compilés ici à partir de CHDK 1.7.0 (version de développement) :

| Firmware de l'appareil | Paquet à utiliser |
|---|---|
| 1.00f | `ixus750_sd550-100f-1.7.0-film-full.zip` |
| 1.00g | `ixus750_sd550-100g-1.7.0-film-full.zip` |
| 1.00h | `ixus750_sd550-100h-1.7.0-film-full.zip` |

Les paquets ne sont pas dans le dépôt git (binaires) : les recompiler avec `build.sh`, ou les
prendre dans les « Releases » du dépôt s'ils y sont publiés. Après décompression à la racine de la
carte, copier aussi le dossier `films/` du dépôt dans `CHDK/FILMS/` sur la carte.

---

## 1. Connaître la version du firmware

1. Carte dans l'ordinateur : créer à la racine un fichier vide nommé exactement `ver.req`
   (je peux le faire si la carte est branchée).
2. Carte dans l'appareil, l'allumer en **mode lecture** (bouton lecture ▶).
3. Maintenir **FUNC/SET** enfoncé et appuyer sur **DISP**. Plusieurs lignes s'affichent :
   la version ressemble à `Firmware Ver GM1.00F` → ici **1.00f**.
4. Me donner la version.

## 2. Préparer la carte

- Utiliser une carte SD de **2 Go maximum** (l'IXUS 750 ne lit pas les cartes SDHC), formatée dans l'appareil.
- Décompresser **le paquet correspondant à la version** à la racine de la carte :
  on doit y trouver `PS.FIR`, `DISKBOOT.BIN` et le dossier `CHDK`.

## 3. Lancer CHDK (méthode « mise à jour du firmware »)

1. Allumer l'appareil en **mode lecture**.
2. Appuyer sur **MENU**, aller dans l'onglet de réglages : tout en bas apparaît **« Mise à jour firmware »**
   (Firm Update). La sélectionner et confirmer **OK**.
   → L'appareil ne met **rien à jour** : il charge CHDK en mémoire. Le logo CHDK apparaît.
3. Le bouton **Impression/Partage** (↔ imprimante) ouvre/ferme le mode CHDK (« ALT » en bas de l'écran) ;
   en mode ALT, **MENU** ouvre le menu CHDK.

## 4. Tests à faire (le vrai test de faisabilité)

| # | Test | Comment | Ce qu'il faut me rapporter |
|---|---|---|---|
| A | CHDK démarre | Étape 3 | Le logo CHDK s'affiche ? Le menu CHDK s'ouvre ? |
| B | Version | Menu CHDK → *Miscellaneous* → *Show build info* | Photo de l'écran ou texte affiché |
| C | Image brute | Menu CHDK → *RAW* → *Save RAW* = activé, *DNG format* = activé. Prendre 2 photos d'une scène quelconque | Un fichier `.DNG` apparaît sur la carte (dossier DCIM) ? |
| D | **Point clé : modifier l'image avant le JPEG** | Désactiver *Save RAW*. Menu CHDK → *Curves* (courbes) → *Enable curve* = **+1EV**. Prendre une photo, puis la même scène avec *Enable curve* = **None** | La photo avec +1EV est-elle nettement plus claire ? |
| E | Charte (pour la phase 2) | *Save RAW* + *DNG* activés, photographier la charte de couleurs en plein jour, 3 photos : normale, -1 IL, +1 IL | Les fichiers sur la carte |

Le test **D** est décisif : s'il fonctionne, le module « Film » pourra s'insérer au même endroit
que ces courbes et son rendu se retrouvera directement dans les JPEG.

Ensuite : rebrancher la carte sur l'ordinateur, je récupère et j'analyse les fichiers.

## En cas de problème

- « Mise à jour firmware » n'apparaît pas : vérifier que `PS.FIR` est bien à la racine, et que la carte n'est pas verrouillée.
- L'appareil se bloque : retirer la batterie quelques secondes. Rien n'est modifié de façon permanente.
- Rien ne se passe après OK : vérifier que le paquet correspond bien à la version du firmware.

---

## Pellicules, version 0 (courbes CHDK, sans module)

Fichiers dans `CHDK/CURVES/` sur la carte :

| Fichier | Pellicule |
|---|---|
| `KGOLD200.CV` | Kodak Gold 200 |
| `KULTR400.CV` | Kodak UltraMax 400 |
| `KPORT160.CV` | Kodak Portra 160 |
| `KPORT400.CV` | Kodak Portra 400 |
| `KEKTR100.CV` | Kodak Ektar 100 |
| `FSUPR400.CV` | Fujifilm Superia X-TRA 400 |
| `FC200.CV` | Fujifilm C200 |
| `FPRO400H.CV` | Fujifilm Pro 400H |

Choisir une pellicule : Print/Share (ALT) → MENU → Enhanced Photo Operations → Custom curves →
**Load curve profile...** → choisir le fichier, puis **Enable curve = Custom**.
Revenir à la normale : **Enable curve = None**.

Limites de cette version : une courbe par canal (tonalité, noirs, teinte des ombres et des
hautes lumières). Pas de grain, pas de halo, pas de mélange entre les couleurs : ce sera le
module « Film » (phase 4). Les gains de balance des blancs sont estimés, à mesurer en phase 2.
Courbes générées par `filmlab/tools/make_chdk_curves.py` (profils spektrafilm, CC BY-SA 4.0).

---

## Module « Film » (phase 4)

Le module ajoute un vrai menu avec le nom des pellicules. Fichiers sur la carte :
`CHDK/MODULES/film.flt` (le module) et `CHDK/FILMS/*.FLM` (un fichier par pellicule, 32 Ko).

**Utilisation :** Print/Share (ALT) → MENU → Enhanced Photo Operations → **Simulation pellicule** :

| Réglage | Rôle |
|---|---|
| Activer | Oui / Non |
| Pellicule | Kodak Gold 200, Kodak UltraMax 400, Kodak Portra 160 / 400, Kodak Ektar 100, Fuji Superia 400, Fuji C200, Fuji Pro 400H (flèches gauche/droite) |
| Grain | Off / Leger / Normal / Fort |
| Vignettage | Off / Leger / Moyen / Fort |
| Dernier calcul | durée du traitement de la dernière photo (ms), « erreur » si le profil n'a pas pu être lu |

Le réglage reste mémorisé. Pour photographier normalement : **Activer = Non**.
Ne pas activer en même temps « Custom curves » (les deux s'additionneraient).

**Premier test à faire :**
1. Activer, choisir Kodak Gold 200, Grain Normal, Vignettage Off.
2. Prendre une photo, attendre la fin de l'enregistrement.
3. Revenir dans le menu et noter « Dernier calcul » (temps ajouté par photo).
4. Refaire la même photo avec Activer = Non, pour comparer.
5. Rebrancher la carte pour analyse.

Si l'appareil se fige : retirer la batterie quelques secondes, puis au redémarrage de CHDK
mettre Activer = Non et signaler le problème.

Limites connues : la balance des blancs et la courbe de contraste Canon sont modélisées
(matrice couleur DNG de l'appareil, gains lumière du jour 1,80 / 1 / 1,51), pas encore mesurées :
le rendu sera affiné en phase 2 avec la charte de couleurs. Pas encore de halo ni de date.

---

## Démarrage automatique (carte amorçable)

Avec « Mise à jour firmware », CHDK disparaît à l'extinction. Pour qu'il démarre seul :
1. Lancer CHDK une fois, puis ALT → MENU → Miscellaneous Stuff → SD Card → **Make Card Bootable**.
2. Éteindre, retirer la carte, mettre son verrou en position **LOCK**, la remettre.
3. À l'allumage, CHDK démarre seul. Photos et effacement fonctionnent quand même.

Carte déverrouillée = appareil normal. Sur l'ordinateur, déverrouiller la carte pour pouvoir y écrire.
