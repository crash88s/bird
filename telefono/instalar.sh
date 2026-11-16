#!/data/data/com.termux/files/usr/bin/bash
# Instalador de la estación de aves para Termux (Android).
#
# En Termux:
#   curl -fsSLo instalar.sh https://aves.selvinmejia.com/telefono/instalar.sh && bash instalar.sh
set -e

URL_BASE="${URL_BASE:-https://aves.selvinmejia.com}"
DIR="$HOME/aves"

echo "== Estación de aves: instalación =="
echo
echo "1/4 Instalando paquetes (ffmpeg, curl, flock)..."
pkg update -y >/dev/null 2>&1 || true
pkg install -y ffmpeg curl util-linux termux-tools >/dev/null

echo "2/4 Descargando la estación..."
mkdir -p "$DIR"
curl -fsSLo "$DIR/estacion.sh" "$URL_BASE/telefono/estacion.sh"
chmod +x "$DIR/estacion.sh"

echo "3/4 Configuración"
if [[ -f "$DIR/config" ]]; then
  echo "   Ya existe $DIR/config; lo conservo."
else
  read -r -p "   Token de subida (SUBIDA_TOKEN): " TOKEN
  read -r -p "   Fuente de audio [http://127.0.0.1:8080/audio.wav]: " FUENTE
  FUENTE="${FUENTE:-http://127.0.0.1:8080/audio.wav}"
  cat > "$DIR/config" <<EOF
# Configuración de la estación. Después de cambiarla: ~/aves/estacion.sh detener && ~/aves/estacion.sh &
AVES_URL="$URL_BASE"
SUBIDA_TOKEN="$TOKEN"
FUENTE="$FUENTE"
INICIO=0400        # hora local HHMM en que empieza a grabar
FIN=2000           # hora local HHMM en que deja de grabar
BITRATE=96k        # calidad del audio (no bajar de 64k)
BLOQUE_S=600       # largo de cada bloque en segundos
MAX_COLA_MB=3000   # si no hay internet, máximo que se acumula en el teléfono
EOF
  chmod 600 "$DIR/config"
fi

echo "4/4 Arranque automático (Termux:Boot)..."
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/estacion-aves" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
sleep 30   # dale tiempo a IP Webcam y al WiFi
nohup "$HOME/aves/estacion.sh" >/dev/null 2>&1 &
EOF
chmod +x "$HOME/.termux/boot/estacion-aves"

echo
echo "Probando micrófono y token..."
"$DIR/estacion.sh" prueba || true
echo
echo "Listo. Para arrancar ahora:   nohup ~/aves/estacion.sh >/dev/null 2>&1 &"
echo "Para ver cómo va:             ~/aves/estacion.sh estado"
echo "Se arrancará sola cada vez que el teléfono se encienda (abre Termux:Boot una vez para activarlo)."
