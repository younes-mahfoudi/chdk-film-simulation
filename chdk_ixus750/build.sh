#!/bin/bash
# Recompile CHDK + module « Film » pour l'IXUS 750 (sous Windows : dans MSYS2, avec make, gcc et zip).
#
# Variables à définir :
#   CHDK_SRC  sources CHDK 1.7.0 (trunk), par ex. un clone de https://github.com/strobecat/chdk
#             (miroir du SVN officiel CHDK)
#   ARM_GCC   dossier bin de GNU Arm Embedded 10.3-2021.10 (CHDK refuse GCC > 11)
#   VERSIONS  optionnel, firmwares à compiler (défaut : "100f 100g 100h")
#
# Le module est intégré dans les sources par film_module/integrate.py (idempotent),
# lancé avec l'environnement Python de filmlab (uv).
set -e
: "${CHDK_SRC:?définir CHDK_SRC (sources CHDK)}"
: "${ARM_GCC:?définir ARM_GCC (dossier bin de arm-none-eabi-gcc 10.3)}"
HERE=$(cd "$(dirname "$0")" && pwd)
export PATH=$ARM_GCC:$PATH
(cd "$HERE/../filmlab" && uv run python "$HERE/film_module/integrate.py" "$CHDK_SRC")
cd "$CHDK_SRC" && mkdir -p bin
for v in ${VERSIONS:-100f 100g 100h}; do
  make PLATFORM=ixus750_sd550 PLATFORMSUB=$v firzipsubcomplete
done
echo "Paquets : $CHDK_SRC/bin/ixus750_sd550-*-full.zip"
