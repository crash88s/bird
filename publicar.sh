#!/bin/bash
# Publica la estación de aves desde la Terminal de tu Mac:
#
#   bash ~/Documents/Proyectos_SGMC/aves/publicar.sh
#
# Usa tu sesión de Cloudflare en wrangler (la misma de amigo-secreto) y gh para GitHub.
#   1. Genera los tokens de la estación (quedan en .tokens, fuera de git).
#   2. Cloudflare: bucket R2 "aves-estacion", Worker en aves.selvinmejia.com y sus secretos.
#   3. Publica la primera versión del sitio.
#   4. GitHub: repo privado "bird", secreto AVES_ADMIN_TOKEN y push. Desde ahí, cada noche
#      GitHub Actions procesa el audio y publica el diario (sin token de Cloudflare).
#
# Se puede volver a correr cuando cambie el Worker: lo que ya existe se respeta.
#
#   bash ~/Documents/Proyectos_SGMC/aves/publicar.sh --rotar   genera tokens nuevos (luego en el teléfono:
#                                               ~/aves/estacion.sh token)
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
REPO_NOMBRE="${REPO_NOMBRE:-bird}"
SITIO="https://aves.selvinmejia.com"

say() { printf '\n\033[1;32m▸ %s\033[0m\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
die() { printf '\n\033[1;31m✗ %s\033[0m\n' "$*"; exit 1; }

command -v node >/dev/null || die "Necesitas Node.js 20 o más nuevo (brew install node)."
command -v git >/dev/null || die "Necesitas git (xcode-select --install)."
command -v openssl >/dev/null || die "Necesitas openssl."
command -v python3 >/dev/null || die "Necesitas python3 (xcode-select --install)."

# ---------------------------------------------------------------- tokens
say "Tokens de la estación"
ROTAR=0
[[ "${1:-}" == "--rotar" ]] && ROTAR=1
if [[ ! -f .tokens || "$ROTAR" == 1 ]]; then
  umask 077
  printf 'SUBIDA_TOKEN=%s\nADMIN_TOKEN=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > .tokens
  umask 022
if [[ "$ROTAR" == 1 ]]; then ok "tokens NUEVOS en .tokens (los anteriores dejan de servir)"; else ok "generados en .tokens"; fi
else
  ok "ya existían (.tokens)"
fi
# shellcheck disable=SC1091
source .tokens
if [[ -z "${ACTUALIZAR_CLAVE:-}" ]]; then  # clave del botón "Escuchar lo de hoy ahora" del sitio
  ACTUALIZAR_CLAVE="$(openssl rand -base64 12 | tr -dc 'A-Za-z0-9' | cut -c1-10)"
  printf 'ACTUALIZAR_CLAVE=%s\n' "$ACTUALIZAR_CLAVE" >> .tokens
  ok "clave nueva para el botón del sitio"
fi

# ---------------------------------------------------------------- Cloudflare
say "Cloudflare (wrangler)"
cd worker
npm install --silent --no-fund --no-audit
if ! npx wrangler whoami 2>/dev/null | grep -qi "associated with the email\|logged in"; then
  npx wrangler login
fi
if npx wrangler r2 bucket info aves-estacion >/dev/null 2>&1; then
  ok "bucket aves-estacion (ya existía)"
elif SALIDA="$(npx wrangler r2 bucket create aves-estacion 2>&1)"; then
  ok "bucket aves-estacion creado"
else
  printf '%s\n' "$SALIDA" | grep -v '^\s*$' | tail -n 12
  if printf '%s' "$SALIDA" | grep -qiE "enable R2|10042|purchase|subscription"; then
    open "https://dash.cloudflare.com/?to=/:account/r2/overview" 2>/dev/null || true
    die "R2 no está activado en tu cuenta. En el panel de Cloudflare → R2 Object Storage, actívalo (plan gratis: 10 GB) y vuelve a correr este script."
  fi
  die "No pude crear el bucket aves-estacion (arriba está el error de Cloudflare)."
fi
if npx wrangler r2 bucket lifecycle list aves-estacion 2>/dev/null | grep -q borrar-crudo; then
  ok "regla de limpieza (ya existía)"
elif npx wrangler r2 bucket lifecycle add aves-estacion borrar-crudo crudo/ --expire-days 14 --force >/dev/null 2>&1; then
  ok "regla: el audio crudo olvidado se borra a los 14 días"
else
  echo "  (no pude poner la regla de limpieza automática; no es grave, el audio se borra cada noche)"
fi
# Base de datos D1 del panel privado (/panel/): visitas y clics anónimos. Plan gratis: 5 GB.
if grep -q '"d1_databases"' wrangler.jsonc; then
  ok "base de datos del panel (ya existía)"
else
  hay_d1() { npx wrangler d1 list --json 2>/dev/null | python3 -c 'import json,sys
try: d=json.load(sys.stdin)
except Exception: sys.exit(1)
sys.exit(0 if any(x.get("name")=="aves-panel" for x in d) else 1)'; }
  if ! hay_d1; then
    SALIDA="$(npx wrangler d1 create aves-panel --binding DB --update-config </dev/null 2>&1)" || {
      printf '%s\n' "$SALIDA" | tail -n 8
      die "No pude crear la base de datos D1 del panel (arriba está el error de Cloudflare)."
    }
  fi
  if ! grep -q '"d1_databases"' wrangler.jsonc; then
    # wrangler viejo (o la base ya existía): se agrega a wrangler.jsonc a mano
    D1_ID="$(npx wrangler d1 list --json 2>/dev/null | python3 -c 'import json,sys
try: print(next((x.get("uuid") or x.get("database_id") for x in json.load(sys.stdin) if x.get("name")=="aves-panel"), ""))
except Exception: print("")')"
    [[ -n "$D1_ID" ]] || die "No encontré el id de la base aves-panel."
    python3 - "$D1_ID" <<'PY'
import sys
p = "wrangler.jsonc"
s = open(p, encoding="utf-8").read()
linea = '  "d1_databases": [{ "binding": "DB", "database_name": "aves-panel", "database_id": "%s" }],\n' % sys.argv[1]
s = s.replace('  "vars":', linea + '  "vars":', 1)
open(p, "w", encoding="utf-8").write(s)
PY
  fi
  grep -q '"d1_databases"' wrangler.jsonc || die "No pude conectar la base aves-panel al Worker (wrangler.jsonc)."
  ok "base de datos del panel creada (aves-panel)"
fi
npx wrangler deploy
printf '%s' "$SUBIDA_TOKEN" | npx wrangler secret put SUBIDA_TOKEN >/dev/null
printf '%s' "$ADMIN_TOKEN" | npx wrangler secret put ADMIN_TOKEN >/dev/null
printf '%s' "$ACTUALIZAR_CLAVE" | npx wrangler secret put ACTUALIZAR_CLAVE >/dev/null
ok "secretos SUBIDA_TOKEN, ADMIN_TOKEN y ACTUALIZAR_CLAVE"

# Token de GitHub para el botón: solo puede correr el workflow del repo bird (Actions: read/write).
if [[ "${NUEVO_TOKEN_GITHUB:-0}" == 1 ]] || ! npx wrangler secret list 2>/dev/null | grep -q '"GITHUB_TOKEN"'; then
  cat <<'TXT'

  El botón del sitio necesita un token de GitHub que SOLO pueda correr el workflow del repo "bird".
  Se abre la página para crearlo:
    Token name: aves-boton   ·   Expiration: la más larga que deje
    Repository access: Only select repositories → bird
    Permissions → Repository permissions → Actions: Read and write
    Generate token → copia el token (empieza con github_pat_)
TXT
  open "https://github.com/settings/personal-access-tokens/new" 2>/dev/null || true
  read -r -s -p "  Pega el token aquí (no se verá; Enter vacío para saltar el botón): " GH_BOTON
  echo
  if [[ -n "$GH_BOTON" ]]; then
    CODIGO="$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $GH_BOTON" \
      -H "Accept: application/vnd.github+json" "https://api.github.com/repos/crash88s/bird/actions/workflows")"
    [[ "$CODIGO" == 200 ]] || die "GitHub no aceptó ese token para el repo bird (código $CODIGO). Revisa el acceso al repo y el permiso Actions."
    printf '%s' "$GH_BOTON" | npx wrangler secret put GITHUB_TOKEN >/dev/null
    unset GH_BOTON
    ok "token del botón guardado en el Worker (no queda en tu Mac)"
  else
    echo "  (sin token: el botón del sitio no funcionará hasta correr esto con NUEVO_TOKEN_GITHUB=1)"
  fi
else
  ok "token del botón (ya estaba; para cambiarlo: NUEVO_TOKEN_GITHUB=1 bash publicar.sh)"
fi
cd "$DIR"

# ---------------------------------------------------------------- GitHub
say "GitHub"
GH="$(command -v gh || true)"
if [[ -z "$GH" ]]; then
  if command -v brew >/dev/null; then
    brew install gh
    GH="$(command -v gh)"
  else
    mkdir -p .herramientas
    URL=$(curl -fsSL https://api.github.com/repos/cli/cli/releases/latest |
      grep -o '"browser_download_url": *"[^"]*macOS_universal.zip"' | head -1 | cut -d'"' -f4)
    [[ -n "$URL" ]] || die "No encontré la descarga de gh para macOS."
    curl -fsSL -o .herramientas/gh.zip "$URL" && (cd .herramientas && unzip -oq gh.zip)
    GH="$(find "$DIR/.herramientas" -type f -path '*/bin/gh' | head -1)"
  fi
fi
if ! "$GH" auth status -h github.com >/dev/null 2>&1; then
  echo "  Se abrirá el navegador para autorizar a gh en tu cuenta de GitHub."
  "$GH" auth login -h github.com --git-protocol https --web --scopes workflow
fi
"$GH" auth status -h github.com 2>&1 | grep -q "'workflow'" || "$GH" auth refresh -h github.com -s workflow
"$GH" auth setup-git -h github.com >/dev/null
USUARIO="$("$GH" api user --jq .login)"
REPO="$USUARIO/$REPO_NOMBRE"
ok "sesión: $USUARIO"

[[ -d .git ]] || git init -q -b main
git config user.name >/dev/null || git config user.name "$("$GH" api user --jq '.name // .login')"
git config user.email >/dev/null || git config user.email "$("$GH" api user --jq '"\(.id)+\(.login)@users.noreply.github.com"')"
git add -A
MENSAJE_USUARIO="${MENSAJE:-}"
if [[ -n "$MENSAJE_USUARIO" ]]; then MENSAJE="$MENSAJE_USUARIO"
elif git rev-parse -q --verify HEAD >/dev/null; then MENSAJE="Actualización de la estación ($(date +%F))"
else MENSAJE="Estación de aves: teléfono, Worker, BirdNET, fotos y sitio"; fi
git diff --cached --quiet || git commit -qm "$MENSAJE"
ok "commit $(git log -1 --format='%h')"

if ! "$GH" repo view "$REPO" >/dev/null 2>&1; then
  "$GH" repo create "$REPO_NOMBRE" --public --description "Estación de aves con BirdNET · $SITIO" >/dev/null
  ok "repo creado: https://github.com/$REPO"
fi
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$REPO.git"
printf '%s' "$ADMIN_TOKEN" | "$GH" secret set AVES_ADMIN_TOKEN -R "$REPO"
ok "secreto AVES_ADMIN_TOKEN en GitHub"
# GitHub Actions también hace commits (el diario de cada noche): traerlos antes de subir
git ls-remote --exit-code origin main >/dev/null 2>&1 && git pull -q --rebase --autostash origin main
git push -q -u origin main
ok "código en https://github.com/$REPO"
# Bitácora de selvinmejia.com, en cada publicación (no detiene nada si falla). Usa MENSAJE="…" si se dio.
AVISAR="$HOME/Documents/Proyectos_SGMC/selvinmejia/avisar.sh"
[[ -f "$AVISAR" ]] && { bash "$AVISAR" aves "${MENSAJE_USUARIO:-}" || true; }

# ---------------------------------------------------------------- sitio
say "Publicación del sitio (con el diario al día desde GitHub)"
python3 analisis/sitio.py
# El Worker nuevo (con sus secretos) tarda unos segundos en llegar a todos los servidores de Cloudflare:
# se espera a que acepte el token antes de publicar.
printf '  Esperando a que %s acepte el token' "$SITIO"
LISTO=0
for _ in $(seq 1 36); do
  CODIGO="$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $ADMIN_TOKEN" "$SITIO/api/admin/sitio" || true)"
  if [[ "$CODIGO" == 200 ]]; then LISTO=1; break; fi
  printf '.'; sleep 5
done
echo
[[ "$LISTO" == 1 ]] || die "El Worker no acepta el token después de 3 minutos (último código: $CODIGO). Vuelve a correr el script; si sigue igual, pégame este mensaje."
AVES_URL="$SITIO" AVES_ADMIN_TOKEN="$ADMIN_TOKEN" python3 analisis/publicar_sitio.py \
  || die "No pude publicar el sitio. Si el dominio es nuevo, espera un par de minutos y vuelve a correr este script."

if [[ "$ROTAR" == 1 ]]; then
  cat <<TXT

$(printf '\033[1;32m')Tokens cambiados.$(printf '\033[0m') El teléfono dejará de subir audio hasta que le pongas el nuevo.
En Termux:   ~/aves/estacion.sh token     y pega este (sin compartirlo en ningún chat):

  $SUBIDA_TOKEN

Luego:       ~/aves/estacion.sh reiniciar
TXT
  exit 0
fi

cat <<TXT

$(printf '\033[1;32m')Listo.$(printf '\033[0m')  $SITIO

Panel privado: $SITIO/panel/ (se entra con Google; configúralo con: bash configurar-panel.sh).
Clave de respaldo, solo mientras Google no esté configurado:

  $ACTUALIZAR_CLAVE

Ahora el teléfono. En Termux:

  curl -fsSLo instalar.sh $SITIO/telefono/instalar.sh && bash instalar.sh

Cuando pida el token de subida, pega este:

  $SUBIDA_TOKEN

(Está en ~/Documents/Proyectos_SGMC/aves/.tokens; no se sube a GitHub.)
TXT
