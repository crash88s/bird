#!/data/data/com.termux/files/usr/bin/bash
# Estación de aves — corre en Termux, en el Android que se queda afuera.
#
# Graba el micrófono (a través de la app IP Webcam), corta el audio en bloques
# de 10 minutos y los sube al Worker de aves.selvinmejia.com. Si no hay internet,
# los bloques esperan en la cola y se suben después.
#
# Se maneja a distancia desde el repo: cada 15 minutos toma los ajustes publicados
# en /telefono/estacion.env (horario, calidad) y, si hay una versión nueva de este
# script en /telefono/estacion.sh, se actualiza solo. Cada 10 minutos reporta su
# estado (cola, espacio, batería) en /api/estado.
#
#   ./estacion.sh            arranca (lo hace solo al encender, vía Termux:Boot)
#   ./estacion.sh estado     cómo va: cola, ajustes, últimas líneas del registro
#   ./estacion.sh prueba     graba 5 s, mide el volumen y verifica el token
#   ./estacion.sh clave      usuario y contraseña de IP Webcam
#   ./estacion.sh token      cambia el token de subida
#   ./estacion.sh reiniciar  detiene y vuelve a arrancar
#   ./estacion.sh detener    detiene todo

VERSION="2026-11-16.5"
set -u
umask 077
DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG="$DIR/config"
REMOTO="$DIR/remoto.env"
[[ -f "$CONFIG" ]] || { echo "Falta $CONFIG — corre instalar.sh primero."; exit 1; }

cargar_config() {
  # shellcheck disable=SC1090
  source "$CONFIG"
  # ajustes publicados en el sitio (ganan sobre los locales); ya vienen validados
  # shellcheck disable=SC1090
  [[ -f "$REMOTO" ]] && source "$REMOTO"
  FUENTE="${FUENTE:-http://127.0.0.1:8080/audio.wav}"
  INICIO="${INICIO:-0400}"          # HHMM, hora local del teléfono
  FIN="${FIN:-2000}"
  BITRATE="${BITRATE:-96k}"         # por debajo de 64k BirdNET pierde especies
  BLOQUE_S="${BLOQUE_S:-600}"
  MAX_COLA_MB="${MAX_COLA_MB:-3000}"
}
cargar_config
: "${AVES_URL:?}" "${SUBIDA_TOKEN:?}"

COLA="$DIR/cola"
RECHAZADOS="$DIR/rechazados"
LOG="$DIR/estacion.log"
PID_FFMPEG="$DIR/.ffmpeg.pid"
PID_ESTACION="$DIR/.estacion.pid"
mkdir -p "$COLA" "$RECHAZADOS"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

fuente_visible() { printf '%s' "$FUENTE" | sed -E 's#//[^@/]*@#//***:***@#'; }

poner() {  # poner CLAVE valor  → escribe CLAVE="valor" en config (valores ya validados)
  local tmp="$CONFIG.tmp"
  grep -v "^$1=" "$CONFIG" > "$tmp" || true
  printf '%s="%s"\n' "$1" "$2" >> "$tmp"
  mv "$tmp" "$CONFIG"
}

recortar_log() {
  if [[ -f "$LOG" ]] && (( $(stat -c %s "$LOG") > 2000000 )); then
    tail -n 2000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
  fi
}

hhmm_a_min() { local v=$((10#$1)); echo $(( (v / 100) * 60 + v % 100 )); }

minutos_ahora() { echo $(( 10#$(date +%H) * 60 + 10#$(date +%M) )); }

en_horario() {
  local a i f
  a=$(minutos_ahora); i=$(hhmm_a_min "$INICIO"); f=$(hhmm_a_min "$FIN")
  if (( i < f )); then (( a >= i && a < f )); else (( a >= i || a < f )); fi  # horario que cruza medianoche
}

segundos_hasta_fin() {
  local a f s
  a=$(minutos_ahora); f=$(hhmm_a_min "$FIN")
  s=$(( (f - a) * 60 - 10#$(date +%S) ))
  (( s <= 0 )) && s=$(( s + 86400 ))
  echo "$s"
}

ffmpeg_corriendo() { [[ -f "$PID_FFMPEG" ]] && kill -0 "$(cat "$PID_FFMPEG")" 2>/dev/null; }

opciones_entrada() {
  case "$FUENTE" in
    http*) echo "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 10 -rw_timeout 20000000" ;;
    rtsp*) echo "-rtsp_transport tcp -timeout 20000000" ;;
  esac
}

# ------------------------------------------------------------------ grabar

sondear_fuente() {  # formato que entrega IP Webcam (frecuencia de muestreo): se reporta al sitio
  local info
  # shellcheck disable=SC2046
  info="$(timeout 20 ffprobe -v error $(opciones_entrada) -select_streams a:0 \
    -show_entries stream=codec_name,sample_rate,channels -of csv=p=0 "$FUENTE" 2>/dev/null | head -n 1)"
  if [[ -n "$info" ]]; then
    printf '%s' "$info" > "$DIR/.fuente_info"
    log "fuente de audio: $info"
  fi
}

grabar() {
  while true; do
    cargar_config
    if ! en_horario; then
      sleep 60
      continue
    fi
    local segs
    sondear_fuente
    segs=$(segundos_hasta_fin)
    log "grabando: $(fuente_visible), $BITRATE, bloques de $BLOQUE_S s, hasta las $FIN"
    # shellcheck disable=SC2046
    TZ=UTC ffmpeg -nostdin -hide_banner -loglevel warning $(opciones_entrada) -i "$FUENTE" -t "$segs" \
      -vn -ac 1 -ar 48000 -c:a libopus -b:a "$BITRATE" -application audio \
      -f segment -segment_time "$BLOQUE_S" -segment_atclocktime 1 -reset_timestamps 1 -strftime 1 \
      "$COLA/%Y%m%dT%H%M%SZ.opus" 2>> "$LOG" &
    echo $! > "$PID_FFMPEG"
    wait $!
    log "ffmpeg terminó"
    rm -f "$PID_FFMPEG"
    sleep 5
  done
}

# ------------------------------------------------------------------ subir

subir_bloque() {
  local f="$1" nombre code
  nombre=$(basename "$f")
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 600 --retry 2 \
    -H "Authorization: Bearer $SUBIDA_TOKEN" -H "Content-Type: audio/ogg" \
    --upload-file "$f" "$AVES_URL/api/subir/$nombre" 2>> "$LOG")
  case "$code" in
    201) rm -f "$f"; log "subido $nombre"; return 0 ;;
    401) log "token rechazado (401): cámbialo con ~/aves/estacion.sh token"; return 1 ;;
    4??) mv "$f" "$RECHAZADOS/"; log "rechazado $nombre ($code), movido a rechazados/"; return 0 ;;
    *)   log "no se pudo subir $nombre (código $code), reintento luego"; return 1 ;;
  esac
}

limpiar_cola() {
  # si el teléfono pasa días sin internet, se descartan los bloques más viejos
  local total viejo
  total=$(du -sm "$COLA" | cut -f1)
  while (( total > MAX_COLA_MB )); do
    viejo=$(ls -1 "$COLA"/*.opus 2>/dev/null | sort | head -n 1)
    [[ -z "$viejo" ]] && break
    rm -f "$viejo"
    log "cola llena: descarto $(basename "$viejo")"
    total=$(du -sm "$COLA" | cut -f1)
  done
}

# ------------------------------------------------------------------ a distancia

reiniciar_ffmpeg() { ffmpeg_corriendo && kill "$(cat "$PID_FFMPEG")" 2>/dev/null; return 0; }

actualizar_ajustes() {
  local nuevo
  nuevo="$(curl -fsS -m 20 "$AVES_URL/telefono/estacion.env" 2>/dev/null |
    grep -E '^(INICIO|FIN)=[0-9]{4}$|^BITRATE=[0-9]{2,3}k$|^(BLOQUE_S|MAX_COLA_MB)=[0-9]{2,5}$' || true)"
  [[ -z "$nuevo" ]] && return 0
  if [[ "$nuevo" != "$(cat "$REMOTO" 2>/dev/null)" ]]; then
    printf '%s\n' "$nuevo" > "$REMOTO"
    log "ajustes nuevos desde el sitio: $(printf '%s' "$nuevo" | tr '\n' ' ')"
    reiniciar_ffmpeg
  fi
}

autoactualizar() {
  [[ "${AUTOACTUALIZAR:-1}" == 1 ]] || return 0
  local tmp="$DIR/.estacion.sh.nuevo"
  curl -fsS -m 30 -o "$tmp" "$AVES_URL/telefono/estacion.sh" 2>/dev/null || { rm -f "$tmp"; return 0; }
  if cmp -s "$tmp" "$DIR/estacion.sh"; then rm -f "$tmp"; return 0; fi
  if ! bash -n "$tmp" 2>/dev/null || ! grep -q '^VERSION=' "$tmp"; then
    log "la versión publicada de estacion.sh no es válida; la ignoro"
    rm -f "$tmp"
    return 0
  fi
  chmod 700 "$tmp"
  mv "$tmp" "$DIR/estacion.sh"
  log "estación actualizada a $(grep -m1 '^VERSION=' "$DIR/estacion.sh"); reiniciando"
  touch "$DIR/.reiniciar"
  kill -TERM "$(cat "$PID_ESTACION")" 2>/dev/null
}

SIN_API_BATERIA=0
reportar() {
  local n mb libre grab=false bat="" est="" temp="" b
  n=$(ls -1 "$COLA"/*.opus 2>/dev/null | wc -l | tr -d ' ')
  mb=$(du -sm "$COLA" | cut -f1)
  libre=$(stat -f -c '%a %S' "$HOME" 2>/dev/null | awk '{printf "%d", $1 * $2 / 1048576}')
  [[ -z "$libre" ]] && libre=$(df -Pk "$HOME" 2>/dev/null | awk 'END {printf "%d", $4 / 1024}')
  ffmpeg_corriendo && grab=true
  if (( SIN_API_BATERIA == 0 )) && command -v termux-battery-status >/dev/null; then
    b="$(timeout 15 termux-battery-status 2>/dev/null || true)"
    bat=$(printf '%s' "$b" | grep -o '"percentage": *[0-9]*' | grep -o '[0-9]*$' || true)
    est=$(printf '%s' "$b" | grep -o '"status": *"[A-Z_]*"' | grep -o '[A-Z_]*"$' | tr -d '"' || true)
    temp=$(printf '%s' "$b" | grep -o '"temperature": *[0-9.]*' | grep -o '[0-9.]*$' || true)
    [[ -z "$bat" ]] && SIN_API_BATERIA=1
  fi
  if [[ -z "$bat" && -r /sys/class/power_supply/battery/capacity ]]; then
    bat=$(tr -dc '0-9' < /sys/class/power_supply/battery/capacity)
  fi
  curl -fsS -m 20 -o /dev/null -X PUT -H "Authorization: Bearer $SUBIDA_TOKEN" -H "Content-Type: application/json" \
    --data "$(printf '{"version":"%s","grabando":%s,"cola":%s,"cola_mb":%s,"libre_mb":%s,"bateria":%s,"estado_bateria":"%s","temperatura":%s,"horario":"%s-%s","bitrate":"%s","fuente":"%s"}' \
      "$VERSION" "$grab" "${n:-0}" "${mb:-0}" "${libre:-null}" "${bat:-null}" "$est" "${temp:-null}" "$INICIO" "$FIN" "$BITRATE" "$(tr -dc 'a-z0-9_,' < "$DIR/.fuente_info" 2>/dev/null)")" \
    "$AVES_URL/api/telefono" 2>/dev/null || true
}

subir() {
  local ultimo_reporte ultima_revision=0 ahora
  ultimo_reporte=$(( $(date +%s) - 540 ))  # primer reporte al minuto, cuando ya se sabe el formato del audio
  while true; do
    cargar_config
    ahora=$(date +%s)
    if (( ahora - ultima_revision >= 900 )); then
      ultima_revision=$ahora
      actualizar_ajustes
      autoactualizar
    fi
    mapfile -t archivos < <(ls -1 "$COLA"/*.opus 2>/dev/null | sort)
    local activo=""
    if ffmpeg_corriendo && (( ${#archivos[@]} > 0 )); then
      activo="${archivos[-1]}"  # el bloque que se está grabando
    fi
    for f in "${archivos[@]}"; do
      [[ "$f" == "$activo" ]] && continue
      if (( $(stat -c %s "$f") < 4000 )); then rm -f "$f"; continue; fi  # bloque vacío
      subir_bloque "$f" || break
    done
    limpiar_cola
    if (( ahora - ultimo_reporte >= 600 )); then
      ultimo_reporte=$ahora
      reportar
    fi
    recortar_log
    sleep 30
  done
}

# ------------------------------------------------------------------ comandos

detener() {
  [[ -f "$PID_ESTACION" ]] && kill "$(cat "$PID_ESTACION")" 2>/dev/null
  ffmpeg_corriendo && kill "$(cat "$PID_FFMPEG")" 2>/dev/null
  return 0
}

case "${1:-}" in
  estado)
    echo "Estación $VERSION"
    echo "Cola: $(ls -1 "$COLA"/*.opus 2>/dev/null | wc -l) bloques ($(du -sh "$COLA" | cut -f1))"
    echo "Horario: $INICIO–$FIN · ahora $(date +%H:%M) · $(en_horario && echo 'en horario' || echo 'en pausa')"
    echo "Audio: $(fuente_visible) · $BITRATE"
    [[ -f "$REMOTO" ]] && echo "Ajustes del sitio: $(tr '\n' ' ' < "$REMOTO")"
    { [[ -f "$PID_ESTACION" ]] && kill -0 "$(cat "$PID_ESTACION")" 2>/dev/null; } && echo "Estación: corriendo (PID $(cat "$PID_ESTACION"))" || echo "Estación: detenida"
    ffmpeg_corriendo && echo "ffmpeg: grabando" || echo "ffmpeg: detenido"
    echo "--- registro"
    tail -n 15 "$LOG" 2>/dev/null | sed -E 's#//[^@/ ]*@#//***@#g'
    exit 0 ;;
  prueba)
    if ffmpeg_corriendo; then
      # IP Webcam da el audio a un cliente a la vez: con la estación grabando, la prueba no podría leerlo
      echo "1) La estación está grabando ahora mismo, así que el micrófono funciona."
      echo "   Último bloque subido: $(grep 'subido ' "$LOG" 2>/dev/null | tail -n 1 | cut -c1-16) ($(grep -c 'subido ' "$LOG" 2>/dev/null) en total)"
      echo "   (Para probar el micrófono desde cero: ~/aves/estacion.sh detener y luego prueba.)"
    else
    echo "1) Leyendo 5 s de $(fuente_visible) ..."
    # shellcheck disable=SC2046
    SALIDA="$(ffmpeg -nostdin -hide_banner $(opciones_entrada) -t 5 -i "$FUENTE" -vn -af volumedetect -f null - 2>&1)"
    if printf '%s' "$SALIDA" | grep -E "mean_volume|max_volume"; then
      echo "   Micrófono OK (si mean_volume es menor a -70 dB, casi no entra sonido)."
    else
      printf '%s\n' "$SALIDA" | sed -E 's#//[^@/ ]*@#//***@#g' | tail -n 3 | sed 's/^/   /'
      if printf '%s' "$SALIDA" | grep -q "401"; then
        echo "   IP Webcam pide contraseña: configúrala con  ~/aves/estacion.sh clave"
      else
        echo "   No pude leer audio. ¿Está abierta IP Webcam con 'Iniciar servidor' y el audio activado?"
      fi
    fi
    fi
    echo "2) Verificando el token con $AVES_URL ..."
    code=$(curl -sS -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $SUBIDA_TOKEN" "$AVES_URL/api/verificar")
    [[ "$code" == 200 ]] && echo "   Token OK." || echo "   Falló (código $code). Revisa el token con  ~/aves/estacion.sh token"
    exit 0 ;;
  clave)
    echo "Usuario y contraseña de IP Webcam (los mismos que pusiste en la app)."
    echo "Usa solo letras, números, punto, guion o guion bajo."
    read -r -p "Usuario (vacío = sin contraseña): " U
    if [[ -z "$U" ]]; then
      poner FUENTE "http://127.0.0.1:8080/audio.wav"
    else
      read -r -s -p "Contraseña: " P; echo
      [[ "$U" =~ ^[A-Za-z0-9._-]+$ && "$P" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "Solo letras, números, punto, guion o guion bajo."; exit 1; }
      poner FUENTE "http://$U:$P@127.0.0.1:8080/audio.wav"
    fi
    echo "Guardado. Ahora:  ~/aves/estacion.sh prueba   y luego   ~/aves/estacion.sh reiniciar"
    exit 0 ;;
  token)
    read -r -s -p "Token de subida nuevo (no se verá): " T; echo
    [[ "$T" =~ ^[0-9a-f]{48}$ ]] || { echo "Eso no parece un token (48 caracteres, 0-9 y a-f)."; exit 1; }
    code=$(curl -sS -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $T" "$AVES_URL/api/verificar")
    [[ "$code" == 200 ]] || { echo "El sitio no aceptó ese token (código $code)."; exit 1; }
    poner SUBIDA_TOKEN "$T"
    echo "Token cambiado. Ahora:  ~/aves/estacion.sh reiniciar"
    exit 0 ;;
  detener)
    detener
    echo "Detenida."
    exit 0 ;;
  reiniciar)
    detener
    sleep 3
    nohup bash "$DIR/estacion.sh" >/dev/null 2>&1 &
    echo "Reiniciada. Mira cómo va con:  ~/aves/estacion.sh estado"
    exit 0 ;;
esac

# una sola instancia (con archivo de PID: un candado flock lo heredarían los procesos hijos)
estacion_corriendo() {
  local pid
  pid="$(cat "$PID_ESTACION" 2>/dev/null)" || return 1
  [[ -n "$pid" && "$pid" != "$$" ]] && kill -0 "$pid" 2>/dev/null && grep -q estacion "/proc/$pid/cmdline" 2>/dev/null
}
if estacion_corriendo; then echo "La estación ya está corriendo."; exit 0; fi

termux-wake-lock 2>/dev/null || true
echo $$ > "$PID_ESTACION"
log "=== estación $VERSION iniciada (horario $INICIO–$FIN, $BITRATE)"
terminar() {
  log "=== estación detenida"
  ffmpeg_corriendo && kill "$(cat "$PID_FFMPEG")" 2>/dev/null
  # shellcheck disable=SC2046
  kill $(jobs -p) 2>/dev/null
  rm -f "$PID_ESTACION" "$PID_FFMPEG"
  if [[ -f "$DIR/.reiniciar" ]]; then
    rm -f "$DIR/.reiniciar"
    exec bash "$DIR/estacion.sh"
  fi
  exit 0
}
trap terminar TERM INT HUP
grabar &
subir &
wait
