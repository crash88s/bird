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
echo "1/4 Instalando paquetes (ffmpeg, curl)..."
FALTAN=""
command -v ffmpeg >/dev/null || FALTAN="$FALTAN ffmpeg"
command -v curl >/dev/null || FALTAN="$FALTAN curl"
command -v termux-am >/dev/null || FALTAN="$FALTAN termux-am-socket"  # para volver a abrir IP Webcam si Android la cierra
if [[ -n "$FALTAN" ]]; then
  # shellcheck disable=SC2086
  if ! pkg install -y $FALTAN; then
    # Algunos mirrors de Termux quedan a medio sincronizar (paquetes que no cuadran entre sí):
    # se usa el repositorio principal (packages-cf.termux.dev) y se actualiza todo.
    echo "   Cambio al repositorio principal de Termux y actualizo (puede tardar unos minutos)..."
    echo "deb https://packages-cf.termux.dev/apt/termux-main stable main" > "$PREFIX/etc/apt/sources.list"
    apt update
    yes | apt full-upgrade -y -o Dpkg::Options::=--force-confold
    # shellcheck disable=SC2086
    apt install -y $FALTAN
  fi
fi

echo "2/4 Descargando la estación..."
mkdir -p "$DIR"
curl -fsSLo "$DIR/estacion.sh" "$URL_BASE/telefono/estacion.sh"
chmod +x "$DIR/estacion.sh"

echo "3/4 Configuración"
if [[ -f "$DIR/config" ]]; then
  echo "   Ya existe $DIR/config; lo conservo."
else
  read -r -p "   Token de subida (SUBIDA_TOKEN): " TOKEN
  echo "   Si le pusiste usuario y contraseña a IP Webcam, escríbelos (solo letras, números, . _ -)."
  read -r -p "   Usuario de IP Webcam (Enter si no tiene): " IPW_U
  FUENTE="http://127.0.0.1:8080/audio.wav"
  if [[ -n "$IPW_U" ]]; then
    read -r -s -p "   Contraseña de IP Webcam: " IPW_P; echo
    if [[ "$IPW_U" =~ ^[A-Za-z0-9._-]+$ && "$IPW_P" =~ ^[A-Za-z0-9._-]+$ ]]; then
      FUENTE="http://$IPW_U:$IPW_P@127.0.0.1:8080/audio.wav"
    else
      echo "   Usuario o contraseña con caracteres no permitidos; ponlos después con ~/aves/estacion.sh clave"
    fi
  fi
  cat > "$DIR/config" <<EOF
# Configuración local de la estación. Horario y calidad se manejan desde el sitio
# (config.json del repo → /telefono/estacion.env) y ganan sobre estos valores.
# Después de cambiar algo aquí: ~/aves/estacion.sh reiniciar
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
