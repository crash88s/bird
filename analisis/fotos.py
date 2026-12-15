#!/usr/bin/env python3
"""Consigue foto y canto de referencia, con licencia abierta, para cada especie del diario (de iNaturalist).

Para cada especie del diario que todavía no tenga foto en data/fotos.json:
  1. busca el taxón por nombre científico en la API de iNaturalist. BirdNET usa la taxonomía de 2021: si la
     especie cambió de nombre se encuentra por el nombre viejo, y si se dividió en varias (Contopus cinereus →
     C. bogotensis en Centroamérica y C. cinereus en Sudamérica) se queda con la que vive cerca de la estación,
  2. elige la foto principal del taxón (la que escoge la comunidad de iNaturalist) si su licencia
     permite reutilizarla con atribución (CC0, CC BY, CC BY-SA, CC BY-NC, CC BY-NC-SA; nunca "todos
     los derechos reservados"); si no, la primera de sus otras fotos que sí lo permita; y si ninguna foto
     del taxón tiene licencia abierta, la de una observación de grado de investigación con licencia abierta
     (primero cerca de la estación, después de cualquier lugar),
  3. la baja, la reduce a 720 px y la guarda en data/fotos/<especie>.jpg con su crédito.
  4. busca también una grabación de su canto en observaciones de iNaturalist (grado de investigación,
     licencia CC), la recorta a 20 s y la guarda en data/sonidos/<especie>.mp3 con su crédito.
  5. junta hasta 4 fotos más para la galería de su ficha (data/fotos/<especie>-2.jpg … -5.jpg), con la misma
     regla de licencias: las que la comunidad eligió para el taxón y, si faltan, de observaciones votadas.
Una especie que se quede sin foto se vuelve a buscar cada noche (y GitHub Actions lo avisa).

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
AGENTE = "estacion-aves/1.0 (Diario de Aves; https://aves.selvinmejia.com)"
LICENCIAS = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA", "cc-by-nc": "CC BY-NC", "cc-by-nc-sa": "CC BY-NC-SA"}
# El 16 de nov. de 2026 se probó preferir fotos de machos ("criterio": 2): se veían peor. Las fotos elegidas
# así se vuelven a elegir con la foto principal del taxón, como siempre (unas cuantas por noche).
CRITERIO_DESCARTADO = 2
# versión de la búsqueda: las "sin resultado" de versiones anteriores se repiten ya, sin esperar.
# 2: nombres viejos · 3: especies divididas y fotos de observaciones
BUSQUEDA = 3
REHACER_POR_NOCHE = 20
# fotos que ya estaban, buscadas antes de la versión 3: se revisa (pocas por noche) que sean del taxón correcto
REVISAR_POR_NOCHE = 15
CERCA_KM = 300  # "vive cerca de la estación": observaciones de grado de investigación a menos de esto
ANCHO_MINIMO = 400  # fotos de observaciones más chicas que esto no sirven para la ficha
GALERIA = 4  # fotos de más en la ficha de cada especie (con la principal, 5)
GALERIA_POR_NOCHE = 25  # especies cuya galería se busca en cada corrida (la primera vez son muchas)
GALERIA_RENOVAR_DIAS = 180
# fotos de iNaturalist que nunca se usan (ni de principal ni en la galería) porque no muestran al ave: huevos, nidos,
# hábitat… Al agregar una, correr `python analisis/fotos.py --rehacer "<especie>"`.
FOTOS_VETADAS = {
    337951525: "Nyctidromus albicollis: son sus huevos, no el ave",
    4942847: "Nyctidromus albicollis: un pollito con plumón, no se parece al adulto",
}


def estacion_latlon() -> tuple[float, float] | None:
    try:
        cfg = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
        return float(cfg["latitud"]), float(cfg["longitud"])
    except Exception:
        return None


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
        if ((foto.get("license_code") or "").lower() in LICENCIAS and url_tamano(foto) and not foto.get("flags")
                and foto.get("id") not in FOTOS_VETADAS):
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


def observaciones_cerca(taxon_id: int, latlon: tuple[float, float]) -> int:
    q = urllib.parse.urlencode({"taxon_id": taxon_id, "lat": latlon[0], "lng": latlon[1], "radius": CERCA_KM,
                                "quality_grade": "research", "per_page": 0})
    return int(json.loads(obtener(f"{API}/observations?{q}")).get("total_results") or 0)


def candidatos_taxon(cientifico: str, resultados: list[dict]) -> dict[int, int]:
    """Las especies actuales que corresponden al nombre de BirdNET, con su prioridad (menor = más directa):
    0 el mismo nombre, 1 la especie con otro nombre (Calocitta formosa → Cyanocorax formosus) y 2 las especies en
    que se dividió, que iNaturalist encuentra por el nombre viejo de sus subespecies ("Contopus cinereus
    brachytarsus" → Contopus bogotensis brachytarsus, cuya especie es Contopus bogotensis)."""
    nombre = cientifico.lower()
    cand: dict[int, int] = {}
    for t in resultados:
        nom, termino, rango = t.get("name", "").lower(), (t.get("matched_term") or "").lower(), t.get("rank")
        if rango == "species" and nom == nombre:
            cand[t["id"]] = 0
        elif rango == "species" and termino == nombre:
            cand.setdefault(t["id"], 1)
        elif termino.startswith(nombre + " "):
            especie = t["id"] if rango == "species" else t.get("parent_id") if rango in ("subspecies", "variety", "form") else None
            if especie:
                cand.setdefault(especie, 2)
    return cand


def buscar_taxon(cientifico: str) -> dict | None:
    time.sleep(1.1)  # iNaturalist pide no más de ~1 consulta por segundo
    q = urllib.parse.urlencode({"q": cientifico, "is_active": "true", "per_page": 30, "locale": "es"})
    cand = candidatos_taxon(cientifico, json.loads(obtener(f"{API}/taxa?{q}")).get("results", []))
    if not cand:
        return None
    elegido = min(cand, key=cand.get)
    latlon = estacion_latlon()
    if len(cand) > 1 and latlon:
        # la especie se dividió: se queda con la que más se observa cerca de la estación (si ninguna, la más directa)
        cerca = {}
        for tid in cand:
            time.sleep(1.1)
            cerca[tid] = observaciones_cerca(tid, latlon)
        elegido = max(cand, key=lambda tid: (cerca[tid], -cand[tid]))
        if elegido != min(cand, key=cand.get):
            log(f"  {cientifico}: se dividió; cerca de la estación vive el taxón {elegido} ({cerca[elegido]} observaciones)")
    time.sleep(1.1)
    detalle = json.loads(obtener(f"{API}/taxa/{elegido}?locale=es")).get("results") or []
    return detalle[0] if detalle else None


def foto_de_observaciones(taxon_id: int) -> dict | None:
    """Cuando ninguna foto del taxón tiene licencia abierta: la de una observación de grado de investigación con
    licencia abierta, de las más votadas, primero cerca de la estación y después de cualquier lugar."""
    latlon = estacion_latlon()
    zonas = ([{"lat": latlon[0], "lng": latlon[1], "radius": 1500}] if latlon else []) + [{}]
    for zona in zonas:
        q = urllib.parse.urlencode({"taxon_id": taxon_id, "photos": "true", "photo_license": ",".join(LICENCIAS),
                                    "quality_grade": "research", "order_by": "votes", "per_page": 30, **zona})
        time.sleep(1.1)
        for obs in json.loads(obtener(f"{API}/observations?{q}")).get("results", []):
            for foto in obs.get("photos") or []:
                dim = foto.get("original_dimensions") or {}
                grande = min(dim.get("width") or 0, dim.get("height") or 0) >= ANCHO_MINIMO if dim else True
                if ((foto.get("license_code") or "").lower() in LICENCIAS and url_tamano(foto) and not foto.get("flags")
                        and grande and foto.get("id") not in FOTOS_VETADAS):
                    return {**foto, "observacion": obs.get("id")}
    return None


def conseguir_foto(taxon: dict) -> dict | None:
    return elegir_foto(taxon) or foto_de_observaciones(taxon["id"])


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


def sonidos(especies: list[str], fotos: dict, reintentar: bool, taxon_cambiado: set[str] = frozenset()):
    indice = json.loads(INDICE_SONIDOS.read_text(encoding="utf-8")) if INDICE_SONIDOS.is_file() else {}
    nuevos = 0
    for cientifico in especies:
        actual = indice.get(cientifico)
        tid_foto = (fotos.get(cientifico) or {}).get("taxon_id")
        if (actual and actual.get("archivo") and cientifico in taxon_cambiado and tid_foto
                and actual.get("taxon_id") != tid_foto):
            log(f"  canto de {cientifico}: era de otro taxón, se busca de nuevo")
            actual = None  # el canto era de otra especie (p. ej. la de Sudamérica de una especie dividida)
        elif actual and actual.get("archivo"):
            continue
        if (actual and not reintentar and actual.get("busqueda", 1) >= BUSQUEDA
                and (date.today() - date.fromisoformat(actual["buscado"])).days < 30):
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
                indice[cientifico] = {"archivo": None, "buscado": date.today().isoformat(), "busqueda": BUSQUEDA}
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
                "taxon_id": tid,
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


def fotos_galeria(taxon_id: int, excluir: set) -> list[dict]:
    """Hasta GALERIA fotos más del ave, con licencia abierta: primero las que la comunidad de iNaturalist eligió para
    el taxón (suelen mostrar macho, hembra, juvenil o en vuelo) y, si faltan, de observaciones de grado de
    investigación, de las más votadas y una por observación (otros individuos), primero cerca de la estación."""
    elegidas, vistas = [], set(excluir) | set(FOTOS_VETADAS)

    def agregar(foto: dict, observacion=None) -> bool:
        fid = foto.get("id")
        if len(elegidas) >= GALERIA or not fid or fid in vistas:
            return False
        if (foto.get("license_code") or "").lower() not in LICENCIAS or foto.get("flags") or not url_tamano(foto):
            return False
        dim = foto.get("original_dimensions") or {}
        if dim and min(dim.get("width") or 0, dim.get("height") or 0) < ANCHO_MINIMO:
            return False
        vistas.add(fid)
        elegidas.append({**foto, **({"observacion": observacion} if observacion else {})})
        return True

    time.sleep(1.1)  # iNaturalist pide no más de ~1 consulta por segundo
    detalle = (json.loads(obtener(f"{API}/taxa/{taxon_id}?locale=es")).get("results") or [{}])[0]
    for tp in detalle.get("taxon_photos") or []:
        agregar(tp.get("photo") or {})
    latlon = estacion_latlon()
    zonas = ([{"lat": latlon[0], "lng": latlon[1], "radius": 1500}] if latlon else []) + [{}]
    for zona in zonas:
        if len(elegidas) >= GALERIA:
            break
        q = urllib.parse.urlencode({"taxon_id": taxon_id, "photos": "true", "photo_license": ",".join(LICENCIAS),
                                    "quality_grade": "research", "order_by": "votes", "per_page": 30, **zona})
        time.sleep(1.1)
        for obs in json.loads(obtener(f"{API}/observations?{q}")).get("results", []):
            for foto in obs.get("photos") or []:
                if agregar(foto, obs.get("id")):
                    break  # una por observación
    return elegidas


def galerias(especies: list[str], indice: dict, rehacer: set = frozenset()) -> int:
    """La galería de la ficha de cada especie: GALERIA fotos más (fotos/<slug>-2.jpg … -5.jpg), con su crédito, en
    fotos.json → "galeria". Pocas especies por corrida; se renueva cada GALERIA_RENOVAR_DIAS días."""
    hechas = 0
    for cientifico in especies:
        v = indice.get(cientifico) or {}
        if not v.get("archivo") or not v.get("taxon_id"):
            continue
        fecha = v.get("galeria_fecha")
        # si la vez pasada no alcanzaron las fotos con licencia abierta, se vuelve a ver en un mes (la gente sube más)
        renovar = GALERIA_RENOVAR_DIAS if len(v.get("galeria") or []) >= GALERIA else 30
        if fecha and cientifico not in rehacer and (date.today() - date.fromisoformat(fecha)).days < renovar:
            continue
        if hechas >= GALERIA_POR_NOCHE:
            break
        hechas += 1
        m = re.search(r"/photos/(\d+)$", v.get("fuente") or "")
        try:
            elegidas = fotos_galeria(v["taxon_id"], {int(m.group(1))} if m else set())
        except Exception as e:  # sin internet o API caída: se intenta otra noche
            log(f"  ! no pude buscar la galería de {cientifico}: {e}")
            continue
        s = slug(cientifico)
        nueva = []
        for foto in elegidas:
            n = len(nueva) + 2
            destino = FOTOS / f"{s}-{n}.jpg"
            try:
                ancho, alto = guardar_jpg(obtener(url_tamano(foto, "medium")), destino)
            except Exception as e:
                log(f"  ! no pude bajar una foto de la galería de {cientifico}: {e}")
                continue
            nueva.append({
                "archivo": f"fotos/{s}-{n}.jpg", "ancho": ancho, "alto": alto,
                "autor": autor_de(foto), "licencia": LICENCIAS[foto["license_code"].lower()],
                "fuente": f"https://www.inaturalist.org/photos/{foto['id']}",
                **({"observacion": f"https://www.inaturalist.org/observations/{foto['observacion']}"}
                   if foto.get("observacion") else {}),
                "color": vista_previa(destino)["color"],
            })
            time.sleep(0.3)
        # si la galería anterior tenía más fotos, las que sobran se borran
        usados = {x["archivo"] for x in nueva}
        for viejo in FOTOS.glob(f"{s}-[2-9].jpg"):
            if f"fotos/{viejo.name}" not in usados:
                viejo.unlink()
        v["galeria"] = nueva
        v["galeria_fecha"] = date.today().isoformat()
        log(f"  galería: {cientifico} ({len(nueva)} {'foto' if len(nueva) == 1 else 'fotos'} más)")
    if hechas:
        INDICE.write_text(json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        con = sum(1 for v in indice.values() if v.get("galeria"))
        log(f"Galerías buscadas: {hechas} · especies con galería: {con}")
    return hechas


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
    por_revisar = REVISAR_POR_NOCHE
    taxon_cambiado: set[str] = set()  # su foto (y su canto) eran de otro taxón, o es la primera vez
    for cientifico in especies:
        actual = indice.get(cientifico)
        rehacer = cientifico in args.rehacer
        revisar = False
        if actual and actual.get("archivo") and not rehacer:
            if actual.get("criterio") == CRITERIO_DESCARTADO and por_rehacer > 0:
                por_rehacer -= 1  # foto de la prueba de "machos": se vuelve a la foto principal (pocas por noche)
                rehacer = True
            elif actual.get("busqueda", 1) < BUSQUEDA and por_revisar > 0:
                por_revisar -= 1  # foto de antes de las especies divididas: ¿es del taxón correcto?
                revisar = True
            else:
                continue
        # sin foto: se vuelve a buscar cada noche (antes, cada 30 días)
        try:
            taxon = buscar_taxon(cientifico)
            if revisar:
                if taxon and taxon["id"] != actual.get("taxon_id"):
                    log(f"  {cientifico}: la foto era del taxón {actual.get('taxon_id')}; ahora es {taxon['id']}")
                    rehacer = True
                else:
                    actual["busqueda"] = BUSQUEDA  # era del taxón correcto: se queda
                    continue
            foto = conseguir_foto(taxon) if taxon else None
            if not foto:
                if actual and actual.get("archivo") and not revisar:  # al rehacer, mejor quedarse con la que había
                    actual.pop("criterio", None)
                    continue
                log(f"  sin foto con licencia abierta: {cientifico}")
                indice[cientifico] = {"archivo": None, "buscada": date.today().isoformat(), "busqueda": BUSQUEDA,
                                      **({"taxon_id": taxon["id"]} if taxon else {})}
                continue
            if (actual and actual.get("archivo") and actual.get("taxon_id") == taxon["id"]
                    and actual.get("fuente", "").endswith(f"/{foto.get('id')}")):
                actual.pop("criterio", None)  # es la misma foto: nada que cambiar
                actual["busqueda"] = BUSQUEDA
                continue
            s = slug(cientifico)
            ancho, alto = guardar_jpg(obtener(url_tamano(foto, "medium")), FOTOS / f"{s}.jpg")
            previa = vista_previa(FOTOS / f"{s}.jpg")
            licencia = LICENCIAS[foto["license_code"].lower()]
            if not actual or actual.get("taxon_id") != taxon["id"]:
                taxon_cambiado.add(cientifico)
            indice[cientifico] = {
                "archivo": f"fotos/{s}.jpg",
                "ancho": ancho,
                "alto": alto,
                "autor": autor_de(foto),
                "atribucion": foto.get("attribution") or "",
                "licencia": licencia,
                "fuente": f"https://www.inaturalist.org/photos/{foto['id']}" if foto.get("id") else "https://www.inaturalist.org",
                **({"observacion": f"https://www.inaturalist.org/observations/{foto['observacion']}"}
                   if foto.get("observacion") else {}),
                "taxon": f"https://www.inaturalist.org/taxa/{taxon['id']}",
                "taxon_id": taxon["id"],
                "busqueda": BUSQUEDA,
                **previa,
                "nombre_inat": taxon.get("preferred_common_name"),
            }
            nuevas += 1
            log(f"  foto{' (cambiada)' if actual and actual.get('archivo') else ''}: {cientifico} "
                f"({licencia}, {indice[cientifico]['autor']}{', de una observación' if foto.get('observacion') else ''})")
        except Exception as e:  # sin internet o API caída: se intenta otra noche
            log(f"  ! no pude conseguir la foto de {cientifico}: {e}")
        time.sleep(1.1)  # iNaturalist pide no más de ~1 consulta por segundo

    INDICE.write_text(json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    log(f"Fotos nuevas: {nuevas} · total con foto: {sum(1 for v in indice.values() if v.get('archivo'))}")
    # que no pase inadvertido: GitHub Actions muestra estos avisos en el resumen de la corrida
    for cientifico in especies:
        if not (indice.get(cientifico) or {}).get("archivo"):
            print(f"::warning title=Especie sin foto::{cientifico} sigue sin foto con licencia abierta; se vuelve a buscar cada noche.")
    sonidos(especies, indice, args.reintentar, taxon_cambiado)
    # más fotos para la ficha de cada especie (la galería)
    galerias(especies, indice, set(args.rehacer))
    # la ficha ampliada de cada especie (descripción, países y datos curiosos): ver info.py
    try:
        import info
        info.actualizar()
    except Exception as e:  # nunca detiene el diario
        log(f"  ! no pude actualizar las fichas: {e}")


if __name__ == "__main__":
    main()
