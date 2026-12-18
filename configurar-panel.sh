#!/bin/bash
# Entrar con Google al panel privado de aves (https://aves.selvinmejia.com/panel/), como en PacketLens y selvinmejia.com.
# Una sola vez (o para cambiar el correo):
#
#   bash ~/Documents/Proyectos_SGMC/aves/configurar-panel.sh [correo@gmail.com]
#
# Guarda en Cloudflare, como secretos del Worker (no en el código ni en GitHub):
#   GOOGLE_CLIENT_ID   el ID de cliente de "Iniciar sesión con Google" (el mismo de las otras apps)
#   ADMIN_EMAIL        el o los correos que pueden entrar (separados por coma)
#   SESION_SECRETO     una clave al azar para firmar la sesión (se genera sola; las sesiones abiertas se cierran)
# En Google Cloud, ese cliente debe tener https://aves.selvinmejia.com en "Orígenes de JavaScript autorizados".
set -euo pipefail
cd "$(dirname "$0")/worker"
WRANGLER=(npx --yes wrangler)
CLIENTE_APPS="169022854883-bteq6a9mtet2tqrqdsi444cuhb36jlct.apps.googleusercontent.com"

say() { printf '\n\033[1;32m▸ %s\033[0m\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
die() { printf '\n\033[1;31m✗ %s\033[0m\n' "$*"; exit 1; }
command -v openssl >/dev/null || die "Necesitas openssl."

say "ID de cliente de Google"
read -r -p "  Enter para usar el de tus otras apps ($CLIENTE_APPS), o pega otro: " CLIENT_ID
CLIENT_ID="$(echo "${CLIENT_ID:-$CLIENTE_APPS}" | tr -d '[:space:]')"
[[ "$CLIENT_ID" == *.apps.googleusercontent.com ]] || die "Ese no parece un ID de cliente de Google (termina en .apps.googleusercontent.com)."

CORREO="${1:-}"
[[ -n "$CORREO" ]] || read -r -p "  Correo de Google que podrá entrar al panel (varios, separados por coma): " CORREO
CORREO="$(echo "$CORREO" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')"
[[ "$CORREO" == *@*.* ]] || die "Correo no válido."

say "Guardando secretos en el Worker de aves"
printf '%s' "$CLIENT_ID" | "${WRANGLER[@]}" secret put GOOGLE_CLIENT_ID >/dev/null && ok "GOOGLE_CLIENT_ID"
printf '%s' "$CORREO" | "${WRANGLER[@]}" secret put ADMIN_EMAIL >/dev/null && ok "ADMIN_EMAIL"
printf '%s' "$(openssl rand -hex 32)" | "${WRANGLER[@]}" secret put SESION_SECRETO >/dev/null && ok "SESION_SECRETO"

cat <<TXT

$(printf '\033[1;32m')Listo.$(printf '\033[0m')  Entra a https://aves.selvinmejia.com/panel/ con $CORREO
Desde ahora el panel, las invitaciones y el botón «Escuchar lo de hoy ahora» piden esa cuenta (ya no la clave).
TXT
