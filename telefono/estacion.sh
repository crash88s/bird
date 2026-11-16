#!/data/data/com.termux/files/usr/bin/bash
# Estación de aves — corre en Termux, en el Android que se queda afuera.
#
# Graba el micrófono (a través de la app IP Webcam), corta el audio en bloques
# de 10 minutos y los sube al Worker de aves.selvinmejia.com. Si no hay internet,
# los bloques esperan en la cola y se suben después.
#
#   ./estacion.sh            arranca (lo hace solo al encender, vía Termux:Boot)
#   ./estacion.sh estado     cómo va: cola, últimas líneas del registro
#   ./estacion.sh prueba     graba 5 s, mide el volumen y verifica el token
#   ./estacion.sh detener    detiene todo

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG="$DIR/config"
[[ -f "$CONFIG" ]] || { echo "Falta $CONFIG — corre instalar.sh primero."; exit 1; }
# shellcheck disable=SC1090
source "$CONFIG"

: "${AVES_URL:?}" "${SUBIDA_TOKEN:?}"
FUENTE="${FUENTE:-http://127.0.0.1:8080/audio.wav}"
INICIO="${INICIO:-0400}"          # HHMM, hora local del teléfono
FIN="${FIN:-2000}"
BITRATE="${BITRATE:-96k}"         # por debajo de 64k BirdNET pierde especies
BLOQUE_S="${BLOQUE_S:-600}"
MAX_COLA_MB="${MAX_COLA_MB:-3000}"

COLA="$DIR/cola"
RECHAZADOS="$DIR/rechazados"
LOG="$DIR/estacion.log"
PID_FFMPEG="$DIR/.ffmpeg.pid"
mkdir -p "$COLA" "$RECHAZADOS"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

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

grabar() {
  while true; do
    if ! en_horario; then
      sleep 60
      continue
    fi
    local segs
    segs=$(segundos_hasta_fin)
    log "grabando: $FUENTE, $BITRATE, $segs s hasta las $FIN"
    # shellcheck disable=SC2046
    TZ=UTC ffmpeg -nostdin -hide_banner -loglevel warning $(opciones_entrada) -i "$FUENTE" -t "$segs" \
      -vn -ac 1 -ar 48000 -c:a libopus -b:a "$BITRATE" -application audio \
      -f segment -segment_time "$BLOQUE_S" -segment_atclocktime 1 -reset_timestamps 1 -strftime 1 \
      "$COLA/%Y%m%dT%H%M%SZ.opus" 2>> "$LOG" &
    echo $! > "$PID_FFMPEG"
    wait $!
    log "ffmpeg terminó (código $?)"
    rm -f "$PID_FFMPEG"
    sleep 5
  done
}

subir_bloque() {
  local f="$1" nombre code
  nombre=$(basename "$f")
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 600 --retry 2 \
    -H "Authorization: Bearer $SUBIDA_TOKEN" -H "Content-Type: audio/ogg" \
    --upload-file "$f" "$AVES_URL/api/subir/$nombre" 2>> "$LOG")
  case "$code" in
    201) rm -f "$f"; log "subido $nombre"; return 0 ;;
    401) log "token rechazado (401): revisa SUBIDA_TOKEN en $CONFIG"; return 1 ;;
    4??) mv "$f" "$RECHAZADOS/"; log "rechazado $nombre ($code), movido a rechazados/"; return 0 ;;
    *)   log "no se pudo subir $nombre (código $code), reintento luego"; return 1 ;;
  esac
}

limpiar_cola() {
  # si el teléfono pasa días sin internet, se descartan los bloques más viejos
  local total
  total=$(du -sm "$COLA" | cut -f1)
  while (( total > MAX_COLA_MB )); do
    local viejo
    viejo=$(ls -1 "$COLA"/*.opus 2>/dev/null | sort | head -n 1)
    [[ -z "$viejo" ]] && break
    rm -f "$viejo"
    log "cola llena: descarto $(basename "$viejo")"
    total=$(du -sm "$COLA" | cut -f1)
  done
}

subir() {
  while true; do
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
    recortar_log
    sleep 30
  done
}

case "${1:-}" in
  estado)
    echo "Cola: $(ls -1 "$COLA"/*.opus 2>/dev/null | wc -l) bloques ($(du -sh "$COLA" | cut -f1))"
    echo "Horario: $INICIO–$FIN · ahora $(date +%H:%M) · $(en_horario && echo 'grabando' || echo 'en pausa')"
    ffmpeg_corriendo && echo "ffmpeg: corriendo" || echo "ffmpeg: detenido"
    echo "--- registro"
    tail -n 15 "$LOG" 2>/dev/null
    exit 0 ;;
  prueba)
    echo "1) Leyendo 5 s de $FUENTE ..."
    # shellcheck disable=SC2046
    if ffmpeg -nostdin -hide_banner $(opciones_entrada) -t 5 -i "$FUENTE" -vn -af volumedetect -f null - 2>&1 \
        | grep -E "mean_volume|max_volume"; then
      echo "   Micrófono OK (si mean_volume es menor a -70 dB, casi no entra sonido)."
    else
      echo "   No pude leer audio. ¿Está abierta IP Webcam con 'Iniciar servidor' y el audio activado?"
    fi
    echo "2) Verificando el token con $AVES_URL ..."
    code=$(curl -sS -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $SUBIDA_TOKEN" "$AVES_URL/api/verificar")
    [[ "$code" == 200 ]] && echo "   Token OK." || echo "   Falló (código $code). Revisa AVES_URL y SUBIDA_TOKEN."
    exit 0 ;;
  detener)
    [[ -f "$DIR/.estacion.pid" ]] && kill "$(cat "$DIR/.estacion.pid")" 2>/dev/null
    ffmpeg_corriendo && kill "$(cat "$PID_FFMPEG")" 2>/dev/null
    echo "Detenida."
    exit 0 ;;
esac

# una sola instancia
exec 9> "$DIR/.lock"
if ! flock -n 9; then echo "La estación ya está corriendo."; exit 0; fi

termux-wake-lock 2>/dev/null || true
echo $$ > "$DIR/.estacion.pid"
log "=== estación iniciada (horario $INICIO–$FIN, $BITRATE)"
terminar() {
  log "=== estación detenida"
  ffmpeg_corriendo && kill "$(cat "$PID_FFMPEG")" 2>/dev/null
  # shellcheck disable=SC2046
  kill $(jobs -p) 2>/dev/null
  rm -f "$DIR/.estacion.pid" "$PID_FFMPEG"
  exit 0
}
trap terminar TERM INT HUP
grabar &
subir &
wait
