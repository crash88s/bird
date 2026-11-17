#!/usr/bin/env python3
"""Consigue foto y canto de referencia, con licencia abierta, para cada especie del diario (de iNaturalist).

Para cada especie confirmada que todavía no tenga foto en data/fotos.json:
  1. busca el taxón por nombre científico en la API de iNaturalist,
  2. elige una foto con licencia que permita reutilizarla con atribución (CC0, CC BY, CC BY-SA,
     CC BY-NC, CC BY-NC-SA; nunca "todos los derechos reservados"). Prefiere un MACHO: entre las
     observaciones más votadas marcadas "Sexo: macho" (en muchas aves la hembra es de otro color:
     la piranga roja hembra es amarilla). Si no hay, usa la foto principal del taxón,
  3. la baja, la reduce a 720 px y la guarda en data/fotos/<especie>.jpg con su crédito.
  4. busca también una grabación de su canto en observaciones de iNaturalist (grado de investigación,
     licencia CC), la recorta a 20 s y la guarda en data/sonidos/<especie>.mp3 con su crédito.

Uso:  python analisis/fotos.py            (lo corre GitHub Actions cada noche)
      python analisis/fotos.py --reintentar  (vuelve a buscar las que antes no tenían foto)
      python analisis/fotos.py --rehacer "Piranga rubra"   (vuelve a elegir la foto de esa especie)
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
SONIDOS = RAIZ / "data" / "sonidos"
INDICE_SONIDOS = RAIZ / "data" / "sonidos.json"
MAX_DESCARGA = 40 * 1024 * 1024
API = os.environ.get("INAT_API", "https://api.inaturalist.org/v1")
AGENTE = "estacion-aves/1.0 (diario de aves; https://aves.selvinmejia.com)"
LICENCIAS = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA", "cc-by-nc": "CC BY-NC", "cc-by-nc-sa": "CC BY-NC-SA"}
# anotaciones de iNaturalist: término 9 = "Sexo", valor 11 = "Macho"
SEXO, MACHO = 9, 11
CRITERIO = 2  # 2 = se prefiere la foto de un macho; las fotos elegidas con un criterio anterior se vuelven a elegir
REHACER_POR_NOCHE = 20


def slug(cientifico: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", cientifico.lower()).strip("-")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def obtener(url: str, intentos: int = 3, maximo: int = MAX_DESCARGA) -> bytes:
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                datos = r.read(maximo + 1)
                if len(datos) > maximo:
                    raise ValueError("archivo demasiado grande")
                return datos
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


def foto_de_macho(taxon_id: int) -> dict | None:
    """Foto con licencia abierta de un macho, entre las observaciones más votadas (grado de investigación)."""
    q = urllib.parse.urlencode({
        "taxon_id": taxon_id, "photos": "true", "quality_grade": "research", "order_by": "votes",
        "term_id": SEXO, "term_value_id": MACHO, "photo_license": ",".join(LICENCIAS), "per_page": 10,
    })
    datos = json.loads(obtener(f"{API}/observations?{q}"))
    for obs in datos.get("results", []):
        for foto in obs.get("photos") or []:
            if (foto.get("license_code") or "").lower() in LICENCIAS and url_tamano(foto) and not foto.get("flags"):
                return foto
    return None


def autor_de(foto: dict) -> str:
    """El nombre del autor para el crédito ("(c) Ana López, algunos derechos…" → "Ana López")."""
    nombre = (foto.get("attribution_name") or "").strip()
    if not nombre:
        nombre = re.sub(r"^\(c\)\s*", "", (foto.get("attribution") or "").split(",")[0]).strip()
    if not nombre or nombre.lower().startswith("no rights reserved"):  # CC0 sin nombre
        return "iNaturalist"
    return nombre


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
    img.save(destino, "JPEG", quality=82, optimize=True)  # sin "progressive": se pinta de una vez, sin pasadas
    return img.width, img.height


def vista_previa(ruta: Path) -> dict:
    """Color promedio y una miniatura difuminada (data URI de ~1 KB) para mostrar mientras carga la foto."""
    import base64
    from PIL import Image, ImageFilter

    img = Image.open(ruta).convert("RGB")
    r, g, b = img.resize((1, 1), Image.BOX).getpixel((0, 0))
    mini = img.resize((24, max(1, round(24 * img.height / img.width))), Image.BOX).filter(ImageFilter.GaussianBlur(1))
    buf = io.BytesIO()
    mini.save(buf, "JPEG", quality=45)
    return {"color": f"#{r:02x}{g:02x}{b:02x}", "lqip": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}


def buscar_sonido(taxon_id: int) -> tuple[dict, dict] | None:
    """Primera grabación con licencia abierta entre las observaciones más votadas del taxón."""
    q = urllib.parse.urlencode({
        "taxon_id": taxon_id, "sounds": "true", "quality_grade": "research", "order_by": "votes",
        "sound_license": ",".join(LICENCIAS), "per_page": 15,
    })
    datos = json.loads(obtener(f"{API}/observations?{q}"))
    for obs in datos.get("results", []):
        for snd in obs.get("sounds") or []:
            lic = (snd.get("license_code") or "").lower()
            if lic in LICENCIAS and snd.get("file_url") and not snd.get("flags"):
                return snd, obs
    return None


def guardar_mp3(contenido: bytes, destino: Path, segundos: int = 20) -> float:
    """Recorta a `segundos`, normaliza el volumen y guarda en mp3. Devuelve la duración."""
    import subprocess
    import tempfile

    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".audio") as tmp:
        tmp.write(contenido)
        tmp.flush()
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", tmp.name, "-t", str(segundos),
                        "-vn", "-ac", "1", "-ar", "44100",
                        "-af", "highpass=f=150,loudnorm=I=-18:TP=-2,afade=t=in:d=0.15",
                        "-c:a", "libmp3lame", "-b:a", "112k", str(destino)], check=True)
    salida = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                             str(destino)], capture_output=True, text=True)
    return round(float(salida.stdout.strip() or 0), 1)


def sonidos(especies: list[str], fotos: dict, reintentar: bool):
    indice = json.loads(INDICE_SONIDOS.read_text(encoding="utf-8")) if INDICE_SONIDOS.is_file() else {}
    nuevos = 0
    for cientifico in especies:
        actual = indice.get(cientifico)
        if actual and actual.get("archivo"):
            continue
        if actual and not reintentar and (date.today() - date.fromisoformat(actual["buscado"])).days < 30:
            continue
        try:
            tid = (fotos.get(cientifico) or {}).get("taxon_id")
            if not tid and (fotos.get(cientifico) or {}).get("taxon"):
                tid = int(fotos[cientifico]["taxon"].rstrip("/").rsplit("/", 1)[-1])
            if not tid:
                taxon = buscar_taxon(cientifico)
                tid = taxon and taxon["id"]
            hallado = buscar_sonido(tid) if tid else None
            if not hallado:
                log(f"  sin canto con licencia abierta: {cientifico}")
                indice[cientifico] = {"archivo": None, "buscado": date.today().isoformat()}
                continue
            snd, obs = hallado
            url = snd["file_url"]
            if url.startswith("/"):
                url = "https://www.inaturalist.org" + url
            s = slug(cientifico)
            dur = guardar_mp3(obtener(url), SONIDOS / f"{s}.mp3")
            licencia = LICENCIAS[snd["license_code"].lower()]
            autor = re.sub(r"^\(c\)\s*", "", (snd.get("attribution") or "").split(",")[0]).strip()
            indice[cientifico] = {
                "archivo": f"sonidos/{s}.mp3",
                "duracion": dur,
                "autor": autor or (obs.get("user") or {}).get("login") or "iNaturalist",
                "licencia": licencia,
                "fuente": f"https://www.inaturalist.org/observations/{obs['id']}",
                "lugar": (obs.get("place_guess") or "")[:80],
            }
            nuevos += 1
            log(f"  canto: {cientifico} ({licencia}, {indice[cientifico]['autor']}, {dur} s)")
        except Exception as e:  # sin internet, API caída o archivo raro: se intenta otra noche
            log(f"  ! no pude conseguir el canto de {cientifico}: {e}")
        time.sleep(1.1)
    INDICE_SONIDOS.write_text(json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    log(f"Cantos nuevos: {nuevos} · total con canto: {sum(1 for v in indice.values() if v.get('archivo'))}")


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
    ap.add_argument("--rehacer", nargs="+", default=[], metavar="ESPECIE",
                    help="volver a elegir la foto de estas especies (nombre científico)")
    ap.add_argument("especies", nargs="*", help="nombres científicos (por defecto: todas las del diario)")
    args = ap.parse_args(argv)

    indice = json.loads(INDICE.read_text(encoding="utf-8")) if INDICE.is_file() else {}
    especies = args.especies or especies_del_diario()
    for v in indice.values():  # fotos que ya estaban: agregarles la vista previa
        if v.get("archivo") and "lqip" not in v and (RAIZ / "data" / v["archivo"]).is_file():
            v.update(vista_previa(RAIZ / "data" / v["archivo"]))
    for v in indice.values():  # créditos de fotos CC0 sin nombre ("no rights reserved")
        if v.get("autor", "").lower().startswith("no rights reserved"):
            v["autor"] = "iNaturalist"
    especies = list(dict.fromkeys(especies + args.rehacer))
    nuevas = 0
    por_rehacer = REHACER_POR_NOCHE
    for cientifico in especies:
        actual = indice.get(cientifico)
        rehacer = cientifico in args.rehacer
        if actual and actual.get("archivo") and not rehacer:
            if actual.get("criterio", 1) >= CRITERIO or por_rehacer <= 0:
                continue
            por_rehacer -= 1  # elegida con un criterio anterior: se vuelve a elegir (pocas por noche)
            rehacer = True
        if (actual and not actual.get("archivo") and not args.reintentar and not rehacer
                and (date.today() - date.fromisoformat(actual["buscada"])).days < 30):
            continue  # sin foto: se vuelve a buscar cada 30 días
        try:
            taxon = buscar_taxon(cientifico)
            foto = None
            if taxon:
                try:
                    time.sleep(1.1)
                    foto = foto_de_macho(taxon["id"])
                except Exception as e:
                    log(f"  (sin foto de macho para {cientifico}: {e})")
                    if actual and actual.get("archivo"):
                        continue  # al rehacer: mejor intentarlo otra noche que quedarse sin saber
                foto = foto or elegir_foto(taxon)
            if not foto:
                if actual and actual.get("archivo"):  # al rehacer, mejor quedarse con la que había
                    actual["criterio"] = CRITERIO
                    continue
                log(f"  sin foto con licencia abierta: {cientifico}")
                indice[cientifico] = {"archivo": None, "buscada": date.today().isoformat()}
                continue
            if actual and actual.get("archivo") and actual.get("fuente", "").endswith(f"/{foto.get('id')}"):
                actual["criterio"] = CRITERIO  # es la misma foto: nada que cambiar
                continue
            s = slug(cientifico)
            ancho, alto = guardar_jpg(obtener(url_tamano(foto, "medium")), FOTOS / f"{s}.jpg")
            previa = vista_previa(FOTOS / f"{s}.jpg")
            licencia = LICENCIAS[foto["license_code"].lower()]
            indice[cientifico] = {
                "archivo": f"fotos/{s}.jpg",
                "ancho": ancho,
                "alto": alto,
                "autor": autor_de(foto),
                "atribucion": foto.get("attribution") or "",
                "licencia": licencia,
                "fuente": f"https://www.inaturalist.org/photos/{foto['id']}" if foto.get("id") else "https://www.inaturalist.org",
                "taxon": f"https://www.inaturalist.org/taxa/{taxon['id']}",
                "taxon_id": taxon["id"],
                **previa,
                "nombre_inat": taxon.get("preferred_common_name"),
                "criterio": CRITERIO,
            }
            nuevas += 1
            log(f"  foto{' (cambiada)' if actual and actual.get('archivo') else ''}: {cientifico} "
                f"({licencia}, {indice[cientifico]['autor']})")
        except Exception as e:  # sin internet o API caída: se intenta otra noche
            log(f"  ! no pude conseguir la foto de {cientifico}: {e}")
        time.sleep(1.1)  # iNaturalist pide no más de ~1 consulta por segundo

    INDICE.write_text(json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    log(f"Fotos nuevas: {nuevas} · total con foto: {sum(1 for v in indice.values() if v.get('archivo'))}")
    sonidos(especies, indice, args.reintentar)


if __name__ == "__main__":
    main()
