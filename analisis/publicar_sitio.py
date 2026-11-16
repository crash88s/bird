#!/usr/bin/env python3
"""Publica la carpeta site/ en R2 a través del Worker: sube solo lo que cambió y retira lo que ya no existe.

  AVES_URL=https://aves.selvinmejia.com AVES_ADMIN_TOKEN=... python analisis/publicar_sitio.py
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AGENTE = "estacion-aves/1.0"
OMITIR = {"clips"}  # clips de prueba locales: en producción viven en R2 aparte


def pedir(url: str, token: str, metodo: str = "GET", datos: bytes | None = None, intentos: int = 6):
    """Una petición al Worker, con reintentos ante cortes de red (p. ej. "Connection reset by peer")."""
    cab = {"Authorization": f"Bearer {token}", "User-Agent": AGENTE}
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, data=datos, method=metodo, headers=cab)
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if (e.code < 500 and e.code != 429) or i == intentos - 1:
                raise
        except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as e:
            if i == intentos - 1:
                raise
            print(f"  (reintento {i + 1}: {e.__class__.__name__})", flush=True)
        time.sleep(2 ** i)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sitio", type=Path, default=RAIZ / "site")
    ap.add_argument("--simular", action="store_true", help="solo mostrar qué cambiaría")
    args = ap.parse_args(argv)
    url, token = os.environ.get("AVES_URL", "").rstrip("/"), os.environ.get("AVES_ADMIN_TOKEN")
    if not url or not token:
        sys.exit("Faltan AVES_URL y AVES_ADMIN_TOKEN")

    locales = {}
    for p in sorted(args.sitio.rglob("*")):
        if p.is_file() and p.relative_to(args.sitio).parts[0] not in OMITIR:
            locales[p.relative_to(args.sitio).as_posix()] = p
    remotos = json.loads(pedir(f"{url}/api/admin/sitio", token))["archivos"]

    subir = [r for r, p in locales.items() if remotos.get(r) != hashlib.md5(p.read_bytes()).hexdigest()]
    retirar = [r for r in remotos if r not in locales]
    # primero lo que enlazan las páginas, al final las páginas (nunca una página apuntando a algo que falta)
    # actualizado.json va al final: el botón "Escuchar lo de hoy ahora" da por terminado cuando lo ve
    subir.sort(key=lambda r: (r == "datos/actualizado.json", r.endswith(".html") or r.endswith(".xml"),
                              r == "index.html", r))
    print(f"{len(locales)} archivos · {len(subir)} por subir · {len(retirar)} por retirar")
    if args.simular:
        for r in subir:
            print("  +", r)
        for r in retirar:
            print("  -", r)
        return
    for r in subir:
        pedir(f"{url}/api/admin/sitio/{urllib.parse.quote(r)}", token, "PUT", locales[r].read_bytes())
    for r in retirar:
        pedir(f"{url}/api/admin/sitio/{urllib.parse.quote(r)}", token, "DELETE")
    print("Sitio publicado.")


if __name__ == "__main__":
    main()
