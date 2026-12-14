# Simulation de pellicule dans le Canon IXUS 750 — plan de développement

Objectif : un module CHDK qui applique, au moment de la prise de vue, un rendu de pellicule
fidèle (Kodak Gold 200 d'abord, puis d'autres), avec grain, vignettage, halo et date en option.

Principe : on construit et règle le modèle sur ordinateur (rapide à tester), on calibre
l'appareil, puis on transpose le modèle dans l'appareil sous une forme légère (calculs en
nombres entiers, tables précalculées).

---

## Phase 0 — Prérequis (vous)

| Quoi | Pourquoi |
|---|---|
| Version du firmware (`ver.req` + FUNC + DISP en lecture) | CHDK est compilé pour une version précise |
| Une carte SD dédiée (petite capacité ; vérifier que l'appareil la lit) | Les appareils de cette époque acceptent mal les cartes récentes de grande capacité |
| Rebrancher le disque F: | Photos existantes pour régler le modèle |
| Une charte de couleurs (ColorChecker ou équivalent) | Calibrage de l'appareil (phase 2) |
| Option : une pellicule Kodak Gold 200 ou un jetable | Comparaison avec le vrai (phase 6) |

---

## Phase 1 — Labo pellicule sur ordinateur

Outil Python qui prend une photo et produit sa version « pellicule ».

1. **Données** : récupérer les fiches techniques publiques (Kodak Gold 200 en premier) :
   courbes de réponse par couche, sensibilité spectrale, granularité.
2. **Modèle**, étape par étape :
   - lumière de la scène → exposition de chaque couche de la pellicule (matrice dérivée des sensibilités spectrales) ;
   - exposition → densité du négatif (courbes de réponse, interactions entre couches) ;
   - négatif → image finale via le scan ou le tirage (variantes « scan Frontier » / « tirage papier ») ;
   - grain calé sur la granularité mesurée, plus fort dans les tons moyens.
3. **Format de profil compact** pensé dès le départ pour l'appareil :
   une matrice 3×3, des tables de correspondance 1D par couche, les paramètres du grain.
   Le modèle complet sur ordinateur sert de référence ; le profil compact doit s'en approcher.
4. **Outil de comparaison** : avant/après côte à côte sur les photos de l'appareil.

Livrable : rendu Gold 200 validé à l'œil sur vos photos, et premier fichier profil.

---

## Phase 2 — Calibrage de l'IXUS 750

Le module agit avant que Canon fabrique le JPEG : il faut connaître ce traitement pour le compenser.

1. Photographier la charte en RAW (DNG via CHDK) et en JPEG, en lumière du jour, plusieurs expositions.
2. En déduire : couleurs brutes du capteur → couleurs réelles, et le traitement Canon (contraste, couleurs) entre le RAW et le JPEG.
3. Choisir les réglages d'appareil de base qui facilitent le travail (par ex. « My Colors » neutre, contraste bas, si disponible).
4. Intégrer la compensation dans le profil : le JPEG final doit correspondre au rendu de la phase 1.

Livrable : profil Gold 200 « prêt pour l'IXUS ».

---

## Phase 3 — Environnement CHDK

1. Récupérer le code source CHDK et les outils de compilation ARM sur l'ordinateur.
2. Vérifier l'état du portage IXUS 750 pour votre version de firmware (il peut se trouver dans une branche ancienne).
3. Compiler CHDK tel quel, le copier sur la carte, vérifier qu'il démarre et qu'il enregistre en RAW.

**Point de décision** : si CHDK ne démarre pas ou si l'accès à l'image brute ne fonctionne pas
sur ce modèle, on s'arrête là ou on rabat le projet sur les réglages « My Colors » + traitement sur ordinateur.

---

## Phase 4 — Module « Film » (cœur du projet)

1. Se brancher au même endroit que la fonction « courbes » de CHDK : après la prise de vue, avant la création du JPEG.
2. Traiter l'image par groupes de 2×2 pixels (rouge, vert, vert, bleu) :
   reconstituer une couleur, appliquer matrice + tables du profil, réécrire les 4 valeurs.
3. Tout en nombres entiers (le processeur n'a pas de calcul à virgule rapide) et tables précalculées.
4. Grain : générateur aléatoire rapide, intensité dépendant de la luminosité.
5. Vignettage : table précalculée selon la distance au centre.
6. Profils lus depuis la carte (`CHDK/FILMS/*.flm`), menu CHDK : pellicule, intensité du grain, vignettage, activé/désactivé.
7. Mesurer le temps ajouté par photo.

**Point de décision** : si le temps dépasse ce qui est supportable (au-delà de ~6 s), simplifier
(grain à plus basse résolution, moins d'étapes) avant d'aller plus loin.

Livrable : l'appareil produit directement des JPEG « Kodak Gold ».

---

## Phase 5 — Effets avancés et autres pellicules

- Halo rouge autour des lumières (calculé sur une image réduite pour rester rapide).
- Date orange incrustée, style appareil jetable.
- Nouveaux profils : Portra 400, Fuji Superia 400, Tri-X 400 (noir et blanc), etc. — chacun passe par les phases 1 et 2.

---

## Phase 6 — Validation avec une vraie pellicule (option)

Photographier les mêmes scènes (dont la charte) avec la pellicule et avec l'IXUS, faire développer
et scanner, puis ajuster les profils pour que les deux concordent.

---

## Phase 7 — Finition

- Mode d'emploi court (installation sur la carte, menu, choix des pellicules).
- Carte SD prête à l'emploi + copie de sauvegarde de tous les fichiers.

---

## Organisation des tests

- Phases 1 et 2 : tout se passe sur l'ordinateur, itérations rapides.
- Phases 3 à 5 : chaque essai = je compile → vous mettez la carte dans l'appareil et prenez quelques
  photos → vous rebranchez la carte → j'analyse. Prévoir plusieurs allers-retours par phase.

## Risques principaux

| Risque | Parade |
|---|---|
| Portage CHDK IXUS 750 ancien ou incomplet | Vérifié dès la phase 3, avant tout gros développement |
| Mémoire disponible limitée dans l'appareil | Tables compactes, traitement par bandes de l'image |
| Temps de traitement trop long | Mesures en phase 4, simplifications prévues |
| Rendu fidèle sur ordinateur mais pas dans l'appareil | Calibrage de la phase 2, comparaison systématique avec la référence |
| Fiches techniques incomplètes pour certaines pellicules | Compléter par la comparaison avec une vraie pellicule (phase 6) |

## Ordre de démarrage proposé

Phase 1 tout de suite (aucun besoin de l'appareil), phase 0 en parallèle de votre côté,
puis phase 3 dès que la version du firmware est connue — c'est le vrai test de faisabilité.
