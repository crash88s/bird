#!/data/data/com.termux/files/usr/bin/bash
# Estación de aves — la sonda: corre en Termux, en el Android que se queda afuera.
#
# Graba el micrófono (a través de la app IP Webcam), corta el audio en bloques
# de 10 minutos y los sube al Worker de aves.selvinmejia.com. Si no hay internet,
# los bloques esperan en la cola y se suben después.
#
# Se maneja a distancia desde el repo: cada 15 minutos toma los ajustes publicados
# en /telefono/estacion.env (horario, calidad) y, si hay una versión nueva de este
# script en /telefono/estacion.sh, se actualiza solo. Cada 10 minutos reporta su
# salud (memoria, CPU, almacenamiento, temperatura, red, micrófono…) en /api/estado,
# que se ve en aves.selvinmejia.com/sonda/.
#
# Con Termux:API (permiso de Ubicación "todo el tiempo" y de Teléfono) cada 3 horas
# anota dónde está (por la red); si se movió más de 1 km, cada 15 min mientras viaja (modo viaje); cada bloque viaja con la ubicación de cuando se grabó, para el mapa.
# Funciona con Wi-Fi o con datos móviles; con datos baja la calidad a BITRATE_DATOS (64k)
# para gastar menos (~470 MB por día de 16 h, contra ~700 MB a 96k).
#
#   ./estacion.sh            arranca (lo hace solo al encender, vía Termux:Boot)
#   ./estacion.sh estado     cómo va: cola, ajustes, IP Webcam, sus últimas caídas y el registro
#   ./estacion.sh prueba     graba 5 s, mide el volumen y verifica el token
#   ./estacion.sh clave      usuario y contraseña de IP Webcam
#   ./estacion.sh abrir      prueba la reapertura de IP Webcam (vía la app de automatización: ver abrir_ipwebcam)
#   ./estacion.sh token      cambia el token de subida
#   ./estacion.sh reiniciar  detiene y vuelve a arrancar
#   ./estacion.sh detener    detiene todo

VERSION="2026-12-27.2"
set -u
umask 077
DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG="$DIR/config"
REMOTO="$DIR/remoto.env"
[[ -f "$CONFIG" ]] || { echo "Falta $CONFIG — corre instalar.sh primero."; exit 1; }

cargar_config() {
  # se lee desde cero cada vez: si no, un ajuste viejo (p. ej. la calidad para datos) se quedaría pegado
  unset FUENTE INICIO FIN BITRATE BITRATE_DATOS BLOQUE_S MAX_COLA_MB VIGIA_S AUDIO_SOLO
  # shellcheck disable=SC1090
  source "$CONFIG"
  # ajustes publicados en el sitio (ganan sobre los locales); ya vienen validados
  # shellcheck disable=SC1090
  [[ -f "$REMOTO" ]] && source "$REMOTO"
  FUENTE="${FUENTE:-http://127.0.0.1:8080/audio.wav}"
  INICIO="${INICIO:-0400}"          # HHMM, hora local del teléfono
  FIN="${FIN:-2000}"
  BITRATE="${BITRATE:-96k}"         # por debajo de 64k BirdNET pierde especies
  BITRATE_DATOS="${BITRATE_DATOS:-64k}"
  BLOQUE_S="${BLOQUE_S:-600}"
  MAX_COLA_MB="${MAX_COLA_MB:-3000}"
  VIGIA_S="${VIGIA_S:-120}"         # sin audio nuevo este tiempo con ffmpeg "corriendo": la grabación se reinicia
  AUDIO_SOLO="${AUDIO_SOLO:-1}"     # 1: IP Webcam en modo "solo audio" (sin cámara: menos memoria, CPU y calor)
  if [[ "$(cat "$DIR/.conexion" 2>/dev/null)" == datos ]]; then BITRATE="$BITRATE_DATOS"; fi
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
  if [[ -f "$DIR/.reaperturas" ]] && (( $(wc -l < "$DIR/.reaperturas") > 200 )); then
    tail -n 50 "$DIR/.reaperturas" > "$DIR/.reaperturas.tmp" && mv "$DIR/.reaperturas.tmp" "$DIR/.reaperturas"
  fi
  if [[ -f "$DIR/.caidas" ]] && (( $(wc -l < "$DIR/.caidas") > 200 )); then
    tail -n 100 "$DIR/.caidas" > "$DIR/.caidas.tmp" && mv "$DIR/.caidas.tmp" "$DIR/.caidas"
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
    # sin "-reconnect": IP Webcam está en el mismo teléfono y su audio.wav es en vivo. Reconectar a media
    # transmisión ("Will reconnect at …") dejó a ffmpeg colgado 23 min sin audio el 24 nov 2026; es mejor que
    # ffmpeg termine (a los 20 s sin datos) y que grabar() abra una conexión nueva
    http*) echo "-rw_timeout 20000000" ;;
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

url_ipwebcam() { printf '%s' "$FUENTE" | sed -E 's#^(https?://[^/]+).*#\1#'; }  # http://[usuario:clave@]host:puerto

fuente_responde() {  # ¿IP Webcam está abierta y con el servidor encendido? (sin leer el audio: da un cliente a la vez)
  case "$FUENTE" in http*) ;; *) return 0 ;; esac
  # cualquier respuesta (también 401 si tiene contraseña) sirve. Si no, FUENTE_CODIGO dice por qué (código de curl):
  # 7 = nadie escucha en el puerto (la app se cerró), 28 = no contesta a tiempo (la app sigue, pero congelada)
  curl -s -o /dev/null -m 8 "$(url_ipwebcam)/"
  FUENTE_CODIGO=$?
  return "$FUENTE_CODIGO"
}

# ------------------------------------------------------------------ IP Webcam: ajustes y caídas

ipwebcam_status() {  # los ajustes actuales de IP Webcam (status.json); falla si no responde
  case "$FUENTE" in http*) ;; *) return 1 ;; esac
  curl -fsS -m 8 "$(url_ipwebcam)/status.json?show_avail=1" 2>/dev/null
}

valor_ipwebcam() {  # valor_ipwebcam <json> <clave> → su valor actual ("on", "off", "640x480"…); vacío si no existe
  printf '%s' "$1" | grep -o "\"$2\": *\"[^\"]*\"" | head -n 1 | sed -E 's/.*: *"([^"]*)"/\1/'
}

ajuste_ipwebcam() {  # ajuste_ipwebcam <clave> <valor>: lo cambia por la API de IP Webcam (/settings/…)
  curl -fsS -m 8 -o /dev/null "$(url_ipwebcam)/settings/$1?set=$2" 2>/dev/null
}

aligerar_ipwebcam() {
  # Con la lente tapada solo se usa el micrófono: en modo "solo audio" IP Webcam no enciende la cámara, gasta mucho
  # menos memoria, CPU y batería, y se calienta menos; son justo las cosas por las que Android cierra una app que
  # trabaja en segundo plano. Se activa sola (AUDIO_SOLO=1); si con eso el audio no llega, se regresa (ver grabar).
  local s v k
  s="$(ipwebcam_status)" || return 0
  printf '%s' "$s" > "$DIR/.ipwebcam.json"
  v="$(valor_ipwebcam "$s" audio_only)"
  [[ -z "$v" ]] && return 0  # esta versión de IP Webcam no tiene el ajuste
  if [[ "$AUDIO_SOLO" != 1 ]]; then
    # desactivado desde config o desde el sitio: si fue la estación la que lo encendió, lo apaga
    if [[ "$v" == on && -f "$DIR/.audio_solo_desde" ]] && ajuste_ipwebcam audio_only off; then
      rm -f "$DIR/.audio_solo_desde"
      log "IP Webcam: apagué el modo solo audio (AUDIO_SOLO=0)"
    fi
    return 0
  fi
  [[ -f "$DIR/.audio_solo_fallo" ]] && return 0  # ya se probó y así no llegaba el audio: no insistir
  # lo de la cámara que no se usa y la mantiene trabajando: grabar video, detectar movimiento, visión nocturna
  for k in video_recording motion_detect night_vision; do
    if [[ "$(valor_ipwebcam "$s" "$k")" == on ]] && ajuste_ipwebcam "$k" off; then log "IP Webcam: apagué $k (no se usa)"; fi
  done
  [[ "$v" == on ]] && return 0
  ajuste_ipwebcam audio_only on || return 0
  # .audio_solo_desde: lo encendió la estación (para apagarlo si AUDIO_SOLO=0); .audio_solo_probando: hasta que se
  # grabe un rato bien así (si no, grabar() lo regresa). Se marcan ya, por si IP Webcam tarda en contestar después.
  date +%s > "$DIR/.audio_solo_desde"
  date +%s > "$DIR/.audio_solo_probando"
  for k in 1 2 3 4 5; do
    sleep 3
    s="$(ipwebcam_status)" || continue
    printf '%s' "$s" > "$DIR/.ipwebcam.json"
    if [[ "$(valor_ipwebcam "$s" audio_only)" == on ]]; then
      log "IP Webcam: activé el modo solo audio (la cámara queda apagada)"
      return 0
    fi
  done
  log "IP Webcam: pedí el modo solo audio y no lo confirma; se verá al grabar"
}

regresar_audio_solo() {  # el audio no llega en modo solo audio: se vuelve como estaba y no se insiste
  [[ -f "$DIR/.audio_solo_probando" ]] || return 1
  ajuste_ipwebcam audio_only off
  rm -f "$DIR/.audio_solo_desde" "$DIR/.audio_solo_probando"
  touch "$DIR/.audio_solo_fallo"
  log "IP Webcam: en modo solo audio no llegaba el audio; lo regresé como estaba (para volver a probar: rm ~/aves/.audio_solo_fallo)"
  return 0
}

# ------------------------------------------------------------------ cargador
# El 13 dic 2026 IP Webcam se cayó 16 min después de conectar el cargador (carga rápida). Para ver si siempre pasa,
# se anota cada vez que se conecta o desconecta (revisado cada minuto) y la caída dice cuánto hacía del último cambio.

estado_cargador() {  # conectado | desconectado | (vacío si no se sabe)
  local s="" b
  for b in /sys/class/power_supply/usb/online /sys/class/power_supply/ac/online; do
    [[ -r "$b" ]] || continue
    [[ "$(cat "$b" 2>/dev/null)" == 1 ]] && { echo conectado; return; }
    s=desconectado
  done
  if [[ -z "$s" && -r /sys/class/power_supply/battery/status ]]; then
    case "$(cat /sys/class/power_supply/battery/status 2>/dev/null)" in
      Charging|Full) s=conectado ;; Discharging|"Not charging") s=desconectado ;;
    esac
  fi
  if [[ -z "$s" ]] && hay_api termux-battery-status; then
    case "$(api 10 termux-battery-status | grep -o '"plugged": *"[A-Z_]*"')" in
      *UNPLUGGED*) s=desconectado ;; *PLUGGED*) s=conectado ;;
    esac
  fi
  echo "$s"
}

revisar_cargador() {
  local c
  c="$(estado_cargador)"
  [[ -z "$c" || "$c" == "$(cut -d' ' -f2 "$DIR/.cargador" 2>/dev/null)" ]] && return 0
  [[ -f "$DIR/.cargador" ]] && log "cargador: $c"
  echo "$(date +%s) $c" > "$DIR/.cargador"
}

cargador_reciente() {  # ", cargador conectado hace 16 min" si cambió en la última hora (para el contexto de la caída)
  local t c m
  read -r t c < "$DIR/.cargador" 2>/dev/null || return 0
  m=$(( ($(date +%s) - ${t:-0}) / 60 ))
  (( m <= 60 )) && printf ', cargador %s hace %d min' "$c" "$m"
}

contexto_caida() {  # cuando IP Webcam deja de responder: cómo estaba el teléfono, para encontrar la causa si se repite
  local mem tot swap b bat="" est="" temp="" edad="" cpu partes=()
  mem=$(awk '/^MemAvailable:/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null)
  tot=$(awk '/^MemTotal:/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null)
  swap=$(awk '/^SwapFree:/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null)
  if hay_api termux-battery-status; then
    b="$(api 15 termux-battery-status || true)"
    bat=$(printf '%s' "$b" | grep -o '"percentage": *[0-9]*' | grep -o '[0-9]*$' || true)
    est=$(printf '%s' "$b" | grep -o '"status": *"[A-Z_]*"' | grep -o '[A-Z_]*"$' | tr -d '"' || true)
    temp=$(printf '%s' "$b" | grep -o '"temperature": *[0-9.]*' | grep -o '[0-9.]*$' || true)
  fi
  cpu="$(temperatura_cpu)"
  partes+=("memoria disponible ${mem:-?} de ${tot:-?} MB${swap:+ (swap libre $swap MB)}")
  [[ -n "$cpu" ]] && partes+=("CPU a ${cpu}°C")
  [[ -n "$bat" ]] && partes+=("batería ${bat}%${est:+ ($est)}${temp:+ a ${temp}°C}")
  partes+=("conexión $(cat "$DIR/.conexion" 2>/dev/null || echo '?')")
  if [[ -f "$DIR/.ipwebcam.json" ]]; then
    edad="$(( ($(date +%s) - $(stat -c %Y "$DIR/.ipwebcam.json")) / 60 ))"
    partes+=("solo audio: $(valor_ipwebcam "$(cat "$DIR/.ipwebcam.json")" audio_only) (visto hace $edad min)")
  fi
  log "  así estaba el teléfono: $(printf ' %s ·' "${partes[@]}" | sed 's/ ·$//; s/^ //')"
  # corta y sin acentos, para el sitio (la página Sonda y el historial): así se ve la causa sin entrar al teléfono
  printf '%s' "$(date +%d-%m\ %H:%M) curl ${FUENTE_CODIGO:-?}$(cargador_reciente), mem ${mem:-?} de ${tot:-?}MB, CPU ${cpu:-?}C, bat ${bat:-?} ${est:-?} ${temp:-?}C, $(cat "$DIR/.conexion" 2>/dev/null || echo '?')" \
    > "$DIR/.caida_contexto"
}

caidas_7d() {  # cuántas veces se cerró IP Webcam en los últimos 7 días (contando la de ahora, si sigue cerrada)
  local desde n
  desde=$(( $(date +%s) - 7 * 86400 ))
  n=$(awk -v d="$desde" '$2 >= d' "$DIR/.caidas" 2>/dev/null | wc -l | tr -d ' ')
  [[ -f "$DIR/.sin_fuente" ]] && n=$(( n + 1 ))
  echo "$n"
}

AVISO_AUTOMATIZACION="com.selvinmejia.aves.ABRIR_IPWEBCAM"

lanzador_am() {  # el comando am que sirve en este Termux (vacío si ninguno)
  local sock="${PREFIX:-/data/data/com.termux/files/usr}/../apps/com.termux/termux-am/am.sock"
  if command -v termux-am >/dev/null && [[ -S "$sock" ]]; then echo termux-am
  elif command -v am >/dev/null; then echo am
  elif [[ -x /system/bin/am ]]; then echo /system/bin/am
  fi
}

esperar_ipwebcam() {  # esperar_ipwebcam <segundos>: true si IP Webcam responde antes
  local i
  for i in $(seq 1 $(( $1 / 3 ))); do
    sleep 3
    fuente_responde && return 0
  done
  return 1
}

abrir_por_automatizacion() {
  # Android no deja que Termux encienda el servidor de IP Webcam (su pantalla com.pas.webcam.Rolling "not exported",
  # 21 nov 2026). Lo hace una app de automatización con permiso de Accesibilidad (MacroDroid): Termux le manda este
  # aviso (broadcast) y la macro enciende la pantalla, abre IP Webcam, toca «Iniciar servidor» y vuelve al inicio.
  # Sin la macro el aviso no hace nada. Además se intenta el aviso propio de IP Webcam (com.pas.webcam.CONTROL).
  local ver="${1:-0}" l
  l="$(lanzador_am)"
  [[ -z "$l" ]] && return 1
  timeout 25 "$l" broadcast --user 0 -a com.pas.webcam.CONTROL --es action start > "$DIR/.am" 2>&1 < /dev/null
  (( ver )) && echo "   aviso de IP Webcam (com.pas.webcam.CONTROL): $(head -n 1 "$DIR/.am" | cut -c1-120)"
  if esperar_ipwebcam 9; then log "abrí IP Webcam de nuevo (com.pas.webcam.CONTROL)"; return 0; fi
  timeout 25 "$l" broadcast --user 0 -a "$AVISO_AUTOMATIZACION" > "$DIR/.am" 2>&1 < /dev/null
  (( ver )) && echo "   aviso a la app de automatización ($AVISO_AUTOMATIZACION): $(head -n 1 "$DIR/.am" | cut -c1-120)"
  if esperar_ipwebcam 60; then
    log "abrí IP Webcam de nuevo (app de automatización)"
    (( ver )) && echo "   → IP Webcam respondió: la app de automatización funcionó"
    return 0
  fi
  log "avisé a la app de automatización y IP Webcam no responde (¿está la macro de MacroDroid?)"
  return 1
}

abrir_ipwebcam() {  # Android (HyperOS) a veces cierra IP Webcam: se vuelve a abrir con el servidor encendido
  abrir_por_automatizacion "${1:-0}" && return 0
  # La forma oficial (ip-webcam.appspot.com/cheats.html) es abrir la clase com.pas.webcam.Rolling, que enciende el
  # servidor; sirve para IP Webcam y para IP Webcam Pro (paquete com.pas.webcam.pro). Se prueba con:
  #   - termux-am (termux-am-socket): se lo pide a la app de Termux; solo existe en Termux 0.119+, así que se usa
  #     únicamente si su socket está;
  #   - am de Termux (app_process) con --user 0 (sin eso, versiones viejas fallan con SecurityException);
  #   - /system/bin/am, el de Android.
  # Lo que cuenta no es lo que responda am, sino que el servidor de IP Webcam conteste después.
  # Con "abrir_ipwebcam 1" muestra lo que responde Android en cada intento.
  local ver="${1:-0}" l p salida codigo i corta
  local lanzadores=()
  local sock="${PREFIX:-/data/data/com.termux/files/usr}/../apps/com.termux/termux-am/am.sock"
  command -v termux-am >/dev/null && [[ -S "$sock" ]] && lanzadores+=("termux-am")
  command -v am >/dev/null && lanzadores+=("am")
  [[ -x /system/bin/am ]] && lanzadores+=("/system/bin/am")
  if (( ${#lanzadores[@]} == 0 )); then
    log "no puedo abrir IP Webcam: no hay comando am"
    (( ver )) && echo "   No hay comando am. Instálalo con:  pkg install termux-am"
    return 1
  fi
  for l in "${lanzadores[@]}"; do
    for p in com.pas.webcam com.pas.webcam.pro; do
      # a un archivo y no a $(…): si algo que lanza am se queda con la salida abierta, la estación no se traba
      timeout 25 "$l" start --user 0 -n "$p/com.pas.webcam.Rolling" > "$DIR/.am" 2>&1 < /dev/null
      codigo=$?
      salida="$(tr '\t' ' ' < "$DIR/.am" 2>/dev/null | tr -s ' ')"
      # la primera línea y la causa de la excepción (lo útil de un error de Java)
      corta="$({ head -n 1 <<< "$salida"; grep -m 2 -iE 'caused by|securityexception|exception:|error:' <<< "$salida"; } | tr '\n' ' ' | cut -c1-300)"
      (( ver )) && printf '   %s · %s → código %s: %s\n' "$l" "$p" "$codigo" "${corta:-(sin respuesta)}"
      case "$salida" in
        *"does not exist"*|*"Error type 3"*|*"nable to resolve"*) continue ;;  # esa versión no está instalada
      esac
      for i in $(seq 1 15); do
        sleep 2
        if fuente_responde; then
          log "abrí IP Webcam de nuevo ($l, $p)"
          (( ver )) && echo "   → IP Webcam respondió a los $(( i * 2 )) s"
          return 0
        fi
      done
      log "pedí abrir IP Webcam ($l, $p) y no responde: ${corta:0:200}"
      break  # con este lanzador no funcionó: probar con el siguiente
    done
  done
  log "no pude abrir IP Webcam: ábrela y toca Iniciar servidor"
  return 1
}

vigilar_ffmpeg() {  # mientras ffmpeg corre: si el bloque que graba deja de crecer VIGIA_S segundos, se reinicia
  local pid=$1 firma="" nueva ultimo actual arranque
  ultimo=$(date +%s)
  arranque=$ultimo
  while kill -0 "$pid" 2>/dev/null; do
    sleep 10
    actual="$(ls -1t "$COLA"/*.opus 2>/dev/null | head -n 1)"
    nueva="$actual:$( [[ -n "$actual" ]] && stat -c %s "$actual" 2>/dev/null)"
    if [[ "$nueva" != "$firma" ]]; then
      firma="$nueva"
      ultimo=$(date +%s)
      # ya lleva un minuto grabando: si se acababa de poner en solo audio, así funciona y se queda
      (( ultimo - arranque >= 60 )) && rm -f "$DIR/.audio_solo_probando"
    elif (( $(date +%s) - ultimo >= VIGIA_S )); then
      log "ffmpeg sigue abierto pero sin audio nuevo hace $VIGIA_S s: se reinicia la grabación"
      kill "$pid" 2>/dev/null
      sleep 3
      kill -9 "$pid" 2>/dev/null
      return
    fi
  done
}

grabar() {
  local fallas=0 ultimo_intento=0 rapidas=0 inicio
  while true; do
    cargar_config
    if ! en_horario; then
      sleep 60
      continue
    fi
    if ! fuente_responde; then
      fallas=$((fallas + 1))
      if (( fallas == 1 )); then
        case "${FUENTE_CODIGO:-}" in
          7) causa="nadie escucha en su puerto: Android cerró la app o se detuvo el servidor" ;;
          28) causa="no contesta: la app sigue abierta pero congelada" ;;
          52|56) causa="cortó la conexión" ;;
          *) causa="curl respondió ${FUENTE_CODIGO:-?}" ;;
        esac
        log "IP Webcam no responde ($causa)"
        [[ -f "$DIR/.sin_fuente" ]] || date +%s > "$DIR/.sin_fuente"
        ( contexto_caida ) &
      fi
      # Termux no puede abrirla directo ("not exported", 21 nov 2026): se lo pide a la app de automatización
      # (abrir_ipwebcam) al minuto y luego cada 5 min. Para apagarlo: ABRIR_IPWEBCAM=0 en config.
      if [[ "${ABRIR_IPWEBCAM:-1}" == 1 ]] && (( fallas >= 4 && $(date +%s) - ultimo_intento >= 300 )); then
        ultimo_intento=$(date +%s)
        abrir_ipwebcam && echo "$ultimo_intento" >> "$DIR/.reaperturas"
      fi
      sleep $(( fallas < 10 ? 15 : 30 ))
      continue
    fi
    if [[ -f "$DIR/.sin_fuente" ]]; then
      log "IP Webcam volvió a responder (estuvo sin audio $(( ($(date +%s) - $(cat "$DIR/.sin_fuente")) / 60 )) min)"
      echo "$(cat "$DIR/.sin_fuente") $(date +%s)" >> "$DIR/.caidas"  # inicio y fin, para contarlas (estado y sitio)
      rm -f "$DIR/.sin_fuente"
    fi
    fallas=0
    local segs
    aligerar_ipwebcam
    sondear_fuente
    segs=$(segundos_hasta_fin)
    log "grabando: $(fuente_visible), $BITRATE, bloques de $BLOQUE_S s, hasta las $FIN"
    inicio=$(date +%s)
    # shellcheck disable=SC2046
    TZ=UTC ffmpeg -nostdin -hide_banner -loglevel warning $(opciones_entrada) -i "$FUENTE" -t "$segs" \
      -vn -ac 1 -ar 48000 -c:a libopus -b:a "$BITRATE" -application audio \
      -f segment -segment_time "$BLOQUE_S" -segment_atclocktime 1 -reset_timestamps 1 -strftime 1 \
      "$COLA/%Y%m%dT%H%M%SZ.opus" 2>> "$LOG" &
    local pid=$!
    echo "$pid" > "$PID_FFMPEG"
    vigilar_ffmpeg "$pid"
    wait "$pid" 2>/dev/null
    log "ffmpeg terminó"
    rm -f "$PID_FFMPEG"
    # si ffmpeg se cae enseguida una y otra vez (p. ej. IP Webcam abierta pero sin audio), esperar más entre intentos
    if (( $(date +%s) - inicio < 30 )); then rapidas=$((rapidas + 1)); else rapidas=0; fi
    # recién puesta en solo audio y el audio no llega (ffmpeg se cae enseguida 3 veces): se regresa como estaba
    if (( rapidas >= 3 )) && [[ -f "$DIR/.audio_solo_probando" ]]; then
      regresar_audio_solo && rapidas=0
    fi
    sleep $(( rapidas < 3 ? 5 : (rapidas < 10 ? 20 : 60) ))
  done
}

# ------------------------------------------------------------------ subir

ubicacion_de_bloque() {  # "lat,lon,precisión,epoch" más cercana a cuando se grabó el bloque (máx. 12 h: se lee cada 3 h)
  local n="$1" t
  [[ -f "$DIR/.ubicaciones" ]] || return 0
  t=$(date -d "${n:0:4}-${n:4:2}-${n:6:2} ${n:9:2}:${n:11:2}:${n:13:2} UTC" +%s 2>/dev/null) || return 0
  awk -v t="$t" '{d = $1 - t; if (d < 0) d = -d; if (min == "" || d < min) {min = d; l = $2 "," $3 "," $4 "," $1}}
    END {if (min != "" && min <= 43200) print l}' "$DIR/.ubicaciones"
}

subir_bloque() {
  local f="$1" nombre code nivel u
  local extra=()
  nombre=$(basename "$f")
  u=$(ubicacion_de_bloque "$nombre")
  [[ -n "$u" ]] && extra=(-H "X-Ubicacion: $u")
  nivel=$(ffmpeg -hide_banner -nostdin -i "$f" -af volumedetect -f null - 2>&1 |
    grep -o 'mean_volume: -\?[0-9.]*' | grep -o -- '-\?[0-9.]*$' || true)
  [[ -n "$nivel" ]] && printf '%s' "$nivel" > "$DIR/.nivel"
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 600 --retry 2 \
    -H "Authorization: Bearer $SUBIDA_TOKEN" -H "Content-Type: audio/ogg" "${extra[@]}" \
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

# ------------------------------------------------------------------ ubicación y red (Termux:API)

hay_api() { command -v "$1" >/dev/null; }

# Termux:API no se lleva bien con llamadas al mismo tiempo (una ubicación en curso puede dejar sin
# respuesta a la batería o al Wi-Fi), así que se hacen de una en una con un candado.
api() {  # api <segundos> <comando> [args…]
  local t="$1"; shift
  hay_api "$1" || return 1
  if command -v flock >/dev/null; then
    flock -w $(( t + 180 )) "$DIR/.api.lock" timeout "$t" "$@" 2>/dev/null
  else
    timeout "$t" "$@" 2>/dev/null
  fi
}

campo() { grep -o "\"$1\": *-\?[0-9.]*" | head -n 1 | grep -o -- '-\?[0-9.]*$'; }

pedir_ubicacion() {  # pedir_ubicacion "seg proveedor modo"… → "lat lon precisión_m antigüedad_s" de la primera que sirva
  local intento j lat lon acc edad
  for intento in "$@"; do
    set -- $intento
    j="$(api "$1" termux-location -p "$2" -r "$3" || true)"
    lat=$(printf '%s' "$j" | campo latitude)
    if [[ -z "$lat" ]]; then
      printf '%s' "$j" | grep -qi permission && touch "$DIR/.ubicacion_sin_permiso"
      continue
    fi
    lon=$(printf '%s' "$j" | campo longitude)
    acc=$(printf '%s' "$j" | campo accuracy)
    edad=$(printf '%s' "$j" | campo elapsedMs)
    edad=${edad%.*}
    edad=$(( ${edad:-0} / 1000 ))  # antigüedad de la lectura (s): una "última conocida" puede ser vieja
    [[ -n "$lon" ]] && (( edad <= 21600 )) || continue  # más de 6 h: no sirve
    echo "$lat $lon ${acc:-0} $edad"
    return 0
  done
  return 1
}

mas_que() { awk -v a="$1" -v b="$2" 'BEGIN {exit !(a > b)}'; }  # mas_que <a> <b>: a > b (con decimales)

en_viaje() { [[ -n "$(find "$DIR/.en_viaje" -mmin -360 2>/dev/null)" ]]; }  # se movió en las últimas 6 h

actualizar_ubicacion() {  # en segundo plano: el GPS puede tardar
  # Normalmente cada 3 h y por la red (Wi-Fi/antenas): en casa la sonda no se mueve y el GPS gasta batería.
  # Modo viaje: si la lectura nueva está a más de 1 km de la anterior (y más que el margen de las dos), por 6 h se
  # lee cada 15 min (ver subir); cada movimiento alarga esas 6 h. El GPS se usa si la red no da nada, si su margen
  # pasa de 2 km (antenas lejanas: el diario descarta lo que pase de 5 km) o si en 24 h no hubo ninguna ubicación.
  hay_api termux-location || return 0
  local r g lat lon acc edad previa d intentos=("45 network once" "15 network last" "15 passive last")
  [[ -n "$(find "$DIR/.ubicaciones" -mmin -1440 2>/dev/null)" ]] || intentos=("45 network once" "120 gps once" "15 network last" "15 passive last")
  rm -f "$DIR/.ubicacion_sin_permiso"
  r="$(pedir_ubicacion "${intentos[@]}")"
  if [[ -z "$r" ]] || mas_que "$(cut -d' ' -f3 <<< "$r")" 2000; then
    g="$(pedir_ubicacion "120 gps once")"
    if [[ -n "$g" ]] && { [[ -z "$r" ]] || mas_que "$(cut -d' ' -f3 <<< "$r")" "$(cut -d' ' -f3 <<< "$g")"; }; then r="$g"; fi
  fi
  if [[ -z "$r" ]]; then
    if [[ -f "$DIR/.ubicacion_sin_permiso" ]]; then
      # una vez por hora en el registro: falta el permiso "todo el tiempo"
      [[ -n "$(find "$DIR/.aviso_ubicacion" -mmin -60 2>/dev/null)" ]] ||
        { log "ubicación: Termux:API no tiene permiso de ubicación «todo el tiempo»"; touch "$DIR/.aviso_ubicacion"; }
    fi
    return 0
  fi
  read -r lat lon acc edad <<< "$r"
  previa="$(tail -n 1 "$DIR/.ubicaciones" 2>/dev/null)"
  if [[ -n "$previa" ]]; then
    # distancia aproximada en km y si cuenta como movimiento (más de 1 km y más que el margen de las dos lecturas)
    d="$(awk -v p="$previa" -v la="$lat" -v lo="$lon" -v ac="$acc" 'BEGIN {
      split(p, q, " "); dy = (la - q[2]) * 110.57; dx = (lo - q[3]) * 111.32 * cos(la * 3.14159265 / 180)
      km = sqrt(dx * dx + dy * dy); m = (q[4] + ac) / 1000; if (m < 1) m = 1
      printf "%.1f %d", km, (km > m) }')"
    if [[ "${d##* }" == 1 ]]; then
      en_viaje || log "ubicación: me moví ${d% *} km: modo viaje (ubicación cada 15 min mientras me mueva y 6 h más)"
      touch "$DIR/.en_viaje"
    fi
  fi
  printf '%s %s %s %s\n' "$(( $(date +%s) - edad ))" "$lat" "$lon" "${acc:-0}" >> "$DIR/.ubicaciones"
  tail -n 300 "$DIR/.ubicaciones" > "$DIR/.ubicaciones.tmp" && mv "$DIR/.ubicaciones.tmp" "$DIR/.ubicaciones"
}

conexion() {  # wifi | datos | (vacío si no se sabe: entonces no se cambia nada)
  local j
  j="$(api 15 termux-wifi-connectioninfo || true)"
  [[ "$j" == *supplicant_state* ]] || return 0
  if printf '%s' "$j" | grep -q '"supplicant_state": *"COMPLETED"'; then echo wifi; else echo datos; fi
}

revisar_conexion() {  # con datos móviles se graba a BITRATE_DATOS para gastar menos
  local c
  c=$(conexion)
  [[ -z "$c" || "$c" == "$(cat "$DIR/.conexion" 2>/dev/null)" ]] && return 0
  printf '%s' "$c" > "$DIR/.conexion"
  log "conexión: $c"
  reiniciar_ffmpeg
}

# ------------------------------------------------------------------ a distancia

reiniciar_ffmpeg() { ffmpeg_corriendo && kill "$(cat "$PID_FFMPEG")" 2>/dev/null; return 0; }

actualizar_ajustes() {
  local nuevo
  nuevo="$(curl -fsS -m 20 "$AVES_URL/telefono/estacion.env" 2>/dev/null |
    grep -E '^(INICIO|FIN)=[0-9]{4}$|^(BITRATE|BITRATE_DATOS)=[0-9]{2,3}k$|^(BLOQUE_S|MAX_COLA_MB)=[0-9]{2,5}$|^AUDIO_SOLO=[01]$' || true)"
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


num() { [[ "${1:-}" =~ ^-?[0-9]+(\.[0-9]+)?$ ]] && printf '%s' "$1" || printf 'null'; }
txt() { printf '"%s"' "$(printf '%s' "${1:-}" | tr -dc 'A-Za-z0-9 _.,:+-')"; }

cpu_audio() {  # % de un núcleo que usa ffmpeg (la grabación), medido en 2 s
  ffmpeg_corriendo || { printf '0'; return; }
  local pid t1 t2
  pid=$(cat "$PID_FFMPEG")
  t1=$(awk '{print $14 + $15}' "/proc/$pid/stat" 2>/dev/null)
  sleep 2
  t2=$(awk '{print $14 + $15}' "/proc/$pid/stat" 2>/dev/null)
  [[ -n "$t1" && -n "$t2" ]] && awk -v a="$t1" -v b="$t2" 'BEGIN {printf "%.1f", (b - a) / 2}'
}

temperatura_cpu() {  # la más alta de los sensores del procesador (cpu-*, cpuss-*) que Android deje leer (°C)
  # Solo zonas del CPU: hay "zonas térmicas" que no son temperaturas, como socd (lo que le falta a la batería para
  # estar llena: daba "95 °C" con la batería al 5 %, 18 dic 2026), vbat, ibat o bcl. Si el teléfono no dice el tipo
  # de ninguna zona del CPU, se usan todas las demás menos esas.
  local z v t max="" max_otras=""
  for z in /sys/class/thermal/thermal_zone*; do
    v=$(cat "$z/temp" 2>/dev/null) || continue
    [[ "$v" =~ ^[0-9]+$ ]] || continue
    (( v > 1000 )) && v=$(( v / 1000 ))
    (( v >= 15 && v <= 110 )) || continue
    t=$(cat "$z/type" 2>/dev/null)
    case "$t" in
      cpu*) if [[ -z "$max" ]] || (( v > max )); then max=$v; fi ;;
      ""|*socd*|*vbat*|*ibat*|*bcl*|*lvl*|*wireless*|*batt*) ;;
      *) if [[ -z "$max_otras" ]] || (( v > max_otras )); then max_otras=$v; fi ;;
    esac
  done
  printf '%s' "${max:-$max_otras}"
}

# Los últimos 3 arranques de la estación: "lo último que anotó antes a cuándo arrancó", para ver cortes sin tocar el teléfono
arranques() {
  awk '/=== estación .* iniciada/ {print substr(prev, 6, 11) " a " substr($0, 6, 11) ","} {prev = $0}' "$LOG" 2>/dev/null | tail -n 3 | paste -sd' ' -
}

reportar() {
  local n mb libre total grab=false bat="" est="" temp="" b="" wifi="" hace_1h fallos reinicios con_api=false
  local operador="" red="" senal="" nivel_red="" ubi="" error_api="" dev cel salud="" corriente="" enchufe=""
  local cap_pct="" ciclos="" ps=/sys/class/power_supply/battery
  n=$(ls -1 "$COLA"/*.opus 2>/dev/null | wc -l | tr -d ' ')
  mb=$(du -sm "$COLA" | cut -f1)
  libre=$(stat -f -c '%a %S' "$HOME" 2>/dev/null | awk '{printf "%d", $1 * $2 / 1048576}')
  total=$(stat -f -c '%b %S' "$HOME" 2>/dev/null | awk '{printf "%d", $1 * $2 / 1048576}')
  [[ -z "$libre" ]] && libre=$(df -Pk "$HOME" 2>/dev/null | awk 'END {printf "%d", $4 / 1024}')
  ffmpeg_corriendo && grab=true
  if hay_api termux-battery-status; then
    # cada dato por su lado: si uno no responde, los demás igual se reportan
    b="$(api 15 termux-battery-status || true)"
    bat=$(printf '%s' "$b" | grep -o '"percentage": *[0-9]*' | grep -o '[0-9]*$' || true)
    est=$(printf '%s' "$b" | grep -o '"status": *"[A-Z_]*"' | grep -o '[A-Z_]*"$' | tr -d '"' || true)
    temp=$(printf '%s' "$b" | grep -o '"temperature": *[0-9.]*' | grep -o '[0-9.]*$' || true)
    salud=$(printf '%s' "$b" | grep -o '"health": *"[A-Z_]*"' | grep -o '[A-Z_]*"$' | tr -d '"' || true)
    enchufe=$(printf '%s' "$b" | grep -o '"plugged": *"[A-Z_]*"' | grep -o '[A-Z_]*"$' | tr -d '"' || true)
    corriente=$(printf '%s' "$b" | campo current)  # µA (+ entra / - sale, según el teléfono)
    [[ -n "$corriente" ]] && corriente=$(awk -v c="$corriente" 'BEGIN {v = c; if (v > 20000 || v < -20000) v = v / 1000; printf "%d", v}')
    [[ -z "$bat" ]] && error_api="bateria: ${b:-sin respuesta}"
    wifi=$(api 15 termux-wifi-connectioninfo | grep -o '"rssi": *-\?[0-9]*' | grep -o -- '-\?[0-9]*$' || true)
    (( ${wifi:-0} <= -127 )) && wifi=""  # -127: sin Wi-Fi
    dev="$(api 15 termux-telephony-deviceinfo || true)"
    operador=$(printf '%s' "$dev" | grep -o '"network_operator_name": *"[^"]*"' | sed 's/.*: *"//; s/"$//')
    red=$(printf '%s' "$dev" | grep -o '"network_type": *"[^"]*"' | sed 's/.*: *"//; s/"$//')
    cel="$(api 15 termux-telephony-cellinfo | tr -d '\n' | sed 's/},/}\n/g' | grep '"registered": *true' | head -n 1 || true)"
    senal=$(printf '%s' "$cel" | campo dbm)
    nivel_red=$(printf '%s' "$cel" | campo level)
    [[ -n "$bat$wifi$operador$senal" ]] && con_api=true
    [[ -z "$error_api" && "$con_api" == false ]] && error_api="sin respuesta de Termux:API"
  fi
  # desgaste: capacidad real contra la de fábrica y ciclos (si Android deja leerlos; en muchos teléfonos no)
  local cf cfd
  cf=$(tr -dc '0-9' < "$ps/charge_full" 2>/dev/null); cfd=$(tr -dc '0-9' < "$ps/charge_full_design" 2>/dev/null)
  [[ -n "$cf" && -n "$cfd" && "$cfd" != 0 ]] && cap_pct=$(( cf * 100 / cfd ))
  ciclos=$(tr -dc '0-9' < "$ps/cycle_count" 2>/dev/null || true)
  [[ -z "$ciclos" ]] && ciclos=$(printf '%s' "$b" | campo cycle)  # Termux:API nuevo lo trae (Android 14+)
  if [[ -z "$bat" && -r /sys/class/power_supply/battery/capacity ]]; then
    bat=$(tr -dc '0-9' < /sys/class/power_supply/battery/capacity)
  fi
  hace_1h=$(date -d '-1 hour' '+%F %T' 2>/dev/null || echo 0)
  fallos=$(awk -v d="$hace_1h" '$0 >= d && /no se pudo subir|token rechazado/' "$LOG" 2>/dev/null | wc -l | tr -d ' ')
  reinicios=$(awk -v d="$hace_1h" '$0 >= d && /ffmpeg terminó/' "$LOG" 2>/dev/null | wc -l | tr -d ' ')
  local sin_fuente="" reaperturas=0 hace_1h_s
  [[ -f "$DIR/.sin_fuente" ]] && sin_fuente=$(( $(date +%s) - $(cat "$DIR/.sin_fuente") ))
  hace_1h_s=$(( $(date +%s) - 3600 ))
  [[ -f "$DIR/.reaperturas" ]] && reaperturas=$(awk -v d="$hace_1h_s" '$1 >= d' "$DIR/.reaperturas" | wc -l | tr -d ' ')

  local j="{"
  j+="\"version\":$(txt "$VERSION"),\"grabando\":$grab,\"cola\":$(num "$n"),\"cola_mb\":$(num "$mb"),"
  j+="\"libre_mb\":$(num "$libre"),\"total_mb\":$(num "$total"),"
  j+="\"mem_total_mb\":$(num "$(awk '/^MemTotal:/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null)"),"
  j+="\"mem_disp_mb\":$(num "$(awk '/^MemAvailable:/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null)"),"
  j+="\"carga\":$(num "$(cut -d' ' -f1 /proc/loadavg 2>/dev/null)"),\"nucleos\":$(num "$(nproc 2>/dev/null)"),"
  j+="\"cpu_audio\":$(num "$(cpu_audio)"),\"temp_cpu\":$(num "$(temperatura_cpu)"),"
  j+="\"bateria\":$(num "$bat"),\"estado_bateria\":$(txt "$est"),\"temperatura\":$(num "$temp"),"
  j+="\"salud_bateria\":$(txt "$salud"),\"enchufe\":$(txt "$enchufe"),\"corriente_ma\":$(num "$corriente"),"
  j+="\"capacidad_pct\":$(num "$cap_pct"),\"ciclos\":$(num "$ciclos"),"
  j+="\"caida_contexto\":$(txt "$(cat "$DIR/.caida_contexto" 2>/dev/null)"),"
  j+="\"wifi_dbm\":$(num "$wifi"),\"termux_api\":$con_api,\"api_error\":$(txt "$error_api"),"
  # Android no deja leer /proc/uptime, pero sí cuándo empezó un proceso propio (campo 22, centésimas desde que
  # encendió el teléfono): el de este awk, que acaba de nacer. Con esto se sabe si el teléfono se reinició.
  j+="\"uptime_s\":$(num "$(awk '{sub(/^.*\) /, ""); printf "%d", $20 / 100}' /proc/self/stat 2>/dev/null)"),"
  j+="\"sistema\":$(txt "$(getprop ro.build.version.incremental 2>/dev/null)"),"
  j+="\"motivo_encendido\":$(txt "$(getprop sys.boot.reason 2>/dev/null)"),"
  j+="\"arranques\":$(txt "$(arranques)"),"
  j+="\"estacion_s\":$(num "$(( $(date +%s) - $(cat "$DIR/.inicio" 2>/dev/null || date +%s) ))"),"
  j+="\"nivel_db\":$(num "$(cat "$DIR/.nivel" 2>/dev/null)"),\"fallos_1h\":$(num "$fallos"),\"reinicios_1h\":$(num "$reinicios"),"
  j+="\"sin_fuente_s\":$(num "$sin_fuente"),\"reaperturas_1h\":$(num "$reaperturas"),"
  local cg_t cg_c
  read -r cg_t cg_c < "$DIR/.cargador" 2>/dev/null
  j+="\"cargador\":$(txt "${cg_c:-}"),\"cargador_ts\":$(num "${cg_t:-}"),"
  local ult
  ult="$(tail -n 1 "$DIR/.caidas" 2>/dev/null)"
  j+="\"caidas_7d\":$(num "$(caidas_7d)"),"
  [[ -n "$ult" ]] && j+="\"ultima_caida_ts\":$(num "${ult%% *}"),\"ultima_caida_s\":$(num "$(( ${ult##* } - ${ult%% *} ))"),"
  local aso=""
  if [[ -s "$DIR/.ipwebcam.json" ]]; then aso="$(valor_ipwebcam "$(cat "$DIR/.ipwebcam.json")" audio_only)"; aso="${aso:-no-expone}"; fi
  j+="\"audio_solo\":$(txt "$aso"),\"video_ipw\":$(txt "$(valor_ipwebcam "$(cat "$DIR/.ipwebcam.json" 2>/dev/null)" video_size)"),"
  j+="\"horario\":$(txt "$INICIO-$FIN"),\"bitrate\":$(txt "$BITRATE"),\"bloque_s\":$(num "$BLOQUE_S"),"
  j+="\"conexion\":$(txt "$(cat "$DIR/.conexion" 2>/dev/null)"),\"operador\":$(txt "$operador"),\"red_movil\":$(txt "$red"),"
  j+="\"senal_dbm\":$(num "$senal"),\"senal_nivel\":$(num "$nivel_red"),"
  ubi=$(tail -n 1 "$DIR/.ubicaciones" 2>/dev/null)
  if [[ -n "$ubi" ]]; then
    read -r ut ulat ulon uacc <<< "$ubi"
    j+="\"lat\":$(num "$ulat"),\"lon\":$(num "$ulon"),\"precision_m\":$(num "${uacc%.*}"),\"ubicacion_s\":$(num "$(( $(date +%s) - ut ))"),"
  fi
  j+="\"fuente\":$(txt "$(cat "$DIR/.fuente_info" 2>/dev/null)")}"
  curl -fsS -m 20 -o /dev/null -X PUT -H "Authorization: Bearer $SUBIDA_TOKEN" -H "Content-Type: application/json" \
    --data "$j" "$AVES_URL/api/telefono" 2>/dev/null || true
}

subir() {
  local ultimo_reporte ultima_revision=0 ultima_ubicacion=0 ultimo_cargador=0 ahora intervalo viajando=0
  ultimo_reporte=$(( $(date +%s) - 540 ))  # primer reporte al minuto, cuando ya se sabe el formato del audio
  while true; do
    cargar_config
    ahora=$(date +%s)
    if (( ahora - ultima_revision >= 900 )); then
      ultima_revision=$ahora
      actualizar_ajustes
      revisar_conexion
      # cada 3 h (en casa no se mueve); en modo viaje cada 15 min (ver actualizar_ubicacion)
      if en_viaje; then intervalo=900; viajando=1
      else
        (( viajando )) && log "ubicación: 6 h sin moverme: vuelvo a leerla cada 3 h"
        intervalo=10800; viajando=0
      fi
      if (( ahora - ultima_ubicacion >= intervalo )); then
        ultima_ubicacion=$ahora
        ( actualizar_ubicacion ) &
      fi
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
      ( reportar ) &  # en paralelo: si Termux:API tarda, la subida de audio no espera
    fi
    if (( ahora - ultimo_cargador >= 60 )); then ultimo_cargador=$ahora; revisar_cargador; fi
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
    if S_IPW="$(ipwebcam_status)"; then
      echo "IP Webcam: responde · solo audio: $(valor_ipwebcam "$S_IPW" audio_only | sed 's/^on$/sí/; s/^off$/no/; s/^$/(no lo dice)/')" \
        "· video $(valor_ipwebcam "$S_IPW" video_size) · detección de movimiento: $(valor_ipwebcam "$S_IPW" motion_detect)"
      [[ -f "$DIR/.audio_solo_fallo" ]] && echo "   (el modo solo audio se probó y el audio no llegaba: se dejó apagado)"
    else
      fuente_responde && echo "IP Webcam: responde" || echo "IP Webcam: NO responde (ábrela y toca Iniciar servidor)"
    fi
    if [[ -s "$DIR/.caidas" || -f "$DIR/.sin_fuente" ]]; then
      N_CAIDAS="$(caidas_7d)"
      echo "--- IP Webcam se cerró $N_CAIDAS $( (( N_CAIDAS == 1 )) && echo vez || echo veces) en 7 días; las últimas:"
      tail -n 6 "$DIR/.caidas" 2>/dev/null | while read -r a b; do
        echo "   $(date -d "@$a" '+%d/%m %H:%M') → $(date -d "@$b" '+%H:%M') ($(( (b - a) / 60 )) min sin audio)"
      done
      [[ -f "$DIR/.sin_fuente" ]] && echo "   $(date -d "@$(cat "$DIR/.sin_fuente")" '+%d/%m %H:%M') → sigue cerrada"
      grep -E 'así estaba el teléfono' "$LOG" 2>/dev/null | tail -n 2 | sed 's/^/   /'
    fi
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
  abrir)
    # prueba de que la estación puede volver a abrir IP Webcam si Android la cierra
    # (para probarla de verdad: cierra IP Webcam primero, con «Detener» y saliendo de la app)
    fuente_responde && echo "(IP Webcam ya estaba abierta y respondiendo)"
    echo "Abriendo IP Webcam con su servidor encendido..."
    if abrir_ipwebcam 1; then
      echo "Listo: IP Webcam responde. Si Android la cierra, la estación la vuelve a abrir sola."
    else
      echo "No respondió. ¿Se abrió IP Webcam en la pantalla? ¿Corrió la macro en MacroDroid (su registro)?"
      echo "Mándale a Claude todo esto (las líneas de arriba y las de abajo)."
    fi
    echo "--- lo último sobre IP Webcam en el registro"
    grep -E 'IP Webcam' "$LOG" 2>/dev/null | tail -n 8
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
date +%s > "$DIR/.inicio"
rm -f "$DIR/.sin_api"  # de versiones anteriores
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
