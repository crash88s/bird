#!/usr/bin/env bash
# Estaciones invitadas: otras personas suman su teléfono al diario desde el navegador (aves.selvinmejia.com/sumate/).
#
#   bash invitar.sh "Casa de Ana"      crea una invitación y muestra el enlace para mandárselo (WhatsApp, correo…)
#   bash invitar.sh lista              las estaciones invitadas y cómo van
#   bash invitar.sh baja <id>          la da de baja: su enlace deja de servir (lo ya escuchado queda en el diario)
#   bash invitar.sh clave <id>         enlace nuevo para esa estación (el anterior deja de servir), p. ej. si lo perdió
#
# El enlace es personal: quien lo tenga puede subir audio como esa estación. Usa ADMIN_TOKEN de .tokens.
set -euo pipefail
cd "$(dirname "$0")"
URL="${AVES_URL:-https://aves.selvinmejia.com}"
[[ -f .tokens ]] || { echo "Falta .tokens (lo crea publicar.sh)"; exit 1; }
ADMIN_TOKEN="$(grep '^ADMIN_TOKEN=' .tokens | cut -d= -f2)"
pedir() { curl -fsS -H "authorization: Bearer $ADMIN_TOKEN" -H "content-type: application/json" "$@"; }

mostrar_enlace() {
  python3 -c '
import json, sys
d = json.load(sys.stdin)
nombre, ident, enlace = d["nombre"], d["id"], d["enlace"]
print(f"\n  Estación «{nombre}» (id {ident})\n")
print("  Mándale este enlace y que lo abra en el teléfono que va a escuchar:\n")
print("  " + enlace + "\n")
print("  Es personal: quien lo tenga puede subir audio como esta estación.")'
}

case "${1:-}" in
  ""|-h|--help) sed -n 2,9p "$0" | sed 's/^# \{0,1\}//' ;;
  lista)
    pedir "$URL/api/estado" | python3 -c '
import json, sys
inv = json.load(sys.stdin).get("invitadas") or []
if not inv: print("No hay estaciones invitadas activas.")
for x in inv:
    m, ident, nombre, hoy, bat = x.get("minutos"), x["id"], x["nombre"], x.get("subidos_hoy", 0), x.get("bateria")
    print(f"  {ident}  «{nombre}»  ·  " + ("sin audio todavía" if m is None else f"último audio hace {m} min")
          + f"  ·  {hoy} bloques hoy" + (f"  ·  batería {bat}%" if bat is not None else ""))'
    pedir "$URL/api/admin/estaciones" | python3 -c '
import json, sys
bajas = [x for x in json.load(sys.stdin)["estaciones"] if not x["activa"]]
for x in bajas:
    ident, nombre, baja = x["id"], x["nombre"], (x.get("baja") or "")[:10]
    print(f"  {ident}  «{nombre}»  ·  dada de baja el {baja}")' ;;
  baja)
    [[ -n "${2:-}" ]] || { echo "Uso: bash invitar.sh baja <id>"; exit 1; }
    pedir -X DELETE "$URL/api/admin/estaciones/$2" >/dev/null && echo "Estación $2 dada de baja: su enlace ya no sirve." ;;
  clave)
    [[ -n "${2:-}" ]] || { echo "Uso: bash invitar.sh clave <id>"; exit 1; }
    pedir -X POST "$URL/api/admin/estaciones/$2/clave" | mostrar_enlace ;;
  *)
    nombre="$*"
    pedir -X POST "$URL/api/admin/estaciones" -d "$(python3 -c 'import json,sys; print(json.dumps({"nombre": sys.argv[1]}))' "$nombre")" | mostrar_enlace ;;
esac
