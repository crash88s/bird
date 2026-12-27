#!/usr/bin/env bash
# Compila y firma la app de Android para estaciones invitadas: app/salida/estacion-aves-<versión>.apk
#   bash app/compilar.sh                         la de verdad
#   SITIO=http://localhost:8799 bash app/compilar.sh   una de prueba contra el Worker local (adb reverse tcp:8799 tcp:8799)
# No usa Gradle ni librerías: solo el SDK de Android (build-tools y platforms/android-36) y Java 17.
# La firma vive en .firma/ (fuera de GitHub). SI SE PIERDE, las apps instaladas no se pueden actualizar: guarda una copia.
set -euo pipefail
cd "$(dirname "$0")"
VERSION="1.0"; CODIGO=1        # al publicar una versión nueva, sube los dos
SITIO="${SITIO:-https://aves.selvinmejia.com}"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
BT="$(ls -d "$SDK"/build-tools/* | sort -V | tail -1)"
JAR="$SDK/platforms/android-36/android.jar"
[[ -f "$JAR" ]] || { echo "Falta platforms;android-36 en $SDK" >&2; exit 1; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T"/{gen,clases,dex} salida

cp AndroidManifest.xml "$T/"; SUFIJO=""
if [[ "$SITIO" == http://* ]]; then
  sed -i '' 's/usesCleartextTraffic="false"/usesCleartextTraffic="true"/' "$T/AndroidManifest.xml"; SUFIJO="-prueba"
fi
"$BT/aapt2" compile --dir res -o "$T/res.zip"
"$BT/aapt2" link -I "$JAR" --manifest "$T/AndroidManifest.xml" --java "$T/gen" --min-sdk-version 26 --target-sdk-version 34 \
  --version-code "$CODIGO" --version-name "$VERSION" -o "$T/base.apk" "$T/res.zip"
printf 'package com.selvinmejia.aves.estacion;\nfinal class Config { static final String SITIO = "%s", VERSION = "%s"; private Config() {} }\n' \
  "$SITIO" "$VERSION" > "$T/gen/Config.java"
find src "$T/gen" -name '*.java' -print0 | xargs -0 javac -encoding UTF-8 -source 11 -target 11 -Xlint:-options -nowarn -cp "$JAR" -d "$T/clases"
find "$T/clases" -name '*.class' -print0 | xargs -0 "$BT/d8" --release --min-api 26 --lib "$JAR" --output "$T/dex"
(cd "$T/dex" && zip -q "$T/base.apk" classes.dex)
"$BT/zipalign" -f 4 "$T/base.apk" "$T/alineada.apk"

FIRMA="../.firma"
if [[ ! -f "$FIRMA/estacion.jks" ]]; then
  (umask 077; mkdir -p "$FIRMA"; openssl rand -hex 24 > "$FIRMA/clave.txt")
  keytool -genkeypair -keystore "$FIRMA/estacion.jks" -storepass:file "$FIRMA/clave.txt" -keypass:file "$FIRMA/clave.txt" \
    -alias estacion -keyalg RSA -keysize 3072 -validity 12000 -dname "CN=Estacion de aves" 2>/dev/null
  chmod 600 "$FIRMA"/*
fi
APK="salida/estacion-aves-$VERSION$SUFIJO.apk"
"$BT/apksigner" sign --ks "$FIRMA/estacion.jks" --ks-pass "file:$FIRMA/clave.txt" --out "$APK" "$T/alineada.apk"
rm -f "$APK.idsig"
"$BT/apksigner" verify --min-sdk-version 26 "$APK"
echo "✓ app/$APK ($(du -h "$APK" | cut -f1 | tr -d ' '))"
