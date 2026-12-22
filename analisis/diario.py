#!/usr/bin/env python3
"""Procesa el audio pendiente de la estación y escribe el diario del día.

Para cada fecha con audio pendiente:
  1. baja los bloques de audio (10 min, Opus) que subió el teléfono,
  2. corre BirdNET v2.4 filtrando por las especies esperables en la ubicación
     y semana del año (modelo geográfico de BirdNET),
  3. junta las detecciones con las que ya había para ese día,
  4. corta un clip (mp3 + espectrograma) de la mejor detección de cada especie,
     evitando cualquier tramo donde se oigan voces humanas,
  5. escribe data/dias/AAAA-MM-DD.json y borra el audio crudo.

Uso:
  python analisis/diario.py --fuente worker --anotar .procesados   # producción (GitHub Actions)
  python analisis/diario.py --fuente worker --borrar-de .procesados  # tras guardar el diario en git
  python analisis/diario.py --fuente carpeta --carpeta DIR    # pruebas locales
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
DIAS = RAIZ / "data" / "dias"
AGENTE = "estacion-aves/1.0 (+https://github.com)"
NOMBRE_BLOQUE = re.compile(r"^(\d{8}T\d{6}Z)\.(opus|ogg|wav|flac|mp3|m4a|webm)$")
# estaciones invitadas (las de /sumate/): su audio llega como crudo/<fecha>/inv-<id>/<bloque>
INVITADA = re.compile(r"/(inv-[a-z0-9]{6})/[^/]+$")
ESTACIONES = RAIZ / "data" / "estaciones.json"  # id y nombre de cada invitada (público, lo usa el sitio)


def ident_bloque(clave: str) -> tuple[str, str | None]:
    """'crudo/2026-12-18/inv-ab12cd/20261218T…Z.webm' -> ('inv-ab12cd/20261218T…Z.webm', 'ab12cd');
    los de la estación principal quedan solo con el nombre del archivo (como siempre)."""
    nombre = clave.rsplit("/", 1)[-1]
    m = INVITADA.search(clave)
    return (f"{m.group(1)}/{nombre}", m.group(1)[4:]) if m else (nombre, None)


def leer_config(ruta: Path | None = None) -> dict:
    return json.loads((ruta or RAIZ / "config.json").read_text(encoding="utf-8"))


def inicio_bloque(nombre: str) -> datetime:
    """'20261115T104000Z.opus' (o 'inv-ab12cd/20261115T104000Z.webm') -> datetime en UTC."""
    m = NOMBRE_BLOQUE.match(nombre.rsplit("/", 1)[-1])
    if not m:
        raise ValueError(f"nombre de bloque inválido: {nombre}")
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def semana_birdnet(d: date) -> int:
    """BirdNET divide el año en 48 semanas (4 por mes)."""
    return min(48, (d.month - 1) * 4 + min(4, (d.day - 1) // 7 + 1))


def slug(cientifico: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", cientifico.lower()).strip("-")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- fuentes


class FuenteWorker:
    """Audio guardado en R2, accesible por los endpoints /api/admin del Worker."""

    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.token = token

    def _pedir(self, metodo: str, ruta: str, datos: bytes | None = None, tipo: str | None = None,
               intentos: int = 4):
        cab = {"Authorization": f"Bearer {self.token}", "User-Agent": AGENTE}
        if tipo:
            cab["Content-Type"] = tipo
        for i in range(intentos):
            try:
                req = urllib.request.Request(self.url + ruta, data=datos, method=metodo, headers=cab)
                return urllib.request.urlopen(req, timeout=300)
            except urllib.error.HTTPError as e:
                if e.code < 500 or i == intentos - 1:
                    raise
            except urllib.error.URLError:
                if i == intentos - 1:
                    raise
            time.sleep(2 ** i)

    def pendientes(self) -> dict[str, list[str]]:
        with self._pedir("GET", "/api/admin/pendientes") as r:
            return json.load(r)["fechas"]

    def bajar(self, clave: str, destino: Path) -> str:
        """Baja el bloque y devuelve su ubicación ("lat,lon,precisión,epoch") si la sonda la mandó."""
        with self._pedir("GET", "/api/admin/" + urllib.parse.quote(clave)) as r, open(destino, "wb") as f:
            shutil.copyfileobj(r, f)
            return r.headers.get("x-ubicacion") or ""

    def borrar(self, clave: str):
        self._pedir("DELETE", "/api/admin/" + urllib.parse.quote(clave)).close()

    def subir_clip(self, ruta: str, archivo: Path, tipo: str):
        self._pedir("PUT", "/api/admin/clips/" + ruta, archivo.read_bytes(), tipo).close()


class FuenteCarpeta:
    """Para pruebas: una carpeta con bloques AAAAMMDDTHHMMSSZ.opus. Los clips van a site/clips."""

    def __init__(self, carpeta: Path, tz: ZoneInfo, salida_clips: Path):
        self.carpeta = carpeta
        self.tz = tz
        self.salida_clips = salida_clips

    def pendientes(self) -> dict[str, list[str]]:
        fechas: dict[str, list[str]] = defaultdict(list)
        for p in sorted(self.carpeta.iterdir()):
            if NOMBRE_BLOQUE.match(p.name):
                fechas[inicio_bloque(p.name).astimezone(self.tz).date().isoformat()].append(p.name)
        return dict(fechas)

    def bajar(self, clave: str, destino: Path) -> str:
        shutil.copyfile(self.carpeta / clave, destino)
        ubicaciones = self.carpeta / "ubicaciones.json"  # pruebas: {"AAAAMMDDTHHMMSSZ.opus": "lat,lon,prec,epoch"}
        return json.loads(ubicaciones.read_text()).get(clave, "") if ubicaciones.is_file() else ""

    def borrar(self, clave: str):
        pass

    def subir_clip(self, ruta: str, archivo: Path, tipo: str):
        destino = self.salida_clips / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(archivo, destino)


# --------------------------------------------------------------------------- BirdNET


class BirdNET:
    def __init__(self, cfg: dict):
        import birdnet  # import tardío: tarda en cargar

        self.cfg = cfg
        self.acustico = birdnet.load("acoustic", "2.4", "tf", lang="es", library="litert")
        self.candidatas: dict[str, list] = {}
        self._geo = None
        self._etiquetas_geo: list[str] = []
        self._cache_geo: dict = {}
        self._probs_geo: dict = {}  # clave -> {cientifico: probabilidad}

    def _cargar_geo(self):
        if self._geo is not None:
            return
        import birdnet
        from ai_edge_litert.interpreter import Interpreter
        from birdnet.utils.local_data import get_lang_dir, get_model_path

        ruta = get_model_path("geo", "2.4", "tf", "fp32")
        if not ruta.is_file():
            birdnet.load("geo", "2.4", "tf", lang="es", library="litert")  # descarga el modelo
        self._etiquetas_geo = (get_lang_dir("geo", "2.4", "tf") / "es.txt").read_text(encoding="utf-8").splitlines()
        self._geo = Interpreter(model_path=str(ruta))
        self._geo.allocate_tensors()

    def especies_posibles(self, d: date, lat: float | None = None, lon: float | None = None) -> list[str]:
        """Especies que el modelo geográfico considera posibles en ese punto (o el de config.json) esta semana."""
        import numpy as np

        lat = self.cfg["latitud"] if lat is None else lat
        lon = self.cfg["longitud"] if lon is None else lon
        clave = (round(lat, 1), round(lon, 1), semana_birdnet(d))
        if clave in self._cache_geo:
            return self._cache_geo[clave]
        self._cargar_geo()
        ent = self._geo.get_input_details()[0]
        sal = self._geo.get_output_details()[0]
        x = np.array([[lat, lon, semana_birdnet(d)]], dtype=np.float32)
        self._geo.set_tensor(ent["index"], x)
        self._geo.invoke()
        prob = self._geo.get_tensor(sal["index"])[0]
        self._probs_geo[clave] = {e.split("_", 1)[0]: float(p) for e, p in zip(self._etiquetas_geo, prob)}
        excluir = set(self.cfg["excluir"])
        self._cache_geo[clave] = [e for e, p in zip(self._etiquetas_geo, prob)
                                  if p >= self.cfg["geo_umbral"] and e not in excluir]
        return self._cache_geo[clave]

    def prob_geo(self, d: date, lat: float | None, lon: float | None, cientifico: str) -> float | None:
        """Qué tan esperable es la especie en ese punto y esa semana (0 a 1), según el modelo geográfico.

        Aprende de millones de listas de eBird: un valor bajo es una especie rara para el lugar y la época."""
        lat = self.cfg["latitud"] if lat is None else lat
        lon = self.cfg["longitud"] if lon is None else lon
        self.especies_posibles(d, lat, lon)
        clave = (round(lat, 1), round(lon, 1), semana_birdnet(d))
        return self._probs_geo.get(clave, {}).get(cientifico)

    def analizar(self, rutas: list[Path], posibles: list[str]):
        """Devuelve (aves, humanos): filas (ruta, inicio_s, fin_s, etiqueta, confianza).

        Si el lote completo falla (p. ej. un archivo que se rompe a media lectura), se repite
        bloque por bloque y se descartan solo los que fallan."""
        try:
            return self._analizar(rutas, posibles)
        except Exception as e:
            if len(rutas) <= 1:
                raise
            log(f"   ! el lote falló ({str(e).splitlines()[0][:160]}); pruebo bloque por bloque")
        aves, humanos = [], []
        for r in rutas:
            try:
                a, h = self._analizar([r], posibles)
                aves += a
                humanos += h
            except Exception as e:
                log(f"   ! descarto {r.name}: {str(e).splitlines()[0][:160]}")
                guardar_malo(r)
        return aves, humanos

    def _analizar(self, rutas: list[Path], posibles: list[str]):
        lista = sorted(set(posibles) | set(self.cfg["etiquetas_humanas"]))
        res = self.acustico.predict(
            [str(r) for r in rutas],
            top_k=5,
            default_confidence_threshold=min(self.cfg["privacidad_umbral"], self.cfg["confianza_minima"]),
            custom_species_list=lista,
            overlap_duration_s=self.cfg.get("solapamiento_s", 0.0),
            n_workers=max(1, (os.cpu_count() or 2)),
            batch_size=16,
        )
        df = res.to_dataframe()
        humanas = set(self.cfg["etiquetas_humanas"])
        aves, humanos = [], []
        for fila in df.itertuples(index=False):
            item = (str(fila.input), float(fila.start_time), float(fila.end_time), fila.species_name, float(fila.confidence))
            if fila.species_name in humanas:
                humanos.append(item)
                continue
            c = self.candidatas.setdefault(fila.species_name, [0.0, 0])  # diagnóstico: todo lo que BirdNET sospecha
            c[0] = max(c[0], round(float(fila.confidence), 3))
            c[1] += 1
            if fila.confidence >= min(self.cfg["confianza_minima"], self.cfg.get("clip_minimo", 0.5)):
                aves.append(item)  # incluye las de confianza media: sirven para el clip, no cuentan como detección
        return aves, humanos


# --------------------------------------------------------------------------- clips


def lee_completo(ruta: Path) -> bool:
    """¿soundfile puede leer el archivo de punta a punta? (BirdNET lo lee igual)."""
    import soundfile as sf

    try:
        with sf.SoundFile(str(ruta)) as f:
            for _ in f.blocks(blocksize=f.samplerate * 30, dtype="float32"):
                pass
        return True
    except Exception:
        return False


def calidad(ruta: Path) -> dict | None:
    """Nivel (dBFS) y "agudos": energía de 5–10 kHz frente a 1–4 kHz. Si los agudos están muy abajo
    (menos de -35 dB), la fuente graba a baja frecuencia de muestreo y BirdNET casi no oye aves."""
    import numpy as np
    import soundfile as sf

    try:
        info = sf.info(str(ruta))
        sr = info.samplerate
        medio = max(0, int(info.frames / 2 - 15 * sr))
        x, sr = sf.read(str(ruta), start=medio, frames=30 * sr, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
        if len(x) < sr:
            return None
        rms = float(np.sqrt(np.mean(x ** 2)) + 1e-12)
        esp = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        f = np.fft.rfftfreq(len(x), 1 / sr)
        agudos = esp[(f >= 5000) & (f < 10000)].sum() / max(esp[(f >= 1000) & (f < 4000)].sum(), 1e-20)
        return {"nivel_db": round(20 * np.log10(rms), 1), "agudos_db": round(10 * np.log10(agudos + 1e-20), 1)}
    except Exception:
        return None


def guardar_malo(ruta: Path):
    """Antes guardaba una copia del bloque dañado para GitHub Actions. Ya no: el repo es público y cualquiera podría
    bajar ese audio (puede tener voces). Solo queda anotado en el registro."""
    log(f"   bloque dañado: {ruta.name}")


def sanear(ruta: Path) -> Path | None:
    """Devuelve un archivo que se pueda leer completo: el original, o rehecho por ffmpeg en FLAC
    (ffmpeg tolera páginas dañadas). None si ni así se puede."""
    if lee_completo(ruta):
        return ruta
    guardar_malo(ruta)
    reparado = ruta.parent / "reparados" / f"{ruta.stem}.flac"
    reparado.parent.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-err_detect", "ignore_err",
                    "-i", str(ruta), "-vn", "-ac", "1", "-ar", "48000", "-c:a", "flac", str(reparado)],
                   check=False)
    return reparado if reparado.is_file() and lee_completo(reparado) else None


def duracion_audio(ruta: Path) -> float:
    try:
        import soundfile as sf

        return float(sf.info(str(ruta)).duration)
    except Exception:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
            capture_output=True, text=True,
        )
        return float(out.stdout.strip() or 0)


def espectrograma(ruta: Path, desde: float, largo: float, salida: Path,
                  ancho: int = 900, alto: int = 220, fmin: int = 400, fmax: int = 11000,
                  tinta: tuple[int, int, int] = (46, 64, 40)):
    """Espectrograma tipo libreta de campo: tinta sobre fondo transparente (WebP)."""
    import numpy as np
    import soundfile as sf
    from PIL import Image
    from scipy.signal import stft

    sr = sf.info(str(ruta)).samplerate
    x, sr = sf.read(str(ruta), start=int(desde * sr), frames=int(largo * sr), dtype="float32", always_2d=True)
    f, _, z = stft(x.mean(axis=1), fs=sr, nperseg=1024, noverlap=768, window="hann")
    banda = (f >= fmin) & (f <= fmax)
    s = 20 * np.log10(np.abs(z)[banda] + 1e-9)
    s = s - np.median(s, axis=1, keepdims=True)  # quita el ruido de fondo constante (viento, tráfico)
    lo, hi = np.percentile(s, 85), np.percentile(s, 99.9)
    v = np.clip((s - lo) / max(hi - lo, 1e-6), 0, 1) ** 0.9
    capa = Image.fromarray((v[::-1] * 255).astype(np.uint8)).resize((ancho, alto), Image.BICUBIC)
    rgba = np.zeros((alto, ancho, 4), dtype=np.uint8)
    rgba[..., :3] = tinta
    rgba[..., 3] = np.asarray(capa)
    Image.fromarray(rgba, "RGBA").save(str(salida), "WEBP", quality=80)


def cortar_clip(origen: Path, inicio: float, fin: float, mp3: Path, imagen: Path, dur_total: float):
    """Clip de 6 s centrado en la detección (mp3) + su espectrograma (WebP)."""
    largo = 6.0
    centro = (inicio + fin) / 2
    desde = max(0.0, min(centro - largo / 2, max(0.0, dur_total - largo)))
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{desde:.2f}", "-t", f"{largo}",
         "-i", str(origen), "-ac", "1", "-af", "highpass=f=150,afade=t=in:d=0.25,afade=t=out:st=5.75:d=0.25",
         "-c:a", "libmp3lame", "-b:a", "96k", str(mp3)],
        check=True,
    )
    espectrograma(origen, desde, largo, imagen)
    return round(desde, 2)


# --------------------------------------------------------------------------- día


def leer_ubicacion(texto: str, max_precision_m: float = 5000) -> tuple[float, float] | None:
    """'14.1234,-90.4321,25,1790000000' -> (14.12, -90.43) redondeado a ~1 km; None si no sirve.

    ~1 km y no más fino: el diario va en un repositorio público y la estación suele estar en una casa."""
    try:
        lat, lon, prec = (float(x) for x in texto.split(",")[:3])
    except (ValueError, AttributeError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or prec > max_precision_m or (lat == 0 and lon == 0):
        return None
    return round(lat, 2), round(lon, 2)


def indice_lugar(dia: dict, punto: tuple[float, float] | None, estacion: str | None = None) -> int | None:
    """Índice del punto en dia["lugares"] (lo agrega si es nuevo). Cada estación invitada tiene sus propios
    lugares, anotados en dia["lugar_estacion"] ({"índice": id}), aunque coincidan con los de otra estación."""
    if punto is None:
        return None
    lugares = dia.setdefault("lugares", [])
    de = dia.get("lugar_estacion") or {}
    for i, (la, lo) in enumerate(lugares):
        if abs(la - punto[0]) < 0.006 and abs(lo - punto[1]) < 0.006 and de.get(str(i)) == estacion:
            return i  # el mismo lugar (y la misma estación)
    lugares.append([punto[0], punto[1]])
    if estacion:
        dia.setdefault("lugar_estacion", {})[str(len(lugares) - 1)] = estacion
    return len(lugares) - 1


def a_leible(ruta: Path) -> Path:
    """El navegador graba en WebM (Chrome) o MP4/AAC (Safari), que soundfile no lee: se pasa a FLAC."""
    if ruta.suffix.lower() not in (".webm", ".m4a", ".mp4"):
        return ruta
    flac = ruta.with_suffix(".flac")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(ruta), "-vn", "-ac", "1",
                    "-ar", "48000", "-c:a", "flac", str(flac)], check=False)
    return flac if flac.is_file() and flac.stat().st_size > 1000 else ruta


NOMBRES_LUGAR = RAIZ / "data" / "lugares_nombres.json"


def nombre_lugar(lat: float, lon: float) -> str | None:
    """'Sacatepéquez, Guatemala' o 'San Salvador, El Salvador' para un punto (OpenStreetMap), con caché.

    Solo se consulta con ~1 km de precisión y una vez por lugar: el resultado queda en data/lugares_nombres.json."""
    clave = f"{lat:.2f},{lon:.2f}"
    cache = json.loads(NOMBRES_LUGAR.read_text(encoding="utf-8")) if NOMBRES_LUGAR.is_file() else {}
    if clave in cache:
        return cache[clave]
    url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
        {"format": "jsonv2", "lat": f"{lat:.2f}", "lon": f"{lon:.2f}", "zoom": 8, "accept-language": "es"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "aves.selvinmejia.com (estacion de aves)"})
        with urllib.request.urlopen(req, timeout=20) as r:
            dir_ = json.load(r).get("address", {})
    except Exception as e:  # sin nombre no pasa nada: el sitio usa el de config.json
        log(f"   (sin nombre para el lugar {clave}: {e})")
        return None
    finally:
        time.sleep(1.1)  # política de uso de Nominatim: máximo una consulta por segundo
    pais = dir_.get("country")
    depto = dir_.get("state") or dir_.get("province") or dir_.get("county") or dir_.get("region")
    if depto:
        depto = re.sub(r"^(Departamento|Department) (de |del |of )?", "", depto)
    nombre = pais if not depto or depto == pais else f"{depto}, {pais}" if pais else depto
    if nombre:
        cache[clave] = nombre
        NOMBRES_LUGAR.parent.mkdir(parents=True, exist_ok=True)
        NOMBRES_LUGAR.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                                 encoding="utf-8")
    return nombre


def fusionar_solapadas(aves: list, ventana: float = 3.0) -> list:
    """Con ventanas solapadas, un mismo canto aparece en dos ventanas seguidas: cuenta una vez (la más segura)."""
    salida, ancla = [], {}
    for item in sorted(aves, key=lambda x: (x[0], x[3], x[1])):
        nombre, ini, _, etiqueta, conf = item
        k = (nombre, etiqueta)
        if k in ancla and ini - ancla[k][0] < ventana:
            j = ancla[k][1]
            if conf > salida[j][4]:
                salida[j] = item
            continue
        ancla[k] = (ini, len(salida))
        salida.append(item)
    return salida


def cargar_dia(fecha: str) -> dict:
    ruta = DIAS / f"{fecha}.json"
    if ruta.is_file():
        return json.loads(ruta.read_text(encoding="utf-8"))
    return {"fecha": fecha, "bloques": [], "segundos_grabados": 0.0, "especies": {}}


def guardar_dia(dia: dict):
    DIAS.mkdir(parents=True, exist_ok=True)
    dia["bloques"] = sorted(set(dia["bloques"]))
    for inv in (dia.get("invitadas") or {}).values():
        inv["bloques"] = sorted(set(inv["bloques"]))
    for esp in dia["especies"].values():
        esp["detecciones"].sort()
    texto = json.dumps(dia, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    (DIAS / f"{dia['fecha']}.json").write_text(texto + "\n", encoding="utf-8")


def procesar_fecha(fecha: str, claves: list[str], fuente, bn: BirdNET, cfg: dict, tz: ZoneInfo,
                   listo, tamano_lote: int = 12, ubic_invitadas: dict | None = None):
    """`listo(claves)` se llama con los bloques ya guardados en el diario (para borrarlos o anotarlos).

    `ubic_invitadas`: {id: (lat, lon)} última ubicación de cada invitada, para sus bloques sin ubicación."""
    dia = cargar_dia(fecha)
    ya = set(dia["bloques"]) | {b for x in (dia.get("invitadas") or {}).values() for b in x.get("bloques", [])}
    nuevas = [c for c in claves if ident_bloque(c)[0] not in ya]
    repetidas = [c for c in claves if ident_bloque(c)[0] in ya]
    log(f"== {fecha}: {len(nuevas)} bloques nuevos, {len(repetidas)} ya procesados")
    d = date.fromisoformat(fecha)
    medianoche = datetime(d.year, d.month, d.day, tzinfo=tz)
    log(f"   {len(bn.especies_posibles(d))} especies posibles en el punto de config.json (semana {semana_birdnet(d)})")

    for i in range(0, len(nuevas), tamano_lote):
        lote = nuevas[i:i + tamano_lote]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            rutas, duraciones, archivo_de, nombre_de, lugar_de, estacion_de = [], {}, {}, {}, {}, {}
            for clave in lote:
                nombre, estacion = ident_bloque(clave)
                estacion_de[nombre] = estacion
                ruta = tmp / nombre.replace("/", "_")
                punto = leer_ubicacion(fuente.bajar(clave, ruta))
                if estacion:
                    # una invitada sin ubicación en el bloque: la última que mandó (o el punto de config.json)
                    punto = punto or (ubic_invitadas or {}).get(estacion) or (cfg["latitud"], cfg["longitud"])
                    lugar_de[nombre] = indice_lugar(dia, punto, estacion)
                else:
                    lugar_de[nombre] = indice_lugar(dia, punto)
                    if lugar_de[nombre] is not None:
                        dia.setdefault("bloque_lugar", {})[nombre] = lugar_de[nombre]
                ruta = a_leible(ruta)
                usable = sanear(ruta)
                if usable is None:
                    log(f"   ! {nombre} está dañado y no se pudo reparar; lo descarto")
                    duraciones[nombre] = 0.0
                    continue
                if usable != ruta:
                    log(f"   (reparé {nombre}: tenía partes dañadas)")
                duraciones[nombre] = duracion_audio(usable)
                if duraciones[nombre] < 3:
                    log(f"   (descarto {nombre}: muy corto)")
                    continue
                rutas.append(usable)
                archivo_de[nombre] = usable
                nombre_de[str(usable)] = nombre
                q = calidad(usable) if not estacion else None  # el diagnóstico es del micrófono principal
                if q:
                    diag = dia.setdefault("diagnostico", {})
                    diag.setdefault("calidad", {})[nombre] = q
            # cada grupo de bloques se analiza con las especies posibles en el lugar donde se grabó
            grupos: dict = defaultdict(list)
            for r in rutas:
                lg = lugar_de.get(nombre_de[str(r)])
                grupos[tuple(dia["lugares"][lg]) if lg is not None else None].append(r)
            aves, humanos = [], []
            for punto, rs in grupos.items():
                posibles = bn.especies_posibles(d, *(punto or (None, None)))
                a, h = bn.analizar(rs, posibles)
                aves += a
                humanos += h
                if punto:  # sin coordenadas: el registro de GitHub Actions es público
                    log(f"   {len(rs)} bloques de un mismo lugar ({len(posibles)} especies posibles)")
            aves = [(nombre_de[r], *resto) for r, *resto in aves if r in nombre_de]
            humanos = [(nombre_de[r], *resto) for r, *resto in humanos if r in nombre_de]
            log(f"   lote {i // tamano_lote + 1}: {len(rutas)} bloques, "
                f"{sum(1 for x in aves if x[4] >= cfg['confianza_minima'])} detecciones de aves, "
                f"{len(humanos)} ventanas con voces")

            voces = defaultdict(list)
            for nombre, ini, fin, _, _ in humanos:
                voces[nombre].append((ini, fin))

            def hay_voz(nombre, ini, fin, margen=1.5):
                # el clip dura 6 s centrado en la detección (de ini-1.5 a fin+1.5): ninguna voz puede caer ahí
                return any(a - margen < fin and ini < b + margen for a, b in voces.get(nombre, []))

            if cfg.get("solapamiento_s", 0) > 0:
                aves = fusionar_solapadas(aves, 3.0 + cfg["solapamiento_s"])  # ~ las mismas cuentas que sin solape
            minimo = cfg["confianza_minima"]
            candidatos = defaultdict(list)  # cientifico -> [(conf, nombre, ini, fin, seg)]
            for nombre, ini, fin, etiqueta, conf in aves:
                cientifico, comun = etiqueta.split("_", 1)
                t = inicio_bloque(nombre) + timedelta(seconds=ini)
                seg = round((t.astimezone(tz) - medianoche).total_seconds(), 1)
                if not 0 <= seg < 86400:
                    continue  # el bloque cruzó la medianoche
                if conf >= minimo:
                    esp = dia["especies"].setdefault(
                        cientifico, {"nombre_oficial": comun, "detecciones": [], "mejor": None})
                    lg = lugar_de.get(nombre)
                    esp["detecciones"].append([seg, round(conf, 3)] + ([lg] if lg is not None else []))
                if not hay_voz(nombre, ini, fin):
                    candidatos[cientifico].append((conf, nombre, ini, fin, seg))
            # solo especies que el día ya tiene (las de confianza media no crean especies nuevas)
            candidatos = {k: v for k, v in candidatos.items() if k in dia["especies"]}

            for cientifico, lista in candidatos.items():
                conf, nombre, ini, fin, seg = max(lista)
                esp = dia["especies"][cientifico]
                if esp["mejor"] and esp["mejor"]["confianza"] >= conf:
                    continue
                s = slug(cientifico)
                mp3, img = tmp / f"{s}.mp3", tmp / f"{s}.webp"
                try:
                    cortar_clip(archivo_de[nombre], ini, fin, mp3, img, duraciones[nombre])
                    fuente.subir_clip(f"{fecha}/{s}.mp3", mp3, "audio/mpeg")
                    fuente.subir_clip(f"{fecha}/{s}.webp", img, "image/webp")
                except Exception as e:  # un clip fallido no debe tumbar el diario
                    log(f"   ! no pude cortar el clip de {cientifico}: {e}")
                    continue
                esp["mejor"] = {"seg": seg, "confianza": round(conf, 3),
                                "clip": f"/clips/{fecha}/{s}.mp3", "espectro": f"/clips/{fecha}/{s}.webp"}
                if nombre.startswith("inv-"):  # lo grabó una estación invitada: el sitio le da el crédito
                    esp["mejor"]["estacion"] = nombre.split("/", 1)[0][4:]

            diag = dia.setdefault("diagnostico", {})
            todas = diag.setdefault("candidatas", {})
            for especie, (maximo, n) in bn.candidatas.items():
                previa = todas.get(especie, [0.0, 0])
                todas[especie] = [max(previa[0], maximo), previa[1] + n]
            bn.candidatas.clear()
            diag["candidatas"] = dict(sorted(todas.items(), key=lambda kv: -kv[1][0])[:25])
            for nombre, dur in duraciones.items():
                if estacion_de.get(nombre):  # lo de las invitadas va aparte: no cambia las horas de la principal
                    inv = dia.setdefault("invitadas", {}).setdefault(estacion_de[nombre], {"bloques": [], "segundos": 0.0})
                    inv["bloques"].append(nombre)
                    inv["segundos"] = round(inv["segundos"] + dur, 1)
                    continue
                dia["bloques"].append(nombre)
                dia["segundos_grabados"] = round(dia["segundos_grabados"] + dur, 1)
            guardar_dia(dia)  # guardado parcial: si algo falla, no se repite el trabajo

        listo(lote)

    listo(repetidas)
    # nombre de cada lugar del día (departamento y país), para el sitio
    nombres = dia.get("lugares_nombres", [])
    for i, (la, lo) in enumerate(dia.get("lugares", [])):
        if i >= len(nombres):
            nombres.append(None)
        if not nombres[i]:
            nombres[i] = nombre_lugar(la, lo)
    if dia.get("lugares"):
        dia["lugares_nombres"] = nombres
    poner_rareza(dia, bn)
    poner_clima(dia, cfg)
    guardar_dia(dia)
    return dia


def poner_rareza(dia: dict, bn: BirdNET) -> bool:
    """Guarda en cada especie qué tan esperable era ahí ese día (lo usa el sitio para las más raras).

    Si la sonda estuvo en varios lugares, cuenta el más favorable para la especie."""
    d = date.fromisoformat(dia["fecha"])
    puntos = [tuple(x) for x in dia.get("lugares", [])] or [(None, None)]
    cambio = False
    for cientifico, esp in dia["especies"].items():
        probs = [p for p in (bn.prob_geo(d, la, lo, cientifico) for la, lo in puntos) if p is not None]
        geo = round(max(probs), 3) if probs else None
        if esp.get("geo") != geo:
            esp["geo"] = geo
            cambio = True
    return cambio


def rellenar_rareza(bn: BirdNET):
    """Días viejos sin el dato de rareza: se completa una vez (el modelo geográfico es rápido)."""
    for ruta in sorted(DIAS.glob("*.json")):
        dia = json.loads(ruta.read_text(encoding="utf-8"))
        if all("geo" in e for e in dia["especies"].values()):
            continue
        if poner_rareza(dia, bn):
            guardar_dia(dia)
            log(f"   rareza agregada a {dia['fecha']}")


# --------------------------------------------------------------------------- clima (Open-Meteo, sin clave)

VARIABLES_CLIMA = {"temperature_2m": "temp", "precipitation": "lluvia", "weather_code": "codigo",
                   "cloud_cover": "nubes", "wind_speed_10m": "viento"}


def lugar_principal(dia: dict, cfg: dict) -> tuple[float, float]:
    """Dónde pasó la sonda la mayor parte del día (o el punto de config.json)."""
    lugares = dia.get("lugares") or []
    if not lugares:
        return cfg["latitud"], cfg["longitud"]
    cuenta: dict[int, int] = defaultdict(int)
    for i in (dia.get("bloque_lugar") or {}).values():
        if i is not None:
            cuenta[i] += 1
    i = max(cuenta, key=cuenta.get) if cuenta else 0
    return tuple(lugares[min(i, len(lugares) - 1)])


def clima_del_dia(fecha: str, lat: float, lon: float, cfg: dict) -> dict | None:
    """Clima hora por hora de ese día y lugar (temperatura, lluvia, cielo, nubes, viento).

    Open-Meteo es gratuito para uso no comercial y no pide clave (datos CC BY 4.0). El punto va redondeado
    a ~1 km, igual que para el nombre del lugar. Los últimos ~3 meses salen de la API de pronóstico (que
    también guarda lo ya ocurrido); lo más viejo, del archivo histórico ERA5."""
    tz = ZoneInfo(cfg["zona_horaria"])
    d = date.fromisoformat(fecha)
    hoy = datetime.now(tz).date()
    base = ("https://api.open-meteo.com/v1/forecast" if (hoy - d).days <= 80
            else "https://archive-api.open-meteo.com/v1/archive")
    url = base + "?" + urllib.parse.urlencode({
        "latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}", "hourly": ",".join(VARIABLES_CLIMA),
        "timezone": cfg["zona_horaria"], "start_date": fecha, "end_date": fecha})
    for intento in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "aves.selvinmejia.com (estacion de aves)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                datos = json.load(r)
            break
        except Exception as e:
            if intento == 2:
                log(f"   (sin clima para {fecha}: {e})")
                return None
            time.sleep(3 * (intento + 1))
    horas = (datos.get("hourly") or {})
    tiempos = horas.get("time") or []
    if not tiempos:
        return None
    clima = {"lat": round(lat, 2), "lon": round(lon, 2), "fuente": "open-meteo",
             # completo: el día ya había terminado cuando se consultó (si no, lo que falta es pronóstico)
             "completo": d < hoy}
    for var, clave in VARIABLES_CLIMA.items():
        serie = [None] * 24
        for t_, v in zip(tiempos, horas.get(var) or []):
            try:
                h = int(t_[11:13])
            except (ValueError, IndexError):
                continue
            if t_[:10] == fecha and 0 <= h < 24 and v is not None:
                serie[h] = round(float(v), 1) if clave != "codigo" else int(v)
        clima[clave] = serie
    return clima if any(x is not None for x in clima["temp"]) else None


def poner_clima(dia: dict, cfg: dict) -> bool:
    """Agrega (o completa) el clima del día. Uno que se consultó a medio día se vuelve a pedir al cerrarse."""
    viejo = dia.get("clima")
    if viejo and viejo.get("completo"):
        return False
    nuevo = clima_del_dia(dia["fecha"], *lugar_principal(dia, cfg), cfg)
    if not nuevo:
        return False
    dia["clima"] = nuevo
    return True


def rellenar_clima(cfg: dict, maximo: int = 40):
    """Días sin clima (o con clima de cuando todavía no terminaban): se completan de a poco."""
    hechos = 0
    for ruta in sorted(DIAS.glob("*.json"), reverse=True):
        if hechos >= maximo:
            break
        dia = json.loads(ruta.read_text(encoding="utf-8"))
        if (dia.get("clima") or {}).get("completo"):
            continue
        if poner_clima(dia, cfg):
            guardar_dia(dia)
            log(f"   clima agregado a {dia['fecha']}")
        hechos += 1


def actualizar_estaciones(fuente) -> dict:
    """Guarda en data/estaciones.json el nombre de cada estación invitada (público) y devuelve la última ubicación
    de cada una (privada, no se guarda): {id: (lat, lon)}."""
    if not isinstance(fuente, FuenteWorker):
        return {}
    try:
        with fuente._pedir("GET", "/api/admin/estaciones") as r:
            lista = json.load(r).get("estaciones", [])
    except Exception as e:
        log(f"   (no pude leer las estaciones invitadas: {e})")
        return {}
    publico = {x["id"]: {"nombre": x["nombre"], "desde": (x.get("creada") or "")[:10], "activa": x.get("activa", True),
                         **{k: x[k] for k in ("emoji", "frase", "foto") if x.get(k)}}  # su perfil, si lo llenó en /sumate/
               for x in lista}
    viejo = json.loads(ESTACIONES.read_text(encoding="utf-8")) if ESTACIONES.is_file() else {}
    if publico and publico != viejo:
        ESTACIONES.write_text(json.dumps(publico, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {x["id"]: p for x in lista if (p := leer_ubicacion(x.get("ubicacion") or "")) is not None}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fuente", choices=["worker", "carpeta"], default="worker")
    ap.add_argument("--carpeta", type=Path, help="carpeta con bloques (modo carpeta)")
    ap.add_argument("--clips", type=Path, default=RAIZ / "site" / "clips", help="dónde dejar los clips (modo carpeta)")
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--borrar", action="store_true", help="borrar el audio crudo apenas se procesa")
    ap.add_argument("--anotar", type=Path, help="anotar en este archivo los bloques procesados (para borrarlos después)")
    ap.add_argument("--borrar-de", type=Path, help="solo borrar los bloques listados en este archivo y salir")
    ap.add_argument("--fecha", help="procesar solo esta fecha (AAAA-MM-DD)")
    ap.add_argument("--solo-dias-cerrados", action="store_true",
                    help="solo días que ya terminaron (la corrida de medianoche); el audio de hoy espera")
    ap.add_argument("--solo-estaciones", action="store_true",
                    help="solo actualizar data/estaciones.json (nombre, emoji y frase de las invitadas) y salir")
    args = ap.parse_args(argv)

    cfg = leer_config(args.config)
    tz = ZoneInfo(cfg["zona_horaria"])
    if args.fuente == "worker":
        url, token = os.environ.get("AVES_URL"), os.environ.get("AVES_ADMIN_TOKEN")
        if not url or not token:
            sys.exit("Faltan AVES_URL y AVES_ADMIN_TOKEN")
        fuente = FuenteWorker(url, token)
    else:
        if not args.carpeta:
            sys.exit("--carpeta es obligatorio en modo carpeta")
        fuente = FuenteCarpeta(args.carpeta, tz, args.clips)

    if args.borrar_de:
        claves = [c for c in args.borrar_de.read_text().split() if c] if args.borrar_de.is_file() else []
        for c in claves:
            fuente.borrar(c)
        log(f"Borrados {len(claves)} bloques ya guardados en el diario.")
        return

    def listo(claves):
        if args.borrar:
            for c in claves:
                fuente.borrar(c)
        if args.anotar and claves:
            with open(args.anotar, "a") as f:
                f.write("\n".join(claves) + "\n")

    ubic_invitadas = actualizar_estaciones(fuente)
    if args.solo_estaciones:
        log("Estaciones invitadas al día.")
        return
    pendientes = fuente.pendientes()
    if args.fecha:
        pendientes = {k: v for k, v in pendientes.items() if k == args.fecha}
    if args.solo_dias_cerrados:
        hoy = datetime.now(tz).date().isoformat()
        pendientes = {k: v for k, v in pendientes.items() if k < hoy}
    if not pendientes:
        log("No hay audio pendiente.")
        rellenar_clima(cfg)
        return
    bn = BirdNET(cfg)
    for fecha in sorted(pendientes):
        procesar_fecha(fecha, sorted(pendientes[fecha]), fuente, bn, cfg, tz, listo, ubic_invitadas=ubic_invitadas)
    rellenar_rareza(bn)
    rellenar_clima(cfg)


if __name__ == "__main__":
    main()
