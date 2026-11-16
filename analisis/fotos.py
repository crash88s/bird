#!/usr/bin/env python3
"""Consigue una foto con licencia abierta para cada especie del diario (de iNaturalist).

Para cada especie confirmada que todavía no tenga foto en data/fotos.json:
  1. busca el taxón por nombre científico en la API de iNaturalist,
  2. elige la primera foto con licencia que permita reutilizarla con atribución
     (CC0, CC BY, CC BY-SA, CC BY-NC, CC BY-NC-SA); nunca "todos los derechos reservados",
  3. la baja, la reduce a 720 px y la guarda en data/fotos/<especie>.jpg con su crédito.

Uso:  python analisis/fotos.py            (lo corre GitHub Actions cada noche)
      python analisis/fotos.py --reintentar  (vuelve a buscar las que antes no tenían foto)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DIAS = RAIZ / "data" / "dias"
FOTOS = RAIZ / "data" / "fotos"
INDICE = RAIZ / "data" / "fotos.json"
API = os.environ.get("INAT_API", "https://api.inaturalist.org/v1")
AGENTE = "estacion-aves/1.0 (diario de aves; https://aves.selvinmejia.com)"
LICENCIAS = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA", "cc-by-nc": "CC BY-NC", "cc-by-nc-sa": "CC BY-NC-SA"}


def slug(cientifico: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", cientifico.lower()).strip("-")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def obtener(url: str, intentos: int = 3) -> bytes:
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception:
            if i == intentos - 1:
                raise
            time.sleep(2 + 3 * i)
    raise RuntimeError("inalcanzable")


def url_tamano(foto: dict, tamano: str = "medium") -> str | None:
    if foto.get(f"{tamano}_url"):
        return foto[f"{tamano}_url"]
    base = foto.get("url") or ""
    return re.sub(r"/square\.", f"/{tamano}.", base) if "/square." in base else None


def elegir_foto(taxon: dict) -> dict | None:
    candidatas = []
    if taxon.get("default_photo"):
        candidatas.append(taxon["default_photo"])
    candidatas += [tp.get("photo") or {} for tp in taxon.get("taxon_photos") or []]
    for foto in candidatas:
        if (foto.get("license_code") or "").lower() in LICENCIAS and url_tamano(foto) and not foto.get("flags"):
            return foto
    return None


def buscar_taxon(cientifico: str) -> dict | None:
    q = urllib.parse.urlencode({"q": cientifico, "rank": "species", "is_active": "true", "per_page": 10, "locale": "es"})
    datos = json.loads(obtener(f"{API}/taxa?{q}"))
    exacto = [t for t in datos.get("results", []) if t.get("name", "").lower() == cientifico.lower()]
    if not exacto:
        return None
    taxon = exacto[0]
    if not elegir_foto(taxon):  # la foto principal no sirve: mirar todas las del taxón
        time.sleep(1)
        detalle = json.loads(obtener(f"{API}/taxa/{taxon['id']}?locale=es"))
        if detalle.get("results"):
            taxon = detalle["results"][0]
    return taxon


def guardar_jpg(contenido: bytes, destino: Path, ancho: int = 720):
    from PIL import Image

    img = Image.open(io.BytesIO(contenido)).convert("RGB")
    if img.width > ancho:
        img = img.resize((ancho, round(img.height * ancho / img.width)), Image.LANCZOS)
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, "JPEG", quality=82, optimize=True, progressive=True)
    return img.width, img.height


def especies_del_diario() -> list[str]:
    vistas = []
    for p in sorted(DIAS.glob("*.json")):
        dia = json.loads(p.read_text(encoding="utf-8"))
        for cientifico in dia.get("especies", {}):
            if cientifico not in vistas:
                vistas.append(cientifico)
    return vistas


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reintentar", action="store_true", help="volver a buscar las que no tenían foto")
    ap.add_argument("especies", nargs="*", help="nombres científicos (por defecto: todas las del diario)")
    args = ap.parse_args(argv)

    indice = json.loads(INDICE.read_text(encoding="utf-8")) if INDICE.is_file() else {}
    especies = args.especies or especies_del_diario()
    nuevas = 0
    for cientifico in especies:
        actual = indice.get(cientifico)
        if actual and actual.get("archivo"):
            continue
        if actual and not args.reintentar and (date.today() - date.fromisoformat(actual["buscada"])).days < 30:
            continue  # sin foto: se vuelve a buscar cada 30 días
        try:
            taxon = buscar_taxon(cientifico)
            foto = elegir_foto(taxon) if taxon else None
            if not foto:
                log(f"  sin foto con licencia abierta: {cientifico}")
                indice[cientifico] = {"archivo": None, "buscada": date.today().isoformat()}
                continue
            s = slug(cientifico)
            ancho, alto = guardar_jpg(obtener(url_tamano(foto, "medium")), FOTOS / f"{s}.jpg")
            licencia = LICENCIAS[foto["license_code"].lower()]
            indice[cientifico] = {
                "archivo": f"fotos/{s}.jpg",
                "ancho": ancho,
                "alto": alto,
                "autor": re.sub(r"^\(c\)\s*", "", (foto.get("attribution") or "").split(",")[0]).strip() or "iNaturalist",
                "atribucion": foto.get("attribution") or "",
                "licencia": licencia,
                "fuente": f"https://www.inaturalist.org/photos/{foto['id']}" if foto.get("id") else "https://www.inaturalist.org",
                "taxon": f"https://www.inaturalist.org/taxa/{taxon['id']}",
                "nombre_inat": taxon.get("preferred_common_name"),
            }
            nuevas += 1
            log(f"  foto: {cientifico} ({licencia}, {indice[cientifico]['autor']})")
        except Exception as e:  # sin internet o API caída: se intenta otra noche
            log(f"  ! no pude conseguir la foto de {cientifico}: {e}")
        time.sleep(1.1)  # iNaturalist pide no más de ~1 consulta por segundo

    INDICE.write_text(json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    log(f"Fotos nuevas: {nuevas} · total con foto: {sum(1 for v in indice.values() if v.get('archivo'))}")


if __name__ == "__main__":
    main()
