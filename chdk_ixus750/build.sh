#!/bin/bash
# Compile CHDK + module « Film » pour un compact Canon (sous Windows : dans MSYS2, avec make, gcc et zip).
#
# Variables à définir :
#   CHDK_SRC  sources CHDK 1.7.0 (trunk), par ex. un clone de https://github.com/strobecat/chdk
#             (miroir du SVN officiel CHDK)
#   ARM_GCC   dossier bin de GNU Arm Embedded 10.3-2021.10 (CHDK refuse GCC > 11)
#   PLATFORM  optionnel, modèle CHDK (défaut : ixus750_sd550) ; liste : dossier platform/ de CHDK
#   VERSIONS  optionnel, firmwares à compiler (défaut : tous ceux du modèle, dossier platform/<modèle>/sub)
#
# Le module est intégré dans les sources par film_module/integrate.py (idempotent),
# lancé avec l'environnement Python de filmlab (uv).
# Les profils de pellicule du modèle se génèrent à part :
#   cd filmlab && uv run python tools/make_film_profiles.py --chdk-src "$CHDK_SRC" --platform <modèle>
set -e
: "${CHDK_SRC:?définir CHDK_SRC (sources CHDK)}"
: "${ARM_GCC:?définir ARM_GCC (dossier bin de arm-none-eabi-gcc 10.3)}"
PLATFORM=${PLATFORM:-ixus750_sd550}
HERE=$(cd "$(dirname "$0")" && pwd)
export PATH=$ARM_GCC:$PATH
(cd "$HERE/../filmlab" && uv run python "$HERE/film_module/integrate.py" "$CHDK_SRC")
cd "$CHDK_SRC" && mkdir -p bin
if [ ! -d "platform/$PLATFORM/sub" ]; then
  echo "platform/$PLATFORM absent des sources (clone partiel ? git sparse-checkout add /platform/$PLATFORM/ /loader/$PLATFORM/)" >&2
  exit 1
fi
VERSIONS=${VERSIONS:-$(cd "platform/$PLATFORM/sub" && for d in */; do echo "${d%/}"; done)}
for v in $VERSIONS; do
  make PLATFORM="$PLATFORM" PLATFORMSUB="$v" firzipsubcomplete
done
echo "Paquets : $CHDK_SRC/bin/$PLATFORM-*-full.zip"
