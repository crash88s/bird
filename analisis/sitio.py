#!/usr/bin/env python3
"""Genera el sitio estático del diario (carpeta site/) a partir de data/dias/*.json.

No necesita BirdNET: solo lee los JSON del diario. Uso:
  python analisis/sitio.py [--salida site] [--datos data/dias]
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent

DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
A_TONICA = {"águila", "aura", "ave", "ánade", "ánsar", "ara", "alca", "ánima"}  # el/un aunque sean femeninas
FEMENINAS = {"perdiz", "codorniz"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]

# ---- idioma: el sitio se genera dos veces, en español (/) y en inglés (/en/)
IDIOMA = ["es"]


def t(es: str, en: str) -> str:
    """El texto en el idioma de la pasada actual."""
    return en if IDIOMA[0] == "en" else es


def u(ruta: str) -> str:
    """Enlace interno a una página, con el prefijo del idioma (los archivos estáticos no lo llevan)."""
    return ("/en" + ruta) if IDIOMA[0] == "en" else ruta


def plural(n: int, es1: str, esn: str, en1: str, enn: str) -> str:
    return t(es1 if n == 1 else esn, en1 if n == 1 else enn)

e = html.escape
ACTUAL = ' aria-current="page"'

def _icono(cuerpo: str) -> str:
    return ('<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round">{cuerpo}</svg>')


ICONOS = {
    "mic": _icono('<rect x="9" y="3" width="6" height="11" rx="3"/>'
                  '<path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/>'),
    "nube": _icono('<path d="M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 8.5a4.5 4.5 0 0 1-.5 9.5"/>'
                   '<path d="M12 12v8M9 15l3-3 3 3"/>'),
    "onda": _icono('<path d="M3 12h1.5M7 8.5v7M10.5 5v14M14 9v6M17.5 6.5v11M21 12h-.5"/>'),
    "libro": _icono('<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5z"/>'
                    '<path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19v-3M9 7.5h6M9 11h4"/>'),
    "papelera": _icono('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>'),
    "voz": _icono('<circle cx="10" cy="8" r="3.5"/><path d="M3.5 20c.8-3.5 3.3-5.5 6.5-5.5s5.7 2 6.5 5.5"/>'
                  '<path d="M4 3.5 20 19.5"/>'),
    "pin": _icono('<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/>'
                  '<circle cx="12" cy="10" r="2.3"/>'),
    "candado": _icono('<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5v-3a4 4 0 0 1 8 0v3M12 14.5V17"/>'),
    "mapa": _icono('<path d="M9 4 3.5 6v14L9 18l6 2 5.5-2V4L15 6zM9 4v14M15 6v14"/>'),
    "ojo": _icono('<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/>'
                  '<circle cx="12" cy="12" r="2.8"/><path d="M4 20 20 4"/>'),
}


ICONO_COMPARTIR = _icono('<path d="M12 15V3.5M7.5 8 12 3.5 16.5 8"/><path d="M6 11.5H5a1.5 1.5 0 0 0-1.5 1.5v6A1.5 1.5 0 0 0 5 20.5h14a1.5 1.5 0 0 0 1.5-1.5v-6a1.5 1.5 0 0 0-1.5-1.5h-1"/>')


def boton_compartir(texto: str, url: str | None = None, titulo: str | None = None, mini: bool = False) -> str:
    """Compartir (en el celular abre el menú del teléfono; en la compu, un menú con WhatsApp, Facebook, X y copiar el
    enlace: ver app.js). Sin `url` comparte la página; con `url`, esa (p. ej. la ficha de un ave desde la lista)."""
    extra = (f' data-url="{e(url)}"' if url else "") + (f' data-titulo="{e(titulo)}"' if titulo else "")
    if titulo:
        extra += f' aria-label="{t("Compartir", "Share")}: {e(titulo)}"'
    return (f'<button type="button" class="compartir{" mini" if mini else ""}" data-compartir data-texto="{e(texto)}"{extra}'
            f' aria-haspopup="menu">{ICONO_COMPARTIR}<span>{t("Compartir", "Share")}</span></button>')


def boton_megusta(esp: dict, mini: bool = False) -> str:
    """«Me gusta» (pulgar arriba) de un ave: en su ficha, en cada ave de Hoy y Especies, en la portada y en el resumen.
    Lo maneja app.js (/api/megusta); el navegador recuerda a qué aves ya les diste. El chico muestra solo el número."""
    texto = "" if mini else f'<span class="megusta-txt">{t("Me gusta", "Like")}</span>'
    return (f'<button type="button" class="megusta{" mini" if mini else ""}" data-especie="{e(esp["slug"])}" '
            f'aria-pressed="false" aria-label="{t("Me gusta", "Like")}: {e(esp["nombre"])}" '
            f'title="{t("Me gusta esta ave", "I like this bird")}">{ICONO_PULGAR}{texto}<span class="megusta-n" hidden></span></button>')


def compartir_ave(esp: dict) -> str:
    """«Me gusta» y Compartir de cada ave (en Hoy y en Especies): comparte su ficha, con su foto al pegar el enlace."""
    return boton_megusta(esp, mini=True) + boton_compartir(t(f'{esp["nombre"]} ({esp["cientifico"]}), escuchada por la estación del Diario de Aves en Guatemala.',
                             f'{esp["nombre"]} ({esp["cientifico"]}), heard by the Bird Diary station in Guatemala.'),
                           url=u("/especie/" + esp["slug"] + "/"), titulo=esp["nombre"], mini=True)


ICONO_MICRO = _icono('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0"/>'
                     '<path d="M12 17.5V21"/><path d="M8.5 21h7"/>')
ICONO_ESTRELLA = _icono('<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>')
ICONO_PULGAR = _icono('<path d="M7 10.5V20H4.5a1 1 0 0 1-1-1v-7.5a1 1 0 0 1 1-1z"/>'
                      '<path d="M7 10.5 10.6 3.6a2.2 2.2 0 0 1 3.4 2.2l-.7 3.9h5.3a2 2 0 0 1 2 2.4l-1.3 6.2A2.2 2.2 0 0 1 17.1 20H7"/>')
ICONO_CORAZON = _icono('<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>')
PAYPAL = "https://www.paypal.com/paypalme/crash88s"  # mismo enlace que analizador.selvinmejia.com
ICONO_GLOBO = _icono('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9'
                     'c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>')
ICONO_TEMA = {
    "auto": _icono('<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17a8.5 8.5 0 0 0 0-17z" fill="currentColor"/>'),
    "claro": _icono('<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4'
                    'M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>'),
    "oscuro": _icono('<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"/>'),
}
for _k, _v in ICONO_TEMA.items():
    ICONO_TEMA[_k] = _v.replace("<svg ", f'<svg class="i-{_k}" ', 1)


# el quetzal, ave nacional de Guatemala (dibujo propio; los colores cambian con el tema en estilo.css)
# el bosque nuboso del encabezado del panel: lomas, neblina y una bandada (la última loma toma el color de la página)
PANEL_BOSQUE = (
    '<svg class="pn-bosque" viewBox="0 0 1440 220" preserveAspectRatio="none" aria-hidden="true">'
    '<path fill="#2c7350" d="M0 150C120 120 210 60 330 74c90 10 150 58 250 50 130-10 190-92 320-88 120 4 190 78 300 74 100-4 170-46 240-60v170H0z"/>'
    '<path fill="#e9dfae" opacity=".16" d="M0 142c200-26 380 20 620 6 260-14 420-40 820-8v26c-380-22-560 6-820 16-250 10-420-26-620-6z"/>'
    '<path fill="#1b553a" d="M0 176c150-40 260-56 420-34 170 24 270 26 430-2 190-34 370-28 590 14v66H0z"/>'
    '<path class="pn-loma" d="M0 206c210-30 400-26 640-10 260 16 500-22 800 2v22H0z"/></svg>'
    '<svg class="pn-bandada" viewBox="0 0 200 90" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M12 40q8-9 15 0q7-9 15 0M62 18q9-10 17 0q8-10 17 0M112 46q6-7 12 0q6-7 12 0M152 24q7-8 13 0q6-8 13 0M86 72q5-6 10 0q5-6 10 0"/></svg>')
AVE_SVG = ('<svg class="quetzal" viewBox="0 0 64 64" aria-hidden="true"><g transform="translate(3 -2.5)">'
           '<path class="q-cola1" d="M31 43C27 50 20 54.5 12 56 7.5 56.9 4.2 59.2 2.6 63 7.8 59.8 13.6 60 19.8 58.4 '
           '27 56.4 31.8 51 34.6 45Z"/>'
           '<path class="q-cola2" d="M33.6 45.2C31.6 52.4 27 58 20.4 61.2 17.8 62.4 16 63.6 14.8 65 20 63.4 24.8 62.8 '
           '28.8 60 33.8 56.6 36.2 51.2 36.6 46Z"/>'
           '<path class="q-cuerpo" d="M37 21C30.4 25 28.4 33.6 30.4 41.6 32 46.6 37 48.2 41 45.6 46.6 42 48.6 32.6 '
           '46.6 24.4Z"/>'
           '<path class="q-pecho" d="M46.7 27.4C47.8 34.6 45.7 41.6 41 45.5 38.4 47.3 35.3 47.1 33.5 44.8 39.6 43 '
           '44.3 36.4 46.7 27.4Z"/>'
           '<path class="q-ala" d="M37.6 23.6C32.4 28.8 31.4 37 33.3 44.2 35.8 41 38.9 34.4 39.5 26.2Z"/>'
           '<path class="q-brillo" d="M38.2 27C36.6 31.6 35.6 36.4 35.4 40.6 37.2 37.4 38.6 32.8 38.2 27Z"/>'
           '<circle class="q-cabeza" cx="42.6" cy="17.4" r="8"/>'
           '<path class="q-cresta" d="M34.6 15.8C34.2 12.6 35.6 10.2 38 9.4 39 7.2 41.6 6.2 43.8 6.8 46 5.9 48.8 7 '
           '49.9 9.2 51.9 10.2 52.6 12.6 52 14.4 51.8 15.6 51.3 16.6 50.6 17.2 49.8 13.6 46.4 11.4 42.4 11.6 39.2 11.8 '
           '36.6 13.4 34.6 15.8Z"/>'
           '<path class="q-pico" d="M49.8 16.8 54.8 18.6 49.6 20.4Z"/>'
           '<circle class="q-ojo" cx="45.6" cy="16.4" r="1.9"/><circle class="q-luz" cx="46.2" cy="15.8" r=".6"/>'
           '</g></svg>')


# --------------------------------------------------------------------------- texto


def slug(cientifico: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", cientifico.lower()).strip("-")


def fecha_larga(d: date) -> str:
    return t(f"{DIAS_SEMANA[d.weekday()].capitalize()} {d.day} de {MESES[d.month - 1]} de {d.year}",
             f"{WEEKDAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}, {d.year}")


def fecha_corta(d: date, anio: bool = False) -> str:
    return t(f"{d.day} de {MESES[d.month - 1]}" + (f" de {d.year}" if anio else ""),
             f"{MONTHS[d.month - 1]} {d.day}" + (f", {d.year}" if anio else ""))


def hora(seg: float) -> str:
    seg = int(seg)
    return f"{seg // 3600}:{seg % 3600 // 60:02d}"


def hhmm(texto: str) -> str:
    h, m = texto.split(":")
    return f"{int(h)}:{m}"


def duracion(seg: float) -> str:
    minutos = int(round(seg / 60))
    h, m = divmod(minutos, 60)
    if h and m:
        return f"{h} h {m} min"
    return f"{h} h" if h else f"{m} min"


def miles(n: int) -> str:
    if IDIOMA[0] == "en":
        return f"{n:,}"
    return f"{n:,}".replace(",", " ") if n >= 10000 else str(n)


def en_frase(nombre: str) -> str:
    """'Reinita de Wilson' -> 'reinita de Wilson' (minúsculas salvo nombres propios tras 'de')."""
    palabras = nombre.split(" ")
    out = []
    for i, w in enumerate(palabras):
        if i > 0 and palabras[i - 1].lower() in ("de", "del") and w[:1].isupper():
            out.append(w)
        else:
            out.append(w[:1].lower() + w[1:])
    return " ".join(out)


def articulo(esp: dict, definido: bool = False) -> str:
    forzado = esp.get("articulo")
    primera = esp["nombre"].split(" ")[0].lower()
    if forzado in ("un", "una"):
        fem = forzado == "una"
    else:
        fem = primera.endswith("a") or primera in FEMENINAS
    if primera in A_TONICA:
        fem = False
    if definido:
        return "la" if fem else "el"
    return "una" if fem else "un"


def con_articulo(esp: dict, definido: bool = False) -> str:
    if IDIOMA[0] == "en":
        nombre = esp["nombre"]
        if definido:
            return f"the {nombre}"
        return ("an " if nombre[:1].lower() in "aeiou" else "a ") + nombre
    # el nombre va igual que en todo el sitio, con mayúscula en cada palabra ("el Tordo Cantor")
    return f"{articulo(esp, definido)} {esp['nombre']}"


def sin_tildes(texto: str) -> str:
    """Para buscar sin importar tildes ni mayúsculas: "Colibrí" -> "colibri"."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def nombre_en_frase(nombre: str) -> str:
    return nombre  # igual que en el resto del sitio (antes iba en minúsculas dentro de las frases)


def enumerar(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + t(" y ", " and ") + items[-1]


# --------------------------------------------------------------------------- datos


def zona_publica(lat: float, lon: float, metros: float) -> tuple[float, float]:
    """Centro del cuadro de ~`metros` que contiene el punto: el mapa público nunca muestra el punto exacto."""
    paso_lat = metros / 111_320
    paso_lon = metros / (111_320 * max(0.2, math.cos(math.radians(lat))))
    return (round((math.floor(lat / paso_lat) + 0.5) * paso_lat, 4),
            round((math.floor(lon / paso_lon) + 0.5) * paso_lon, 4))


class Estacion:
    def __init__(self, cfg: dict, locales: dict, dir_dias: Path, fotos: dict | None = None,
                 ahora: datetime | None = None, sonidos: dict | None = None, nombres_en: dict | None = None):
        self.cfg = cfg
        self.nombres_en = nombres_en or {}
        self.ahora = (ahora or datetime.now(timezone.utc)).astimezone(ZoneInfo(cfg["zona_horaria"]))
        self.locales = {k: v for k, v in locales.items() if not k.startswith("_")}
        self.fotos = {k: v for k, v in (fotos or {}).items() if v.get("archivo")}
        self.sonidos = {k: v for k, v in (sonidos or {}).items() if v.get("archivo")}
        self.tz = ZoneInfo(cfg["zona_horaria"])
        crudos = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(dir_dias.glob("*.json"))]
        # estaciones invitadas (/sumate/): {id: {"nombre": …}}, lo escribe analisis/diario.py
        archivo_est = dir_dias.parent / "estaciones.json"
        self.invitadas = json.loads(archivo_est.read_text(encoding="utf-8")) if archivo_est.is_file() else {}
        # estaciones de prueba (config.json "estaciones_prueba"): no cuentan en nada, ni su audio ni lo que escucharon
        pruebas = set(cfg.get("estaciones_prueba") or [])
        self.invitadas = {k: v for k, v in self.invitadas.items() if k not in pruebas}
        for dia in crudos:
            quitar_estaciones(dia, pruebas)
        # Las "muy raras" (casi imposibles ahí, según BirdNET) necesitan más pruebas. Entran al diario si alguna vez
        # tuvieron (a) una detección de 85 % o más, o (b) tres detecciones de 70 % o más en momentos distintos (al menos
        # 15 minutos entre la primera y la última, sumando todos los días): un ruido que se repite en un solo instante
        # no cuenta como tres pruebas. Una vez verificada, la especie cuenta como cualquier otra.
        self.umbral_muy_rara = float(cfg.get("confianza_muy_rara", 0.85))
        self.repetidas_muy_rara = (int(cfg.get("muy_rara_repeticiones", 3)), float(cfg.get("muy_rara_confianza_repetida", 0.70)))
        momentos: dict[str, list] = {}
        for d in crudos:
            base = date.fromisoformat(d["fecha"]).toordinal() * 86400
            for c, x in d.get("especies", {}).items():
                momentos.setdefault(c, []).extend((base + det[0], det[1]) for det in x.get("detecciones") or [])

        def verificada(dets: list) -> str | None:
            """El día (ISO) en que juntó las pruebas, o None. Ese es el día en que entra al diario: así una especie que
            se confirma hoy se anuncia hoy, y no aparece «descubierta» semanas atrás ni corre los números de las demás."""
            n, minimo = self.repetidas_muy_rara
            fuertes = []
            for seg, conf in sorted(dets):
                if conf >= minimo:
                    fuertes.append(seg)
                if conf >= self.umbral_muy_rara or (conf >= minimo and len(fuertes) >= n and seg - fuertes[0] >= 15 * 60):
                    return date.fromordinal(int(seg // 86400)).isoformat()
            return None

        self.verificadas = {c: dia_ for c, dets in momentos.items() if (dia_ := verificada(dets))}
        self._ultimo_lugar = None  # (punto, nombre) del último bloque con ubicación, para los días sin ninguna
        self.dias = []
        for d in crudos:
            self.dias.append(self._resumir(d))
            if d.get("lugares"):
                i = self.dias[-1]["ultimo_lugar"]
                i = min(i, len(d["lugares"]) - 1)
                nombres = d.get("lugares_nombres") or []
                self._ultimo_lugar = (d["lugares"][i], nombres[i] if i < len(nombres) else None)
        self.dias.sort(key=lambda d: d["fecha"])
        self._vida()
        self._red()

    def _especie(self, cientifico: str, oficial: str) -> dict:
        loc = self.locales.get(cientifico, {})
        foto = self.fotos.get(cientifico)
        # nombre: el de Guatemala si lo hay; si no, el de iNaturalist (español de América); si no, el de BirdNET.
        # Todos con mayúscula inicial en cada palabra, como los de BirdNET (iNaturalist los trae en minúscula)
        # BirdNET marca algunos grupos de subespecies entre paréntesis ("Pibí Tropical (grupo cinereus)"): no va
        oficial = re.sub(r"\s*\([^)]*\)\s*$", "", oficial or "") or oficial
        nombre = nombre_titulo(loc.get("nombre") or (foto or {}).get("nombre_inat") or oficial)
        oficial = nombre_titulo(oficial)
        if IDIOMA[0] == "en":  # en inglés: el nombre común de BirdNET; el de aquí, como dato local
            nombre_en = self.nombres_en.get(cientifico, nombre)
            oficial = f"Locally “{loc['nombre']}”" if loc.get("nombre") else nombre_en
            nombre = nombre_en
        return {"cientifico": cientifico, "slug": slug(cientifico), "oficial": oficial,
                "nombre": nombre, "articulo": loc.get("articulo"), "foto": foto,
                "sonido": self.sonidos.get(cientifico)}

    def _lugar_de_cada_hora(self, dia: dict):
        """Para las detecciones de bloques que llegaron sin ubicación (el GPS no respondió): el lugar del bloque
        con ubicación más cercano en el tiempo; si el día no tuvo ninguna, el último lugar conocido de la estación."""
        de_invitada = dia.get("lugar_estacion") or {}
        propios = [i for i in range(len(dia.get("lugares") or [])) if str(i) not in de_invitada]
        if not propios and self._ultimo_lugar:  # solo hay lugares de invitadas (o ninguno): el último de la principal
            dia.setdefault("lugares", []).append(list(self._ultimo_lugar[0]))
            nombres = dia.setdefault("lugares_nombres", [])
            nombres += [None] * (len(dia["lugares"]) - 1 - len(nombres)) + [self._ultimo_lugar[1]]
            i_ = len(dia["lugares"]) - 1
            return lambda seg: i_
        marcas = []
        for b, i in (dia.get("bloque_lugar") or {}).items():
            if i is None:
                continue
            try:
                t0 = datetime.strptime(b[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(self.tz)
            except ValueError:
                continue
            marcas.append((t0.hour * 3600 + t0.minute * 60 + t0.second + 300, i))  # la mitad del bloque
        if not marcas:
            return (lambda seg: propios[0]) if propios else None
        return lambda seg: min(marcas, key=lambda m: abs(m[0] - seg))[1]

    def _resumir(self, dia: dict) -> dict:
        especies = []
        lugar_para = self._lugar_de_cada_hora(dia)
        for cientifico, datos in dia["especies"].items():
            dets = sorted(datos["detecciones"])
            if not dets:
                continue
            horas = [0] * 24
            por_lugar: dict[int, int] = {}
            por_estacion: dict[str, int] = {}  # "" = la principal
            primera_de: dict[str, float] = {}  # a qué hora la oyó primero cada estación
            de_invitada = dia.get("lugar_estacion") or {}
            for det in dets:
                horas[min(23, int(det[0] // 3600))] += 1
                i = det[2] if len(det) > 2 and det[2] is not None else (lugar_para(det[0]) if lugar_para else None)
                if i is not None:
                    por_lugar[i] = por_lugar.get(i, 0) + 1
                k = de_invitada.get(str(i), "") if i is not None else ""
                por_estacion[k] = por_estacion.get(k, 0) + 1
                primera_de.setdefault(k, det[0])
            # quién grabó el mejor canto: diario.py lo anota desde el 21 dic 2026; antes, la detección que coincide
            mejor = datos.get("mejor")
            if mejor:
                quien = mejor.get("estacion")
                if quien is None and de_invitada:
                    cerca = [d for d in dets if len(d) > 2 and d[2] is not None and abs(d[0] - mejor["seg"]) < 2]
                    if cerca:
                        quien = de_invitada.get(str(min(cerca, key=lambda d: abs(d[1] - mejor["confianza"]))[2]))
                mejor = {**mejor, "estacion": quien or None,
                         "estacion_nombre": self.nombre_invitada(quien) if quien else None}
            esp = self._especie(cientifico, datos["nombre_oficial"])
            esp.update({
                "n": len(dets), "primera": dets[0][0], "ultima": dets[-1][0],
                "conf_max": max(d[1] for d in dets), "horas": horas, "mejor": mejor,
                "por_lugar": por_lugar,
                # estaciones invitadas que la oyeron (id -> detecciones y primera hora) y quién la oyó primero
                "estaciones": {k: {"n": n, "primera": primera_de[k]} for k, n in por_estacion.items() if k},
                "primera_estacion": next(iter(primera_de)) or None,
                "primera_estacion_nombre": self.nombre_invitada(next(iter(primera_de))) if next(iter(primera_de)) else None,
                "invitadas": [self.nombre_invitada(k) for k in sorted(por_estacion, key=lambda k: -por_estacion[k]) if k],
                "ids_invitadas": [k for k in sorted(por_estacion, key=lambda k: -por_estacion[k]) if k],
                "solo_invitadas": "" not in por_estacion,
                "geo": datos.get("geo"),  # qué tan esperable era ahí esa semana (modelo geográfico de BirdNET)
            })
            muy_rara = esp["geo"] is not None and esp["geo"] < NIVELES[0][0]
            if muy_rara and cientifico not in self.verificadas:
                continue  # muy rara y nunca con 85 % o más: casi seguro un error de BirdNET (ni como visita fugaz)
            # muy rara y todavía sin pruebas ese día: se muestra, pero como señal previa (no es su descubrimiento)
            esp["previa"] = self.verificadas[cientifico] if muy_rara and dia["fecha"] < self.verificadas[cientifico] else None
            esp["confirmada"] = (esp["n"] >= 2 or esp["conf_max"] >= self.cfg["confianza_sola"]
                                 or (muy_rara and dia["fecha"] == self.verificadas[cientifico]))
            especies.append(esp)
        confirmadas = sorted((x for x in especies if x["confirmada"]), key=lambda x: x["primera"])
        # visitas fugaces: sin las "muy raras", porque una sola detección de un ave casi imposible aquí suele ser
        # un error de BirdNET (si de verdad anda por ahí, la vuelve a oír y entra confirmada)
        posibles = sorted((x for x in especies if not x["confirmada"]
                           and not (x.get("geo") is not None and x["geo"] < NIVELES[0][0])), key=lambda x: x["primera"])
        horas_grabadas = set()
        fin_ultimo = 0.0
        bloque_s = int(self.cfg.get("telefono", {}).get("bloque_s", 600))
        for b in dia["bloques"]:
            t = datetime.strptime(b[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(self.tz)
            horas_grabadas.add(t.hour)
            fin_ultimo = max(fin_ultimo, t.hour * 3600 + t.minute * 60 + t.second + bloque_s)
        # el día sigue "en curso" si se publica antes de que termine el horario de grabación
        h_fin, m_fin = (int(x) for x in self.cfg["horario"]["fin"].split(":"))
        en_curso = (dia["fecha"] == self.ahora.date().isoformat()
                    and self.ahora.hour * 60 + self.ahora.minute < h_fin * 60 + m_fin + 30)
        if en_curso:  # un bloque cortado no llega más allá de "ahora"
            fin_ultimo = min(fin_ultimo, self.ahora.hour * 3600 + self.ahora.minute * 60)
        return {
            "fecha": dia["fecha"], "d": date.fromisoformat(dia["fecha"]),
            "confirmadas": confirmadas, "posibles": posibles,
            "segundos": dia.get("segundos_grabados", 0), "bloques": len(dia["bloques"]),
            "horas_grabadas": sorted(horas_grabadas),
            "lugares": dia.get("lugares", []),
            "lugares_nombres": [x for x in dict.fromkeys(dia.get("lugares_nombres") or []) if x],
            "nombres_por_lugar": dia.get("lugares_nombres") or [],
            "ultimo_lugar": (dia.get("bloque_lugar") or {}).get(max(dia.get("bloque_lugar") or {"": 0})) or 0,
            "lugar_final": self._lugar_final(dia),
            "en_curso": en_curso,
            "hasta": fin_ultimo,
            "detecciones": sum(x["n"] for x in confirmadas),
            "por_hora": [sum(x["horas"][h] for x in confirmadas) for h in range(24)],
            "especies_por_hora": [sum(1 for x in confirmadas if x["horas"][h]) for h in range(24)],
            "clima": dia.get("clima"),
            "invitadas": [self.nombre_invitada(k) for k in sorted(dia.get("invitadas") or {})],
            "ids_invitadas": sorted(dia.get("invitadas") or {}),
            "seg_invitadas": {k: v.get("segundos", 0) for k, v in (dia.get("invitadas") or {}).items()},
            "lugar_estacion": dia.get("lugar_estacion") or {},
        }

    def _red(self):
        """Cada estación invitada, como protagonista: sus aves, días, horas, descubrimientos, mejores grabaciones,
        logros y su año. Lo usan su página (/estacion/<id>/), la red (/estaciones/), su tarjeta y /sumate/."""
        self.red: dict[str, dict] = {}
        for ident, info in self.invitadas.items():
            r = {"id": ident, "nombre": info.get("nombre") or t("invitada", "guest"), "desde": info.get("desde"),
                 "activa": info.get("activa", True), "emoji": info.get("emoji") or "", "frase": info.get("frase") or "", "foto": info.get("foto") or "",
                 "segundos": 0, "dias_audio": [], "dias_aves": [], "especies": {}, "zona": None,
                 "nocturna": None, "amanecer": None, "max_dia": 0}
            for dia in self.dias:
                if ident in dia["seg_invitadas"]:
                    r["segundos"] += dia["seg_invitadas"][ident]
                    r["dias_audio"].append(dia["fecha"])
                for i, quien in dia["lugar_estacion"].items():
                    nombres = dia["nombres_por_lugar"]
                    if quien == ident and int(i) < len(nombres) and nombres[int(i)]:
                        r["zona"] = nombres[int(i)]
                del_dia = []
                for esp in dia["confirmadas"]:
                    m = (esp.get("estaciones") or {}).get(ident)
                    if not m:
                        continue
                    del_dia.append((esp, m))
                    x = r["especies"].setdefault(esp["cientifico"], {"cientifico": esp["cientifico"], "dias": 0, "n": 0})
                    x["dias"] += 1
                    x["n"] += m["n"]
                    x["ultima"] = dia["fecha"]
                    x.setdefault("primera", dia["fecha"])
                    h = m["primera"] / 3600
                    if (h < 5 or h >= 19) and not r["nocturna"]:
                        r["nocturna"] = (esp["cientifico"], dia["fecha"])
                if del_dia:
                    r["dias_aves"].append(dia["fecha"])
                    r["max_dia"] = max(r["max_dia"], len(del_dia))
                    al_alba = [e_ for e_, m in del_dia if 5 <= m["primera"] / 3600 < 7]
                    if len(al_alba) >= 5 and not r["amanecer"]:
                        r["amanecer"] = (dia["fecha"], len(al_alba))
            r["descubiertas"] = [v for v in self.vida.values() if v.get("descubierta_id") == ident]
            r["grabaciones"] = [v for v in self.vida.values() if (v.get("mejor") or {}).get("estacion") == ident]
            r["racha"] = racha_mas_larga(r["dias_aves"])
            r["logros"] = [dict(l, ganado=bool(l["si"](r))) for l in LOGROS]
            self.red[ident] = r

    def vistosas(self, cientificos) -> list[str]:
        """Las aves para lucir en fotos: solo las que tienen foto, de las más raras a las más comunes, con las palomas y
        tórtolas al final (config.json "fotos_al_final", por género) y nunca las de "fotos_nunca"."""
        nunca = set(self.cfg.get("fotos_nunca") or [])
        al_final = tuple(g + " " for g in self.cfg.get("fotos_al_final") or [])
        cs = [c for c in dict.fromkeys(cientificos) if c in self.vida and self.vida[c].get("foto") and c not in nunca]
        return sorted(cs, key=lambda c: (c.startswith(al_final) if al_final else False,
                                         self.vida[c].get("geo") or 1.0, -self.vida[c]["dias"]))

    def prioridad_foto(self, cientifico: str) -> int:
        """Para el mapa: 0 se luce, 1 mejor al final (palomas), 2 nunca de portada (si hay otra)."""
        if cientifico in (self.cfg.get("fotos_nunca") or []):
            return 2
        return 1 if cientifico.startswith(tuple(g + " " for g in self.cfg.get("fotos_al_final") or []) or ("\0",)) else 0

    def orden_invitada(self, ident: str) -> int:
        """Su lugar fijo en las listas de estaciones (config.json "estaciones_primero"); las demás van después."""
        primero = self.cfg.get("estaciones_primero") or []
        return primero.index(ident) if ident in primero else len(primero)

    def de_invitadas(self, dia: dict) -> list[tuple[dict, dict]]:
        """(ave, invitada) de cada especie que una estación invitada descubrió ese día para el diario."""
        return [(x, self.red[x["primera_estacion"]]) for x in dia["confirmadas"]
                if x["cientifico"] in dia["nuevas"] and x.get("primera_estacion") in self.red]

    def nombre_invitada(self, ident: str) -> str:
        return (self.invitadas.get(ident) or {}).get("nombre") or t("invitada", "guest")

    @staticmethod
    def _lugar_final(dia: dict) -> str | None:
        """Nombre del lugar del último bloque del día (dónde estaba la estación al final)."""
        nombres, por_bloque = dia.get("lugares_nombres") or [], dia.get("bloque_lugar") or {}
        if not por_bloque:
            return None
        i = por_bloque[max(por_bloque)]
        return nombres[i] if i < len(nombres) else None

    @property
    def lugar_actual(self) -> str | None:
        return next((d["lugar_final"] for d in reversed(self.dias) if d["lugar_final"]), None)

    def _vida(self):
        self.vida: dict[str, dict] = {}
        entradas = 0
        for dia in self.dias:
            nuevas = []
            for esp in dia["confirmadas"]:
                v = self.vida.get(esp["cientifico"])
                if v is None:
                    v = self.vida[esp["cientifico"]] = {
                        **{k: esp[k] for k in ("cientifico", "slug", "oficial", "nombre", "articulo", "foto", "sonido")},
                        "primera_fecha": None, "senal_fecha": None, "dias": 0, "detecciones": 0, "mejor": None, "mejor_fecha": None,
                        "horas": [0] * 24,  # todas sus detecciones, por hora del día
                        "por_dia": {},  # fecha -> (detecciones, primera, última)
                    }
                if v["primera_fecha"] is None:
                    if esp["previa"]:
                        v["senal_fecha"] = v["senal_fecha"] or dia["fecha"]  # se oyó, pero aún sin pruebas suficientes
                    else:
                        entradas += 1
                        v.update({
                            "primera_fecha": dia["fecha"], "primera_hora": esp["primera"], "num": entradas,  # n.º de descubrimiento
                            # una estación invitada fue la primera en escucharla en todo el diario
                            "descubierta_id": esp.get("primera_estacion"), "descubierta_por": esp.get("primera_estacion_nombre")})
                        nuevas.append(esp["cientifico"])
                v["dias"] += 1
                v["horas"] = [a + b for a, b in zip(v["horas"], esp["horas"])]
                v["por_dia"][dia["fecha"]] = (esp["n"], esp["primera"], esp["ultima"])
                if esp.get("geo") is not None:
                    v["geo"] = min(v.get("geo") or 1.0, esp["geo"])
                v["detecciones"] += esp["n"]
                # quién la oyó: cada invitada (id) y la principal ("")
                pe = v.setdefault("por_estacion", {})
                de_inv = esp.get("estaciones") or {}
                for k, m_ in de_inv.items():
                    pe[k] = pe.get(k, 0) + m_["n"]
                resto = esp["n"] - sum(m_["n"] for m_ in de_inv.values())
                if resto > 0:
                    pe[""] = pe.get("", 0) + resto
                pm = v.setdefault("por_mes", [0] * 12)
                pm[dia["d"].month - 1] += esp["n"]
                v["ultima_fecha"] = dia["fecha"]
                v["ultima_hora"] = esp["ultima"]
                m = esp["mejor"]
                if m and (v["mejor"] is None or m["confianza"] > v["mejor"]["confianza"]):
                    v["mejor"], v["mejor_fecha"] = m, dia["fecha"]
            dia["nuevas"] = nuevas
            dia["acumuladas"] = entradas
        self.vida = dict(sorted(self.vida.items(), key=lambda kv: kv[1]["num"]))  # en orden de descubrimiento

    # ------------------------------------------------------------------ relato

    def relato(self, dia: dict) -> tuple[str, list[str]]:
        """El texto del día. La frase principal habla de la más escuchada (la misma de la foto de portada)."""
        en = IDIOMA[0] == "en"
        conf = dia["confirmadas"]
        n = len(conf)
        curso = dia["en_curso"]
        hasta = hora(dia["hasta"])
        if dia["segundos"] < 60:
            return (t("Hoy la estación apenas está empezando a grabar.", "The station is just starting to record today.")
                    if curso else t("Hoy la estación casi no grabó.", "The station barely recorded today.")), []
        if n == 0:
            if curso:
                return t(f"Hasta las {hasta} todavía no hemos confirmado ninguna especie.",
                         f"As of {hasta}, we haven't confirmed any species yet."), [t(
                    f"La estación lleva {duracion(dia['segundos'])} de audio hoy. BirdNET lo revisa {self.proxima_revision()}; "
                    "las aves que confirme aparecerán aquí.",
                    f"The station has {duracion(dia['segundos'])} of audio today. BirdNET reviews it {self.proxima_revision()}; "
                    "the birds it confirms will show up here.")]
            extra = [] if not dia["posibles"] else [t(
                "Hubo algunos cantos, pero ninguno con suficiente claridad para estar seguros.",
                "There were some calls, but none clear enough to be sure.")]
            return t("Hoy no pudimos confirmar ninguna especie.", "We couldn't confirm any species today."), extra
        primera = conf[0]
        activa = max(conf, key=lambda x: (x["n"], x["conf_max"]))
        veces = f"{miles(activa['n'])} {plural(activa['n'], 'detección', 'detecciones', 'detection', 'detections')}"
        if n == 1:
            lead = (t(f"Hasta las {hasta} cantó una sola especie: {con_articulo(activa)}, con {veces}.",
                      f"As of {hasta}, only one species has sung: {con_articulo(activa)}, with {veces}.") if curso else
                    t(f"Hoy cantó una sola especie: {con_articulo(activa)}, con {veces}.",
                      f"Only one species sang today: {con_articulo(activa)}, with {veces}."))
        elif curso:
            lead = t(f"Hasta las {hasta} cantaron {n} especies. La más escuchada por ahora es "
                     f"{con_articulo(activa, True)}, con {veces}.",
                     f"As of {hasta}, {n} species have sung. The most heard so far is {con_articulo(activa, True)}, "
                     f"with {veces}.")
        else:
            lead = t(f"Hoy cantaron {n} especies. La más escuchada fue {con_articulo(activa, True)}, con {veces}.",
                     f"{n} species sang today. The most heard was {con_articulo(activa, True)}, with {veces}.")
        resto = []
        if n == 1:
            resto.append(t(f"La escuchamos por primera vez a las {hora(activa['primera'])}.",
                           f"We first heard it at {hora(activa['primera'])}."))
        elif activa is primera:
            resto.append(t(f"Además fue la primera en cantar, a las {hora(primera['primera'])}.",
                           f"It was also the first to sing, at {hora(primera['primera'])}."))
        else:
            resto.append(t(f"La primera fue {con_articulo(primera)}, a las {hora(primera['primera'])}.",
                           f"The first was {con_articulo(primera)}, at {hora(primera['primera'])}."))
        es_primer_dia = self.dias and dia["fecha"] == self.dias[0]["fecha"]
        if es_primer_dia and not curso:
            resto.append(t("Es el primer día de la estación: todo lo que se oyó hoy es nuevo.",
                           "It's the station's first day: everything heard today is new."))
        elif dia["nuevas"] and not es_primer_dia:
            resto.append(t(f"Por primera vez escuchamos {self._nuevas(dia)}.",
                           f"For the first time we heard {self._nuevas(dia)}."))
        raras = sorted((x for x in conf if x.get("geo") is not None and x["geo"] < RARA), key=lambda x: x["geo"])
        if raras:
            resto.append(t(f"Una rareza: {con_articulo(raras[0])}, que casi no se espera aquí en esta época.",
                           f"A rarity: {con_articulo(raras[0])}, hardly expected here at this time of year."))
        if n >= 2 and not curso:
            ultima = max(conf, key=lambda x: x["ultima"])
            if ultima is not primera:
                resto.append(t(f"La última en cantar fue {con_articulo(ultima)}, a las {hora(ultima['ultima'])}.",
                               f"The last to sing was {con_articulo(ultima)}, at {hora(ultima['ultima'])}."))
        rc = resumen_clima(dia, dia["hasta"] / 3600 if curso else None)
        lluvia = frase_lluvia(rc) if rc else None
        if lluvia:
            resto.append(lluvia)
        return lead, resto

    def proxima_revision(self) -> str:
        """Cuándo revisa BirdNET el audio otra vez (el Worker lo pide cada 2 horas, a las horas impares y 7 minutos:
        1:07, 3:07… 23:07 de Guatemala), como frase: "a las…"."""
        h, m = self.ahora.hour, self.ahora.minute
        sig = h if h % 2 == 1 and m < 7 else (h + 1 if h % 2 == 0 else h + 2)
        manana = sig >= 24
        sig %= 24
        h12 = sig % 12 or 12
        es_, en_ = f"{h12}:07 {'a. m.' if sig < 12 else 'p. m.'}", f"{h12}:07 {'a.m.' if sig < 12 else 'p.m.'}"
        return t(f"mañana a la{'s' if h12 != 1 else ''} {es_}", f"tomorrow at {en_}") if manana else \
            t(f"a la{'s' if h12 != 1 else ''} {es_}", f"at {en_}")

    def _nuevas(self, dia: dict) -> str:
        nuevas = [x for x in dia["confirmadas"] if x["cientifico"] in dia["nuevas"]]
        nombres = [con_articulo(x) for x in nuevas[:3]]
        if len(nuevas) > 3:
            nombres.append(t(f"{len(nuevas) - 3} más", f"{len(nuevas) - 3} more"))
        return enumerar(nombres)


# --------------------------------------------------------------------------- piezas HTML


def sol_del_dia(d: date, lat: float, lon: float, tz) -> tuple[float, float] | None:
    """Hora local (en horas, p. ej. 6.1) del amanecer y del atardecer (fórmula de la NOAA, ±2 min)."""
    g = 2 * math.pi / 365 * (d.timetuple().tm_yday - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    x = math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(decl)) - math.tan(la) * math.tan(decl)
    if not -1 <= x <= 1:
        return None  # sol de medianoche o noche polar
    ha = math.degrees(math.acos(x))
    desfase = datetime(d.year, d.month, d.day, 12, tzinfo=tz).utcoffset().total_seconds() / 60
    return ((720 - 4 * (lon + ha) - eq + desfase) / 60, (720 - 4 * (lon - ha) - eq + desfase) / 60)


# --------------------------------------------------------------------------- clima (Open-Meteo)

# códigos WMO del cielo → (español, inglés)
CIELO = [((0,), "despejado", "clear"), ((1,), "casi despejado", "mostly clear"),
         ((2,), "parcialmente nublado", "partly cloudy"), ((3,), "nublado", "overcast"),
         ((45, 48), "con neblina", "foggy"), ((51, 53, 55, 56, 57), "con llovizna", "drizzly"),
         ((61, 66, 80), "con lluvia ligera", "with light rain"), ((63, 81), "lluvioso", "rainy"),
         ((65, 67, 82), "con lluvia fuerte", "with heavy rain"), ((71, 73, 75, 77, 85, 86), "con nieve", "snowy"),
         ((95, 96, 99), "con tormenta", "stormy")]
LLUEVE_MM = 0.2  # desde cuánto una hora cuenta como "con lluvia"


def cielo(codigo: int | None) -> str | None:
    if codigo is None:
        return None
    return next((t(es, en) for cods, es, en in CIELO if codigo in cods), None)


def mm(x: float) -> str:
    return t(f"{x:.1f}".replace(".", ","), f"{x:.1f}")


def resumen_clima(dia: dict, hasta_h: float | None = None) -> dict | None:
    """Temperaturas, cielo típico de día, lluvia total y cuándo llovió (sin contar el pronóstico si `hasta_h`)."""
    c = dia.get("clima")
    if not c or not any(x is not None for x in c.get("temp", [])):
        return None
    tope = 24 if hasta_h is None else max(1, math.ceil(hasta_h))
    temps = [x for x in c["temp"][:tope] if x is not None]
    lluvias = [(h, x) for h, x in enumerate((c.get("lluvia") or [])[:tope]) if x]
    codigos = [x for x in (c.get("codigo") or [])[6:min(19, tope)] if x is not None]
    if not temps:
        return None
    # el cielo "de día": el código más común entre las 6:00 y las 18:00, salvo que haya llovido
    tipico = max(set(codigos), key=lambda k: (codigos.count(k), k)) if codigos else None
    con_lluvia = [h for h, x in lluvias if x >= LLUEVE_MM]
    return {"min": min(temps), "max": max(temps), "cielo": cielo(tipico), "cielo_codigo": tipico,
            "tormenta": any(x in (95, 96, 99) for x in (c.get("codigo") or [])[:tope] if x is not None),
            "lluvia": round(sum(x for _, x in lluvias), 1), "horas_lluvia": con_lluvia,
            "viento": max((x for x in (c.get("viento") or [])[:tope] if x is not None), default=None)}


# íconos del cielo (trazo, con el color del texto; el sol en ámbar y la lluvia en azul por CSS)
_NUBE = '<path d="M7 18h10a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.2 11.1 3.5 3.5 0 0 0 7 18z"/>'
ICONOS_CLIMA = {
    "sol": '<circle class="ic-sol" cx="12" cy="12" r="4"/><path class="ic-sol" d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4"/>',
    "parcial": '<path class="ic-sol" d="M8 2.5v1.5M2.5 8H4M4.1 4.1l1 1M11.9 4.1l-1 1M5.2 10.2A3.2 3.2 0 0 1 10.6 6.7"/>'
               '<path d="M9.5 20.5h8a3.6 3.6 0 0 0 .5-7.15 5.2 5.2 0 0 0-9.7 1.1 3.1 3.1 0 0 0 1.2 6.05z"/>',
    "nube": _NUBE,
    "lluvia": '<path d="M7 15h10a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.2 8.1 3.5 3.5 0 0 0 7 15z"/>'
              '<path class="ic-lluvia" d="M8.5 18l-1 2.5M12.5 18l-1 2.5M16.5 18l-1 2.5"/>',
    "tormenta": '<path d="M7 15h10a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.2 8.1 3.5 3.5 0 0 0 7 15z"/>'
                '<path class="ic-sol" d="M12.5 15.5l-2 3.5h3l-2 3.5"/>',
    "niebla": '<path d="M4 8h16M3 12h18M5 16h14"/>',
}


LUNA_W = '<path d="M15.5 3.5a8.5 8.5 0 1 0 5 13.7A7 7 0 0 1 15.5 3.5z"/>'
ESTRELLAS_W = '<path d="M12 3.5l1.8 4.3 4.6.4-3.5 3 1.1 4.5L12 13.3l-4 2.4 1.1-4.5-3.5-3 4.6-.4z"/>'
COPO_W = '<path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5"/>'


def clima_hasta_ahora(dia: dict) -> dict | None:
    """El clima del día sin el pronóstico de las horas que todavía no pasan (si el día sigue en curso)."""
    return resumen_clima(dia, dia["hasta"] / 3600 if dia.get("en_curso") else None)


def icono_clima(rc: dict) -> str:
    """Un ícono para el día: lluvia o tormenta si llovió; si no, según el cielo."""
    if rc.get("lluvia", 0) >= 1:
        clave = "tormenta" if rc.get("tormenta") else "lluvia"
    else:
        c = rc.get("cielo_codigo")
        clave = ("sol" if c in (0, 1) else "parcial" if c == 2 else "niebla" if c in (45, 48)
                 else "nube" if c is not None else "parcial")
    return f'<svg class="ic-clima" viewBox="0 0 24 24" aria-hidden="true">{ICONOS_CLIMA[clave]}</svg>'


def periodo(h: int) -> str:
    return (t("de madrugada", "before dawn") if h < 6 else t("en la mañana", "in the morning") if h < 12
            else t("por la tarde", "in the afternoon") if h < 18 else t("por la noche", "at night"))


def frase_lluvia(rc: dict) -> str | None:
    if rc["lluvia"] < 1 or not rc["horas_lluvia"]:
        return None
    momentos = list(dict.fromkeys(periodo(h) for h in rc["horas_lluvia"]))
    cuando = enumerar(momentos) if len(momentos) < 4 else t("casi todo el día", "most of the day")
    return t(f"Llovió {cuando} ({mm(rc['lluvia'])} mm).", f"It rained {cuando} ({mm(rc['lluvia'])} mm).")


def linea_clima(rc: dict) -> str:
    partes = [f'{round(rc["min"])}–{round(rc["max"])} °C']
    if rc["cielo"]:
        partes.append(rc["cielo"])
    if rc["lluvia"] >= LLUEVE_MM and rc["horas_lluvia"]:
        a, b = rc["horas_lluvia"][0], rc["horas_lluvia"][-1] + 1
        partes.append(t(f'lluvia {mm(rc["lluvia"])} mm, de {a}:00 a {b}:00',
                        f'rain {mm(rc["lluvia"])} mm, {a}:00 to {b}:00'))
    else:
        partes.append(t("sin lluvia", "no rain"))
    if rc["viento"] is not None:
        partes.append(t(f'viento máx. {round(rc["viento"])} km/h', f'max wind {round(rc["viento"])} km/h'))
    return " · ".join(partes)


def bandas_clima(clima: dict, horas: list[int], xh, banda: float, izq: int, ancho: int, y0: float,
                 ahora_h: float | None) -> tuple[str, float]:
    """Debajo de la gráfica, con el mismo eje de horas: la temperatura (línea, su propia escala) y la
    lluvia (celdas, más azul = más mm). Son paneles aparte, no un segundo eje sobre las barras."""
    temps = [(h, clima["temp"][h]) for h in horas if clima["temp"][h] is not None]
    if len(temps) < 2:
        return "", 0
    alto_t, sep, alto_ll = 40, 8, 12
    lo, hi = min(v for _, v in temps), max(v for _, v in temps)
    if hi - lo < 4:  # escala mínima de 4 °C para que un día parejo no parezca una montaña rusa
        lo, hi = (lo + hi) / 2 - 2, (lo + hi) / 2 + 2
    yt = lambda v: y0 + 12 + (alto_t - 28) * (1 - (v - lo) / (hi - lo))  # deja lugar a los números
    cx = lambda h: xh(h) + banda / 2
    partes = [f'<line class="rejilla" x1="{izq}" x2="{ancho}" y1="{y0 + alto_t:.1f}" y2="{y0 + alto_t:.1f}"/>',
              f'<text class="eje" x="{izq - 8}" y="{y0 + alto_t / 2 + 4:.1f}" text-anchor="end">°C</text>']
    puntos = " ".join(f"{cx(h):.1f},{yt(v):.1f}" for h, v in temps)
    partes.append(f'<polyline class="temp" points="{puntos}"/>')
    # solo el máximo y el mínimo llevan número
    h_max = max(temps, key=lambda p: p[1])
    h_min = min(temps, key=lambda p: p[1])
    for (h, v), clase in ((h_max, "max"), (h_min, "min")):
        partes.append(f'<circle class="temp-punto" cx="{cx(h):.1f}" cy="{yt(v):.1f}" r="3"/>'
                      f'<text class="eje temp-txt" x="{cx(h):.1f}" y="{yt(v) + (-7 if clase == "max" else 15):.1f}" '
                      f'text-anchor="middle">{round(v)}°</text>')
    # lluvia: una celda por hora, más intensa con más mm (tope 4 mm/h)
    y_ll = y0 + alto_t + sep
    partes.append(f'<text class="eje" x="{izq - 8}" y="{y_ll + alto_ll - 2:.1f}" text-anchor="end">mm</text>')
    lluvia = clima.get("lluvia") or [None] * 24
    for h in horas:
        v = lluvia[h]
        x = xh(h) + 1
        if v and v >= 0.1:
            op = 0.25 + 0.75 * min(1, v / 4)
            partes.append(f'<rect class="lluvia" x="{x:.1f}" y="{y_ll:.1f}" width="{banda - 2:.1f}" height="{alto_ll}" '
                          f'rx="2" style="opacity:{op:.2f}"/>')
        else:
            partes.append(f'<rect class="seco" x="{x:.1f}" y="{y_ll + alto_ll / 2 - 1:.1f}" width="{banda - 2:.1f}" height="2" rx="1"/>')
    total = alto_t + sep + alto_ll
    if ahora_h is not None and ahora_h < horas[-1] + 1:  # lo que falta del día es pronóstico: más tenue
        partes.append(f'<rect class="futuro" x="{xh(ahora_h):.1f}" y="{y0:.1f}" width="{ancho - xh(ahora_h):.1f}" '
                      f'height="{total}"/>')
    return "".join(partes), total


def grafica_horas(dia: dict, sol: tuple[float, float] | None = None, horario: tuple[int, int] = (0, 24)) -> str:
    """Columnas: detecciones por hora, con la foto del ave que más cantó en cada hora, sobre el día y la
    noche, y marcando las horas en que la estación no grababa (para no confundirlas con silencio)."""
    datos = dia["por_hora"]
    grabadas = set(dia["horas_grabadas"])
    con_algo = [h for h in range(24) if datos[h]] + dia["horas_grabadas"]
    h0 = min([horario[0]] + con_algo)  # el horario de grabación completo (24 h: de 0:00 a 24:00)
    h1 = max([horario[1] - 1] + con_algo)
    horas = list(range(h0, h1 + 1))
    maximo = max([datos[h] for h in horas] + [1])
    paso = _paso_bonito(maximo)
    tope = paso * (maximo // paso + 1)  # siempre un escalón arriba del máximo: la barra más alta respira
    # arriba: los soles; aire: espacio sobre la barra más alta para su foto y su número
    ancho, alto, izq, abajo, arriba, aire = 640, 256, 30, 26, 26, 40
    banda = (ancho - izq) / len(horas)
    barra = min(22, banda - 6)
    base = alto - abajo
    y = lambda v: arriba + aire + (base - arriba - aire) * (1 - v / tope)
    xh = lambda hh: izq + (hh - h0) * banda  # borde izquierdo de la hora hh (admite fracciones)
    en_curso = bool(dia.get("en_curso"))
    ahora_h = dia["hasta"] / 3600 if en_curso else None
    limite = math.ceil(ahora_h) if en_curso else 24  # lo que todavía no pasa no es "sin grabar"
    # quién cantó cada hora (para la foto de la columna y el detalle al pasar el mouse)
    por_hora = {h: sorted(((x["horas"][h], x) for x in dia["confirmadas"] if x["horas"][h]),
                          key=lambda par: -par[0]) for h in horas}
    clima = dia.get("clima")
    svg_clima, alto_clima = (bandas_clima(clima, horas, xh, banda, izq, ancho, alto + 12, ahora_h)
                             if clima and clima.get("temp") else ("", 0))
    alto_total = alto + (alto_clima + 16 if alto_clima else 0)
    partes = [f'<svg class="grafica" viewBox="0 0 {ancho} {alto_total}" role="img" '
              f'aria-label="{t("Detecciones por hora", "Detections per hour")}">'
              '<defs><pattern id="rayado" width="7" height="7" patternUnits="userSpaceOnUse" '
              'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="7" class="raya"/></pattern>'
              '<clipPath id="redondo" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5"/></clipPath>'
              '<linearGradient id="alba"><stop offset="0" class="g-noche"/><stop offset="1" class="g-dia"/></linearGradient>'
              '<linearGradient id="ocaso"><stop offset="0" class="g-dia"/><stop offset="1" class="g-noche"/></linearGradient>'
              '</defs>']
    # noche: antes del amanecer y después del atardecer, con su crepúsculo (media hora que se aclara)
    lunas = []
    if sol:
        sale, pone = sol
        crep = 0.5
        if sale > h0:
            fin_noche = max(h0, sale - crep)
            partes.append(f'<rect class="noche" x="{izq}" y="{arriba}" width="{max(0, xh(fin_noche) - izq):.1f}" '
                          f'height="{base - arriba}"/>'
                          f'<rect fill="url(#alba)" x="{xh(fin_noche):.1f}" y="{arriba}" '
                          f'width="{xh(sale) - xh(fin_noche):.1f}" height="{base - arriba}"/>')
            if xh(sale) - izq > 60:
                lunas.append((izq + xh(sale)) / 2)
        if pone < h1 + 1:
            ini_noche = min(h1 + 1, pone + crep)
            partes.append(f'<rect fill="url(#ocaso)" x="{xh(pone):.1f}" y="{arriba}" '
                          f'width="{xh(ini_noche) - xh(pone):.1f}" height="{base - arriba}"/>'
                          f'<rect class="noche" x="{xh(ini_noche):.1f}" y="{arriba}" '
                          f'width="{max(0, ancho - xh(ini_noche)):.1f}" height="{base - arriba}"/>')
            if ancho - xh(pone) > 60:
                lunas.append((xh(pone) + ancho) / 2)
    # horas sin audio, rayadas
    tramos, inicio = [], None
    for hh in horas + [None]:
        sin = hh is not None and hh not in grabadas and hh < limite and not datos[hh]
        if sin and inicio is None:
            inicio = hh
        elif not sin and inicio is not None:
            tramos.append((inicio, hh if hh is not None else h1 + 1))
            inicio = None
    for a, b in tramos:
        partes.append(f'<rect class="sin-grabar" x="{xh(a) + 1:.1f}" y="{arriba}" width="{(b - a) * banda - 2:.1f}" '
                      f'height="{base - arriba}" rx="4"/>')
        if b - a >= 3:
            partes.append(f'<text class="nota-graf" x="{xh(a) + (b - a) * banda / 2:.1f}" y="{base - 10}" '
                          f'text-anchor="middle">{t("sin grabar", "not recording")}</text>')
    # lo que falta del día (en curso): más tenue
    if en_curso and ahora_h < h1 + 1:
        partes.append(f'<rect class="futuro" x="{xh(ahora_h):.1f}" y="{arriba}" width="{ancho - xh(ahora_h):.1f}" '
                      f'height="{base - arriba}"/>')
    # rejilla
    for v in range(0, tope + 1, paso):
        partes.append(f'<line class="rejilla{" base" if v == 0 else ""}" x1="{izq}" x2="{ancho}" y1="{y(v):.1f}" '
                      f'y2="{y(v):.1f}"/><text class="eje" x="{izq - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{v}</text>')
    # amanecer y atardecer: un sol arriba y una línea fina (las horas van en la nota de la gráfica)
    if sol:
        for hh in sol:
            if h0 <= hh <= h1 + 1:
                cx = xh(hh)
                partes.append(f'<line class="linea-sol" x1="{cx:.1f}" x2="{cx:.1f}" y1="{arriba}" y2="{base}"/>'
                              f'<g class="sol" transform="translate({cx:.1f} {arriba - 12})"><circle r="3.6"/>'
                              + "".join(f'<line x1="{5.6 * math.cos(a):.1f}" y1="{5.6 * math.sin(a):.1f}" '
                                        f'x2="{8 * math.cos(a):.1f}" y2="{8 * math.sin(a):.1f}"/>'
                                        for a in [k * math.pi / 4 for k in range(8)]) + '</g>')
    for lx in lunas:  # una luna creciente arriba de cada tramo de noche
        partes.append(f'<path class="luna" transform="translate({lx:.1f} {arriba - 12})" '
                      f'd="M2.2-5.6A6 6 0 1 0 5.6 2.4 4.6 4.6 0 0 1 2.2-5.6Z"/>')
    pico = max(horas, key=lambda h: datos[h])
    cada = 3 if len(horas) > 18 else 2
    r_foto = 11 if banda >= 30 else 9
    for i, h in enumerate(horas):
        v = datos[h]
        cx = izq + banda * i + banda / 2
        if v:
            top = y(v)
            r = min(4, (base - top))
            x0, x1 = cx - barra / 2, cx + barra / 2
            d = (f"M{x0:.1f},{base:.1f} V{top + r:.1f} Q{x0:.1f},{top:.1f} {x0 + r:.1f},{top:.1f} "
                 f"H{x1 - r:.1f} Q{x1:.1f},{top:.1f} {x1:.1f},{top + r:.1f} V{base:.1f} Z")
            partes.append(f'<path class="barra{" pico" if h == pico else ""}" data-h="{h}" d="{d}"/>')
            # la foto del ave que más cantó en esa hora, sobre su columna
            quien = next((x for _, x in por_hora[h] if x.get("foto")), None)
            cy = top - r_foto - 3
            if quien:
                partes.append(f'<g class="cara" data-h="{h}"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_foto + 1.5}"/>'
                              f'<image href="/{e(quien["foto"]["archivo"])}" x="{cx - r_foto:.1f}" y="{cy - r_foto:.1f}" '
                              f'width="{2 * r_foto}" height="{2 * r_foto}" '
                              f'preserveAspectRatio="{"xMidYMin" if es_vertical(quien["foto"]) else "xMidYMid"} slice" '
                              f'clip-path="url(#redondo)"/></g>')
            if h == pico:
                partes.append(f'<text class="valor" x="{cx:.1f}" y="{(cy - r_foto - 5) if quien else (top - 6):.1f}" '
                              f'text-anchor="middle">{v}</text>')
        rango = f"{h}:00–{h + 1}:00"
        # lo que muestra la tarjeta al pasar por la columna (app.js): las aves con su foto, y el clima de esa hora
        tarjeta_ = {"t": rango}
        if v:
            quienes = ", ".join(f'{nombre_en_frase(x["nombre"])} ({n})' for n, x in por_hora[h][:3])
            if len(por_hora[h]) > 3:
                quienes += t(f" y {len(por_hora[h]) - 3} más", f" and {len(por_hora[h]) - 3} more")
            total_ = f"{v} {plural(v, 'detección', 'detecciones', 'detection', 'detections')}"
            info = f"{rango} · {total_}: {quienes}"
            tarjeta_["n"] = total_
            tarjeta_["aves"] = [[x["nombre"], n, ("/" + x["foto"]["archivo"]) if x.get("foto") else "",
                                 1 if es_vertical(x.get("foto")) else 0] for n, x in por_hora[h][:4]]
            if len(por_hora[h]) > 4:
                tarjeta_["mas"] = t(f"y {len(por_hora[h]) - 4} más", f"and {len(por_hora[h]) - 4} more")
        else:
            nota_ = (t("sin cantos confirmados", "no confirmed songs") if h in grabadas else
                     t("todavía no", "not yet") if h >= limite else t("la estación no estaba grabando", "the station wasn't recording"))
            info = f"{rango} · {nota_}"
            tarjeta_["nota"] = nota_
        if alto_clima and clima["temp"][h] is not None:
            ll = (clima.get("lluvia") or [None] * 24)[h]
            clima_ = (f'{clima["temp"][h]:.0f} °C' + (f', {t("lluvia", "rain")} {mm(ll)} mm' if ll and ll >= 0.1 else "")
                      + (f' ({t("pronóstico", "forecast")})' if ahora_h is not None and h >= ahora_h else ""))
            info += f" · {clima_}"
            tarjeta_["clima"] = clima_
        partes.append(f'<rect class="zona" data-h="{h}" x="{izq + banda * i:.1f}" y="{arriba}" width="{banda:.1f}" '
                      f'height="{alto_total - arriba}" data-info="{e(info)}" '
                      f'data-tarjeta="{e(json.dumps(tarjeta_, ensure_ascii=False, separators=(",", ":")))}"><title>{e(info)}</title></rect>')
        if h % cada == 0:  # la hora va en el borde de su columna: la barra de las 6 ocupa de 6:00 a 7:00
            partes.append(f'<line class="marca" x1="{xh(h):.1f}" x2="{xh(h):.1f}" y1="{base}" y2="{base + 4}"/>'
                          f'<text class="eje{"" if h % 6 == 0 else " eje-sec"}" x="{xh(h):.1f}" y="{alto - 7}" text-anchor="middle">{h}:00</text>')
    if (h1 + 1) % cada == 0:
        partes.append(f'<line class="marca" x1="{xh(h1 + 1):.1f}" x2="{xh(h1 + 1):.1f}" y1="{base}" y2="{base + 4}"/>'
                      f'<text class="eje" x="{xh(h1 + 1) - 2:.1f}" y="{alto - 7}" text-anchor="end">{h1 + 1}:00</text>')
    # las zonas del mouse van al final para quedar encima de las bandas del clima
    zonas = [x for x in partes if x.startswith('<rect class="zona"')]
    partes = [x for x in partes if not x.startswith('<rect class="zona"')]
    partes.append(svg_clima)
    partes.extend(zonas)
    partes.append("</svg>")
    leyenda = []
    if sol:
        leyenda.append(f'<span><i class="ley-sol"></i>{t("amanecer", "sunrise")} {hora(sol[0] * 3600)} · '
                       f'{t("atardecer", "sunset")} {hora(sol[1] * 3600)}</span>')
        leyenda.append(f'<span><i class="ley-noche"></i>{t("noche", "night")}</span>')
    if tramos:
        leyenda.append(f'<span><i class="ley-sin"></i>{t("sin grabar", "not recording")}</span>')
    if alto_clima:
        leyenda.append(f'<span><i class="ley-temp"></i>{t("temperatura", "temperature")}</span>'
                       f'<span><i class="ley-lluvia"></i>{t("lluvia (más azul, más mm)", "rain (bluer = more mm)")}</span>')
    partes.append(f'<p class="leyenda-graf">{"".join(leyenda)}</p>' if leyenda else "")
    def celda_clima(h):
        if not alto_clima:
            return ""
        tv, ll = clima["temp"][h], (clima.get("lluvia") or [None] * 24)[h]
        return (f'<td>{"" if tv is None else f"{tv:.0f}"}</td><td>{mm(ll) if ll else "0"}</td>')
    filas = "".join(f"<tr><td>{h}:00–{h + 1}:00</td><td>{datos[h]}</td><td>{dia['especies_por_hora'][h]}</td>"
                    f"{celda_clima(h)}</tr>" for h in horas)
    cab_clima = f'<th>°C</th><th>{t("Lluvia (mm)", "Rain (mm)")}</th>' if alto_clima else ""
    tabla = (f'<details class="tabla"><summary>{t("Ver como tabla", "Show as a table")}</summary><table><thead><tr>'
             f'<th>{t("Hora", "Hour")}</th><th>{t("Detecciones", "Detections")}</th><th>{t("Especies", "Species")}</th>'
             f'{cab_clima}</tr></thead><tbody>{filas}</tbody></table></details>')
    return "".join(partes) + tabla


def _paso_bonito(maximo: int) -> int:
    for paso in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if maximo / paso <= 4:
            return paso
    return 10000


def tira_horas(horas: list[int], ejes: bool = True) -> str:
    """Tira de 24 celdas: cuándo cantó la especie (intensidad = detecciones)."""
    maximo = max(horas) or 1
    celdas = []
    for h, v in enumerate(horas):
        op = 0 if not v else 0.25 + 0.75 * (v / maximo)
        celdas.append(f'<rect x="{h * 10}" y="0" width="8" height="10" rx="1.5" class="celda" '
                      f'style="opacity:{op:.2f}"/>' if v else
                      f'<rect x="{h * 10}" y="4" width="8" height="2" class="celda-vacia"/>')
    svg = f'<svg class="tira" viewBox="0 0 238 10" aria-hidden="true">{"".join(celdas)}</svg>'
    if not ejes:
        return svg
    return (svg + '<div class="tira-eje" aria-hidden="true"><span>0</span><span>6</span><span>12</span>'
            '<span>18</span><span>24</span></div>')


def mini_actividad(horas: list[int]) -> str:
    """24 barritas (de 0 a 24 h) con los cantos de cada hora: la forma del día de un vistazo."""
    tope = max(horas) or 1
    barras = []
    for h, v in enumerate(horas):
        x = h * 6
        if v:
            alto = max(2.5, 22 * v / tope)
            barras.append(f'<rect class="ma-barra" x="{x}" y="{24 - alto:.1f}" width="4.4" height="{alto:.1f}" rx="1.2"/>')
        else:
            barras.append(f'<rect class="ma-vacio" x="{x}" y="22.8" width="4.4" height="1.2" rx=".6"/>')
    # marcas de las 6, 12 y 18 h
    marcas = "".join(f'<line class="ma-marca" x1="{h * 6 - .8}" x2="{h * 6 - .8}" y1="0" y2="24"/>' for h in (6, 12, 18))
    return f'<svg class="mini-act" viewBox="0 0 143 24" preserveAspectRatio="none" aria-hidden="true">{marcas}{"".join(barras)}</svg>'


ICONO_CANDADO = ('<svg class="candado" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/>'
                 '<path d="M8 11V8a4 4 0 0 1 8 0v3" fill="none"/></svg>')
ICONO_SONAR = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path class="i-play" d="M8 5v14l11-7z"/>'
               '<path class="i-pausa" d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>')


def botones_escuchar(esp: dict, mejor: dict | None, propia: str | None = None, extra: str = "") -> str:
    """Botones para oír el canto: lo que grabó la estación y una grabación de referencia de iNaturalist."""
    propia = propia or t("Escuchar la grabación del día", "Play the day’s recording")
    asi = t("Así suena", "What it sounds like")
    partes = []
    if mejor:
        partes.append(f'<button type="button" class="sonar propia" data-src="{e(mejor["clip"])}" '
                      f'aria-label="{e(propia)}: {e(esp["nombre"])}">{ICONO_SONAR}<span>{e(propia)}</span></button>')
    if esp.get("sonido"):
        partes.append(f'<button type="button" class="sonar referencia" data-src="/{e(esp["sonido"]["archivo"])}" '
                      f'aria-label="{asi}: {e(esp["nombre"])}">{ICONO_SONAR}<span>{asi}</span></button>')
    if extra:
        partes.append(extra)
    return f'<div class="escuchar">{"".join(partes)}</div>' if partes else ""


def creditos(esp: dict) -> str:
    """Créditos cortos: autor (enlazado a la observación original en iNaturalist) y licencia."""
    partes = []
    if esp.get("foto"):
        partes.append(f'<span class="cred-foto">{credito(esp["foto"])}</span>')
    s = esp.get("sonido")
    if s:
        partes.append(f'{t("Canto", "Song")}: <a href="{e(s["fuente"])}" rel="noopener">{e(s["autor"])}</a> '
                      f'({e(s["licencia"])})')
    return f'<p class="credito">{" · ".join(partes)}</p>' if partes else ""


def reproductor(mejor: dict | None, nombre: str, etiqueta: str | None = None,
                hay_referencia: bool = False, descargar: bool = False) -> str:
    etiqueta = etiqueta or t("Mejor grabación del día", "Best recording of the day")
    if not mejor:
        if hay_referencia:
            return t('<p class="sin-clip">Hoy no quedó una grabación propia que se pueda compartir (había voces '
                     'cerca o el canto era débil). Toca «Así suena» para oír cómo canta.</p>',
                     '<p class="sin-clip">No shareable recording today (there were voices nearby or the song was '
                     'faint). Tap “What it sounds like” to hear it.</p>')
        return t('<p class="sin-clip">Sin clip (había voces cerca o el canto era muy débil).</p>',
                 '<p class="sin-clip">No clip (there were voices nearby or the song was very faint).</p>')
    # solo la ficha de la grabación: se escucha con el botón de arriba (el espectrograma era redundante)
    # descargar el mp3: solo en la ficha de la especie (en Hoy y en Especies, la lista queda más limpia)
    baja = (f' · <a class="descargar" href="{e(mejor["clip"])}" download>{t("descargar mp3", "download mp3")}</a>'
            if descargar else "")
    # la grabó una estación invitada: su nombre va junto al canto, bien visible
    quien = e(mejor.get("estacion_nombre") or "")
    ident = mejor.get("estacion")
    etq_por = f'{ICONO_MICRO}{t(f"Grabada por la estación «{quien}»", f"Recorded by guest station “{quien}”")}'
    por = ((f'<a class="grabada-por" href="{u(f"/estacion/{ident}/")}">{etq_por}</a>' if ident else
            f'<span class="grabada-por">{etq_por}</span>') if quien else "")
    return (f'<p class="grabacion">{por}{etiqueta} · {hora(mejor["seg"])} · {round(mejor["confianza"] * 100)}% '
            f'{t("de confianza", "confidence")}{baja}</p>')


def credito(foto: dict) -> str:
    return f'{t("Foto", "Photo")}: <a href="{e(foto["fuente"])}" rel="noopener">{e(foto["autor"])}</a> ({e(foto["licencia"])})'


def es_vertical(foto: dict | None) -> bool:
    """Foto más alta que ancha: al recortarla a lo ancho se perdería la cabeza o la cola del ave."""
    return bool(foto) and foto.get("alto", 0) > foto.get("ancho", 0) * 1.05


def miniatura(esp: dict, clase: str = "ave-foto") -> str:
    foto = esp.get("foto")
    if not foto:
        return f'<span class="{clase} sin-foto" aria-hidden="true">{AVE_SVG}</span>'
    vertical = " vertical" if es_vertical(foto) else ""
    return (f'<img class="{clase}{vertical}" src="/{e(foto["archivo"])}" alt="{t("Foto", "Photo")}: {e(esp["nombre"])}" loading="lazy" '
            f'width="{foto["ancho"]}" height="{foto["alto"]}">')


MINUSCULAS = {"de", "del", "la", "las", "el", "los", "y", "e", "o", "u", "a", "al", "en", "con", "sin", "por"}


def nombre_titulo(nombre: str) -> str:
    """«Golondrina tijereta» → «Golondrina Tijereta»: mayúscula inicial en cada palabra, como los nombres de BirdNET
    («Coa Violácea Norteña»). Artículos y preposiciones van en minúscula (salvo al inicio); lo que sigue a un guion
    se respeta tal cual."""
    palabras = (nombre or "").split(" ")
    salida = []
    for i, p in enumerate(palabras):
        if i and p.lower() in MINUSCULAS:
            salida.append(p.lower())
            continue
        j = next((k for k, ch in enumerate(p) if ch.isalpha()), None)
        salida.append(p if j is None else p[:j] + p[j].upper() + p[j + 1:])
    return " ".join(salida)


# estados de la Lista Roja de la UICN, como los nombra la propia UICN (los mismos de info.py)
UICN = {"LC": ("Preocupación menor", "Least Concern"), "NT": ("Casi amenazada", "Near Threatened"),
        "VU": ("Vulnerable", "Vulnerable"), "EN": ("En peligro", "Endangered"),
        "CR": ("En peligro crítico", "Critically Endangered"), "EW": ("Extinta en estado silvestre", "Extinct in the Wild"),
        "EX": ("Extinta", "Extinct"), "DD": ("Datos insuficientes", "Data Deficient")}

RARA = 0.10  # probabilidad del modelo geográfico por debajo de la cual una especie es rara
PAUSA_PORTADA = 7  # días que descansa una especie después de salir en la portada, para que haya variedad
RESIDENTE = 0.5    # oída en esta fracción de los últimos 14 días (o más): es de aquí, no un hallazgo de portada
# niveles de rareza, como cartas coleccionables: (tope de probabilidad, clave, español, inglés, gemas)
NIVELES = [(0.06, "muy-rara", "muy rara", "very rare", 5), (0.10, "rara", "rara", "rare", 4),
           (0.25, "poco-comun", "poco común", "uncommon", 3), (0.60, "comun", "común", "common", 2),
           (1.01, "muy-comun", "muy común", "very common", 1)]


def nivel(geo: float | None) -> tuple | None:
    if geo is None:
        return None
    return next(n for n in NIVELES if geo < n[0])


def rareza(esp: dict, explicar: bool = True) -> str:
    """Insignia de rareza (muy común … muy rara) según qué tan esperable era el ave ahí en esa época."""
    n = nivel(esp.get("geo"))
    if not n:
        return ""
    _, clave, es, en, gemas = n
    pct = round(esp["geo"] * 100)
    texto_titulo = t(f"El modelo geográfico de BirdNET le da {pct}% de probabilidad aquí en esta época",
                     f"BirdNET geographic model: {pct}% chance here at this time of year")
    titulo = f' title="{e(texto_titulo)}"' if explicar else ""
    return (f'<span class="rareza r-{clave}"{titulo}><span class="gemas" aria-hidden="true">{"◆" * gemas}</span>'
            f'{t(es, en)}</span>')


def leyenda_rareza() -> str:
    return ('<p class="leyenda-rareza">' + "".join(rareza({"geo": tope - 0.001}, explicar=False)
                                                  for tope, *_ in reversed(NIVELES)) + '</p>')


# qué come: las diez columnas de EltonTraits agrupadas en ocho, como se las contaría uno a alguien
# (clave, columnas, español, inglés, gremio en español, gremio en inglés)
DIETA = [
    ("inv", (0,), "Insectos, gusanos y otros invertebrados", "Insects, worms and other invertebrates", "Insectívora", "Insectivore"),
    ("fruta", (6,), "Frutas", "Fruit", "Frugívora", "Frugivore"),
    ("semilla", (8,), "Semillas y granos", "Seeds and grains", "Granívora", "Seed eater"),
    ("nectar", (7,), "Néctar de flores", "Flower nectar", "Nectarívora", "Nectar feeder"),
    ("planta", (9,), "Hojas, brotes y otras partes de plantas", "Leaves, shoots and other plant parts", "Herbívora", "Herbivore"),
    ("vert", (1, 2, 4), "Animales pequeños (ratones, aves, lagartijas, ranas)", "Small animals (mice, birds, lizards, frogs)",
     "Cazadora", "Hunter"),
    ("pez", (3,), "Peces", "Fish", "Pescadora", "Fish eater"),
    ("carrona", (5,), "Carroña (animales muertos)", "Carrion (dead animals)", "Carroñera", "Scavenger"),
]


# dónde busca la comida (columnas ForStrat de EltonTraits, en ese orden)
ESTRATOS = [("Bajo el agua", "Under water"), ("En el agua", "On the water"), ("En el suelo", "On the ground"),
            ("En arbustos", "In shrubs"), ("A media altura", "Mid-height"), ("En la copa de los árboles", "In the treetops"),
            ("En el aire", "In the air")]
# para imaginar el peso: (gramos, español, inglés)
PESOS = [(5, "una hoja de papel", "a sheet of paper"), (23, "una pila AA", "an AA battery"),
         (60, "un huevo de gallina", "a chicken egg"), (100, "un ratón de computadora", "a computer mouse"),
         (180, "una manzana", "an apple"), (370, "una lata de gaseosa llena", "a full soda can"),
         (1000, "un litro de agua", "a liter of water"), (1600, "una piña", "a pineapple"), (4000, "un gato", "a cat")]


def dieta(valores: list[int] | None) -> str:
    """«Qué come»: el gremio (insectívora, frugívora, carroñera…) y una barra con el porcentaje de cada alimento."""
    if not valores or len(valores) != 10:
        return ""
    partes = [(clave, sum(valores[i] for i in cols), es, en, g_es, g_en) for clave, cols, es, en, g_es, g_en in DIETA]
    partes = sorted((x for x in partes if x[1] > 0), key=lambda x: -x[1])
    total = sum(x[1] for x in partes) or 1
    principal = partes[0]
    if principal[1] / total >= 0.5:
        gremio = t(principal[4], principal[5])
        frase = (t(f"Come sobre todo {principal[2].lower()}", f"It mostly eats {principal[3].lower()}")
                 if principal[1] / total < 0.8 else t(f"Come casi solo {principal[2].lower()}",
                                                      f"It eats almost only {principal[3].lower()}"))
    else:
        gremio = t("Omnívora", "Omnivore")
        frase = t("Come de todo un poco", "It eats a bit of everything")
    if principal[0] in ("vert", "pez", "carrona") and principal[1] / total >= 0.5:
        frase = frase.split(" (")[0]
    barra = "".join(f'<span class="d-{k}" style="flex:{v}" title="{e(t(es_, en_))}: {round(v / total * 100)}%"></span>'
                    for k, v, es_, en_, *_ in partes)
    leyenda = "".join(f'<li><i class="d-{k}"></i>{e(t(es_, en_))} <b>{round(v / total * 100)}%</b></li>'
                      for k, v, es_, en_, *_ in partes)
    return (f'<div class="dieta"><p class="dato-et">{t("Qué come", "What it eats")}</p>'
            f'<p class="dieta-gremio"><strong>{e(gremio)}</strong>{e(frase)}.</p>'
            f'<div class="dieta-barra" aria-hidden="true">{barra}</div><ul class="dieta-leyenda">{leyenda}</ul></div>')


def foto_grande(esp: dict, enlace: str | None = None) -> str:
    """La foto del ave, protagonista de la ficha (sin foto: un quetzal gris)."""
    foto = esp.get("foto")
    if not foto:
        return f'<div class="ave-foto-grande sin-foto" aria-hidden="true">{AVE_SVG}</div>'
    # una foto vertical va entera dentro de un marco apaisado, sobre una versión difuminada de sí misma
    vertical = es_vertical(foto)
    estilo = (f'background-color:{foto["color"]};' if foto.get("color") else "") + (
        f'background-image:url({foto["lqip"]});' if vertical and foto.get("lqip") else "")
    fondo = f' style="{estilo}"' if estilo else ""
    clase = "ave-foto-grande es-vertical" if vertical else "ave-foto-grande"
    img = (f'<img src="/{e(foto["archivo"])}" alt="{t("Foto", "Photo")}: {e(esp["nombre"])}" loading="lazy" '
           f'decoding="async" width="{foto["ancho"]}" height="{foto["alto"]}">')
    if enlace:
        return f'<a class="{clase}" href="{enlace}"{fondo}>{img}</a>'
    return f'<div class="{clase}"{fondo}>{img}</div>'


def galeria_especie(esp: dict) -> str:
    """La foto grande de la ficha y, abajo, las miniaturas de la galería (la principal y hasta 4 más de iNaturalist,
    ver fotos.py): tocar una la pone en grande, con su crédito (app.js). Sin galería, solo la foto."""
    foto = esp.get("foto")
    fotos = [foto] + list((foto or {}).get("galeria") or []) if foto else []
    if len(fotos) < 2:
        return foto_grande(esp)
    # con galería, la foto grande va en un marco fijo (4:3) sobre la misma foto difuminada: al cambiar de foto
    # (verticales, apaisadas) la página no brinca
    fondo = (f'background-color:{e(foto["color"])};' if foto.get("color") else "") + f'background-image:url(/{e(foto["archivo"])})'
    grande = (f'<div class="ave-foto-grande eg-grande" style="{fondo}"><img src="/{e(foto["archivo"])}" '
              f'alt="{t("Foto", "Photo")}: {e(esp["nombre"])}" decoding="async" width="{foto["ancho"]}" height="{foto["alto"]}"></div>')
    minis = []
    for i, f in enumerate(fotos):
        datos = (f'data-src="/{e(f["archivo"])}" data-ancho="{f["ancho"]}" data-alto="{f["alto"]}" '
                 f'data-color="{e(f.get("color", ""))}" data-credito="{e(credito(f))}"')
        clase = ' class="vertical"' if es_vertical(f) else ""
        minis.append(f'<button type="button" class="eg-mini" aria-pressed="{"true" if i == 0 else "false"}" {datos} '
                     f'aria-label="{t("Foto", "Photo")} {i + 1} {t("de", "of")} {len(fotos)}">'
                     f'<img src="/{e(f["archivo"])}" alt=""{clase} loading="lazy" decoding="async"></button>')
    return (f'<div class="esp-fotos">{grande}<div class="esp-galeria" role="group" '
            f'aria-label="{t("Más fotos de", "More photos of")} {e(esp["nombre"])}">{"".join(minis)}</div></div>')


def descubierta(quien: dict | None, cuando: str = "") -> str:
    """Quién escuchó esta ave por primera vez en todo el diario. «quien»: la invitada (est.red[id]) o None si fue la
    estación principal. La de una invitada lleva un cartel dorado con su foto o emoji; la de la principal, una línea."""
    if not quien:
        return (f'<p class="ave-descubierta-ppal">{ICONO_MICRO}<span>'
                + t("La descubrió la estación principal", "Discovered by the main station")
                + (f", {cuando}" if cuando else "") + '</span></p>')
    nombre = t(f"«{e(quien['nombre'])}»", f"“{e(quien['nombre'])}”")
    return f'''<a class="hallazgo-inv" href="{u(f"/estacion/{quien["id"]}/")}">
  <span class="hi-cara" aria-hidden="true">{avatar_estacion(quien)}<i>★</i></span>
  <span class="hi-txt"><small>{t("¡Especie nueva para el diario!", "New species for the diary!")}</small>
    <strong>{t(f"La descubrió {nombre}", f"Discovered by {nombre}")}</strong>
    <span>{t("Estación invitada", "Guest station")}{f" · {cuando}" if cuando else ""}</span></span>
  <span class="hi-flecha" aria-hidden="true">→</span>
</a>'''


def chip_hallazgo(quien: dict | None, ave: str = "", enlace: bool = True) -> str:
    """La versión chica del cartel dorado: «🐣★ La descubrió «B3R»» (o «Loro… · «B3R»» si se da el ave). Sin enlace
    cuando va dentro de otro. Vacío si la descubrió la estación principal."""
    if not quien:
        return ""
    nombre = t(f"«{e(quien['nombre'])}»", f"“{e(quien['nombre'])}”")
    txt = f'{e(ave)} · <b>{nombre}</b>' if ave else t(f"La descubrió <b>{nombre}</b>", f"Discovered by <b>{nombre}</b>")
    dentro = f'<span class="hi-cara" aria-hidden="true">{avatar_estacion(quien)}<i>★</i></span><span>{txt}</span>'
    aviso = t(f"La descubrió la estación invitada {nombre}", f"Discovered by guest station {nombre}")
    return (f'<a class="chip-hallazgo" href="{u(f"/estacion/{quien["id"]}/")}" title="{aviso}">{dentro}</a>' if enlace
            else f'<span class="chip-hallazgo" title="{aviso}">{dentro}</span>')


def tarjeta(esp: dict, nueva: bool, est: "Estacion", dia: dict) -> str:
    sello = f'<span class="sello sello-nueva">★ {t("¡Primera vez en el diario!", "First time in the diary!")}</span>' if nueva else ""
    previa = ""
    if esp.get("previa"):
        cuando = fecha_corta(date.fromisoformat(esp["previa"]))
        previa = (f'<p class="ave-previa">{t(f"Este día fue solo una señal: es muy rara aquí y quedó confirmada el {cuando}.", f"Only a hint on this day: it is very rare here and was confirmed on {cuando}.")}</p>')
    oficial = "" if esp["oficial"] == esp["nombre"] else f'{e(esp["oficial"])} · '
    rango = (t(f'primera a las {hora(esp["primera"])}, última a las {hora(esp["ultima"])}', f'first at {hora(esp["primera"])}, last at {hora(esp["ultima"])}')
             if hora(esp["ultima"]) != hora(esp["primera"]) else t(f'a las {hora(esp["primera"])}', f'at {hora(esp["primera"])}'))
    return f'''<li class="ave" id="{esp["slug"]}">
  <time class="ave-hora"><small>{t("desde las", "from")}</small>{hora(esp["primera"])}</time>
  <div class="ave-ficha">
    {foto_grande(esp, u("/especie/" + esp["slug"] + "/"))}
    <div class="ave-cuerpo">
      <h3><a href="{u("/especie/" + esp["slug"] + "/")}">{e(esp["nombre"])}</a>{sello}{rareza(esp)}</h3>
      <p class="ave-sub">{oficial}<i>{e(esp["cientifico"])}</i></p>
      <p class="ave-datos">{miles(esp["n"])} {plural(esp["n"], "detección", "detecciones", "detection", "detections")} · {rango} ·
        {t("confianza máx.", "max. confidence")} {round(esp["conf_max"] * 100)}%</p>
      {descubierta(est.red.get(esp.get("primera_estacion")), t("a las ", "at ") + hora(esp["primera"])) if nueva else ""}
      {marca_invitadas(esp, dia, nueva)}
      {previa}
      {tira_horas(esp["horas"])}
      {botones_escuchar(esp, esp["mejor"], extra=compartir_ave(esp))}
      {reproductor(esp["mejor"], esp["nombre"], hay_referencia=bool(esp.get("sonido")))}
      {creditos(esp)}
    </div>
  </div>
</li>'''


def oyentes(esp: dict) -> str:
    """«la estación principal y la invitada «B3R»»: todas las que oyeron esta ave ese día, con enlace."""
    nombres = esp.get("invitadas") or []
    ids = esp.get("ids_invitadas") or [None] * len(nombres)
    lista = [f'<a href="{u(f"/estacion/{i}/")}">{t(f"«{e(n)}»", f"“{e(n)}”")}</a>' if i else t(f"«{e(n)}»", f"“{e(n)}”")
             for n, i in zip(nombres, ids)]
    inv = (t("la estación invitada ", "guest station ") if len(lista) == 1 else t("las estaciones invitadas ", "guest stations ")) + enumerar(lista) if lista else ""
    if esp.get("solo_invitadas"):
        return inv
    ppal = t("la estación principal", "the main station")
    return ppal + t(" y por ", " and ") + inv if inv else ppal


def marca_invitadas(esp: dict, dia: dict, nueva: bool) -> str:
    """Quién oyó el ave, en su tarjeta. Solo los días con invitadas (los demás, todo es de la principal), y no cuando
    el cartel de arriba ya lo dice todo."""
    if not dia.get("ids_invitadas") or (nueva and len(esp.get("ids_invitadas") or []) + (not esp.get("solo_invitadas")) == 1):
        return ""
    clase = "ave-invitada" if esp.get("invitadas") else "ave-invitada ave-de-ppal"
    return f'<p class="{clase}">{ICONO_MICRO}<span>{t("Escuchada por ", "Heard by ")}{oyentes(esp)}</span></p>'


def cifras(items: list[tuple[str, str]]) -> str:
    return '<dl class="cifras">' + "".join(
        f'<div><dt>{e(k)}</dt><dd>{v}</dd></div>' for k, v in items) + "</dl>"


# --------------------------------------------------------------------------- páginas



# Logros de una estación invitada (su página, /sumate/ y la red). "si" recibe lo que calcula Estacion._red.
LOGROS = [
    {"clave": "primer-canto", "icono": "🐣", "es": ("Primer canto", "Su primer día con aves en el diario."),
     "en": ("First song", "Its first day with birds in the diary."), "si": lambda r: len(r["dias_aves"]) >= 1},
    {"clave": "diez", "icono": "🔟", "es": ("10 especies", "Escuchó 10 especies distintas."),
     "en": ("10 species", "Heard 10 different species."), "si": lambda r: len(r["especies"]) >= 10},
    {"clave": "veinticinco", "icono": "🌿", "es": ("25 especies", "Escuchó 25 especies distintas."),
     "en": ("25 species", "Heard 25 different species."), "si": lambda r: len(r["especies"]) >= 25},
    {"clave": "cincuenta", "icono": "🌳", "es": ("50 especies", "Escuchó 50 especies distintas."),
     "en": ("50 species", "Heard 50 different species."), "si": lambda r: len(r["especies"]) >= 50},
    {"clave": "semana", "icono": "📅", "es": ("Una semana seguida", "7 días seguidos con aves."),
     "en": ("A week in a row", "7 days in a row with birds."), "si": lambda r: r["racha"] >= 7},
    {"clave": "mes", "icono": "🗓️", "es": ("Un mes con aves", "30 días con aves en el diario."),
     "en": ("A month of birds", "30 days with birds in the diary."), "si": lambda r: len(r["dias_aves"]) >= 30},
    {"clave": "cien-horas", "icono": "🎧", "es": ("100 horas escuchando", "100 horas de audio para el diario."),
     "en": ("100 hours listening", "100 hours of audio for the diary."), "si": lambda r: r["segundos"] >= 360000},
    {"clave": "amanecer", "icono": "🌅", "es": ("Coro del amanecer", "5 especies o más entre las 5 y las 7 de la mañana."),
     "en": ("Dawn chorus", "5 or more species between 5 and 7 a.m."), "si": lambda r: bool(r["amanecer"])},
    {"clave": "nocturna", "icono": "🦉", "es": ("Oído nocturno", "Escuchó un ave de noche (de 7 p. m. a 5 a. m.)."),
     "en": ("Night ear", "Heard a bird at night (7 p.m. to 5 a.m.)."), "si": lambda r: bool(r["nocturna"])},
    {"clave": "fiesta", "icono": "🎉", "es": ("Día de fiesta", "10 especies en un mismo día."),
     "en": ("Party day", "10 species on a single day."), "si": lambda r: r["max_dia"] >= 10},
    {"clave": "descubridora", "icono": "⭐", "es": ("Descubridora", "Confirmó una especie nueva para el diario."),
     "en": ("Discoverer", "Confirmed a species new to the diary."), "si": lambda r: bool(r["descubiertas"])},
    {"clave": "mejor-voz", "icono": "🎙️", "es": ("La mejor grabación", "Tiene la mejor grabación de una especie."),
     "en": ("Best recording", "Has the best recording of a species."), "si": lambda r: bool(r["grabaciones"])},
]


FUENTES = {  # para las tarjetas de compartir (Pillow): Ubuntu de GitHub Actions y, al probar, la Mac
    "titulo": ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"],
    "negrita": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"],
    "normal": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"],
}


def quitar_estaciones(dia: dict, ids: set) -> None:
    """Saca de un día crudo (data/dias) lo de esas estaciones invitadas: sus bloques y segundos, el lugar desde donde
    grabaron y las detecciones de ese lugar (una especie que solo ellas oyeron sale del día)."""
    if not ids:
        return
    for k in ids:
        (dia.get("invitadas") or {}).pop(k, None)
    lugares = {i for i, k in (dia.get("lugar_estacion") or {}).items() if k in ids}
    if not lugares:
        return
    dia["lugar_estacion"] = {i: k for i, k in dia["lugar_estacion"].items() if i not in lugares}
    for c in list(dia.get("especies") or {}):
        x = dia["especies"][c]
        x["detecciones"] = [d for d in x["detecciones"] if not (len(d) > 2 and d[2] is not None and str(d[2]) in lugares)]
        if (x.get("mejor") or {}).get("estacion") in ids:
            x["mejor"] = None
        if not x["detecciones"]:
            del dia["especies"][c]


def avatar_estacion(r: dict) -> str:
    """Lo que identifica a una invitada: su foto (si subió una en /sumate/), su emoji o un pollito."""
    if r.get("foto"):
        return f'<img class="avatar-foto" src="/foto-estacion/{r["id"]}.jpg?v={e(r["foto"])}" alt="" loading="lazy">'
    return e(r["emoji"]) if r.get("emoji") else "🐣"  # sin emoji elegido: un pollito (recién llegada a la red)


def tarjetas_estaciones(sitio: "Sitio", estaciones: list[dict]):
    """La tarjeta para compartir (1200×630, og/estacion/<id>.jpg y -en.jpg) de cada estación invitada: su nombre,
    lo que lleva y fotos de sus aves. Sin Pillow (p. ej. al probar en una Mac sin él), no se hacen y la página usa
    la tarjeta del sitio."""
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except ImportError:
        return
    def fuente(tipo: str, tam: int):
        for ruta in FUENTES[tipo]:
            if Path(ruta).is_file():
                return ImageFont.truetype(ruta, tam)
        return ImageFont.load_default(tam)
    FONDO, CREMA, TENUE, AMBAR, VERDE = (18, 22, 17), (236, 230, 214), (154, 163, 143), (243, 194, 76), (143, 209, 127)
    est = sitio.est
    for r in estaciones:
        # primero lo que descubrió (su orgullo) y luego las que más escuchó
        top = [est.vida[c] for c in est.vistosas(list(r["especies"]))][:3]
        for idioma in ("es", "en"):
            IDIOMA[0] = idioma
            img = Image.new("RGB", (1200, 630), FONDO)
            # un resplandor verde arriba a la derecha, como el banner del repositorio
            luz = Image.new("RGB", (1200, 630), FONDO)
            ImageDraw.Draw(luz).ellipse((700, -350, 1500, 350), fill=(37, 64, 31))
            img = Image.blend(img, luz.filter(ImageFilter.GaussianBlur(120)), 1)
            d = ImageDraw.Draw(img)
            d.text((70, 60), t("Diario de Aves · Guatemala", "Bird Diary · Guatemala"), font=fuente("negrita", 26), fill=CREMA)
            d.text((70, 140), t("ESTACIÓN INVITADA", "GUEST STATION"), font=fuente("negrita", 22), fill=AMBAR)
            nombre = t(f"«{r['nombre']}»", f"“{r['nombre']}”")
            tam = 86
            while tam > 40 and d.textlength(nombre, font=fuente("titulo", tam)) > 640:
                tam -= 4
            d.text((66, 172), nombre, font=fuente("titulo", tam), fill=CREMA)
            n = len(r["especies"])
            d.text((70, 290), t(f"escuchó {n} {plural(n, 'especie', 'especies', '', '')} de aves", f"has heard {n} bird species"),
                   font=fuente("normal", 34), fill=(201, 195, 178))
            x = 70
            for num, etq in [(len(r["dias_aves"]), t("días con aves", "days with birds")),
                             (len(r["descubiertas"]), t("descubiertas", "discoveries")),
                             (sum(l["ganado"] for l in r["logros"]), t("logros", "achievements"))]:
                d.text((x, 370), str(num), font=fuente("titulo", 56), fill=AMBAR)
                d.text((x, 440), etq.upper(), font=fuente("negrita", 17), fill=TENUE)
                x += max(170, int(d.textlength(etq.upper(), font=fuente("negrita", 17))) + 50)
            d.text((70, 540), f"aves.selvinmejia.com/estacion/{r['id']}", font=fuente("negrita", 24), fill=AMBAR)
            # fotos de sus aves: una grande y dos redondas
            lugares = [((760, 70, 1010, 380), 28), ((1030, 120, 1180, 270), 75), ((850, 400, 1050, 600), 100)]
            for v, (caja, radio) in zip(top, lugares):
                ruta = sitio.dir_fotos.parent / v["foto"]["archivo"]
                if not ruta.is_file():
                    continue
                w, h = caja[2] - caja[0], caja[3] - caja[1]
                foto = Image.open(ruta).convert("RGB")
                esc = max(w / foto.width, h / foto.height)
                foto = foto.resize((max(w, round(foto.width * esc)), max(h, round(foto.height * esc))))
                izq, arr = (foto.width - w) // 2, (foto.height - h) // 2
                foto = foto.crop((izq, arr, izq + w, arr + h))
                mascara = Image.new("L", (w, h), 0)
                ImageDraw.Draw(mascara).rounded_rectangle((0, 0, w - 1, h - 1), radius=radio, fill=255)
                img.paste(foto, caja[:2], mascara)
                ImageDraw.Draw(img).rounded_rectangle(caja, radius=radio, outline=(60, 66, 55), width=3)
            if not top:
                d.text((800, 250), t("Pronto, sus aves", "Its birds, soon"), font=fuente("titulo", 40), fill=VERDE)
            destino = sitio.salida / "og" / "estacion" / (f"{r['id']}.jpg" if idioma == "es" else f"{r['id']}-en.jpg")
            destino.parent.mkdir(parents=True, exist_ok=True)
            img.save(destino, "JPEG", quality=86, optimize=True)
    IDIOMA[0] = "es"


def tarjetas_especies(sitio: "Sitio"):
    """La tarjeta para compartir (1200×630, og/especie/<slug>.jpg y -en.jpg) de cada especie: su foto a la derecha
    y, a la izquierda, su número, su rareza, su nombre y lo que la estación lleva de ella. Sin Pillow no se hacen y la
    página usa la foto del ave, como antes."""
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except ImportError:
        return
    cache: dict = {}
    def fuente(tipo: str, tam: int):
        if (tipo, tam) not in cache:
            ruta = next((r_ for r_ in FUENTES[tipo] if Path(r_).is_file()), None)
            cache[(tipo, tam)] = ImageFont.truetype(ruta, tam) if ruta else ImageFont.load_default(tam)
        return cache[(tipo, tam)]
    FONDO, CREMA, TENUE, AMBAR = (18, 22, 17), (236, 230, 214), (154, 163, 143), (243, 194, 76)
    COLOR = {"muy-rara": (230, 176, 52), "rara": (160, 120, 245), "poco-comun": (84, 156, 232),
             "comun": (126, 196, 110), "muy-comun": (170, 176, 160)}
    est = sitio.est
    for v in est.vida.values():
        ruta_foto = sitio.dir_fotos.parent / v["foto"]["archivo"] if v.get("foto") else None
        foto = None
        if ruta_foto and ruta_foto.is_file():
            # la foto llena la mitad derecha (recortada al centro) y se funde con el fondo hacia la izquierda
            w, h = 640, 630
            f_ = Image.open(ruta_foto).convert("RGB")
            esc = max(w / f_.width, h / f_.height)
            f_ = f_.resize((max(w, round(f_.width * esc)), max(h, round(f_.height * esc))), Image.LANCZOS)
            izq, arr = (f_.width - w) // 2, max(0, (f_.height - h) // 3)
            foto = f_.crop((izq, arr, izq + w, arr + h))
            mascara = Image.new("L", (w, h), 255)
            dm = ImageDraw.Draw(mascara)
            for x in range(220):
                dm.line([(x, 0), (x, h)], fill=round(255 * (x / 220) ** 1.6))
        n = nivel(v.get("geo"))
        for idioma in ("es", "en"):
            IDIOMA[0] = idioma
            img = Image.new("RGB", (1200, 630), FONDO)
            luz = Image.new("RGB", (1200, 630), FONDO)
            ImageDraw.Draw(luz).ellipse((-300, -300, 500, 300), fill=(30, 52, 27))
            img = Image.blend(img, luz.filter(ImageFilter.GaussianBlur(110)), 1)
            if foto:
                img.paste(foto, (560, 0), mascara)
            d = ImageDraw.Draw(img)
            d.text((70, 56), t("Diario de Aves · Guatemala", "Bird Diary · Guatemala"), font=fuente("negrita", 26), fill=CREMA)
            if est.red.get(v.get("descubierta_id")):
                n_ = est.red[v["descubierta_id"]]["nombre"]
                d.text((70, 100), t(f"Descubierta por la estación «{n_}»", f"Discovered by station “{n_}”"), font=fuente("negrita", 22), fill=AMBAR)
            # número y rareza (con sus gemas dibujadas)
            y = 150
            kicker = t(f"ESPECIE N.º {v['num']}", f"SPECIES NO. {v['num']}")
            d.text((70, y), kicker, font=fuente("negrita", 22), fill=TENUE)
            if n:
                _, clave, r_es, r_en, gemas = n
                color = COLOR.get(clave, CREMA)
                x = 70 + d.textlength(kicker, font=fuente("negrita", 22)) + 26
                for k in range(gemas):
                    cx_, cy_ = x + k * 20 + 7, y + 13
                    d.polygon([(cx_, cy_ - 8), (cx_ + 7, cy_), (cx_, cy_ + 8), (cx_ - 7, cy_)], fill=color)
                d.text((x + gemas * 20 + 8, y), t(r_es, r_en).upper(), font=fuente("negrita", 22), fill=color)
            # el nombre: grande, en una o dos líneas
            nombre = v["nombre"] if idioma == "es" else est.nombres_en.get(v["cientifico"], v["nombre"])
            for tam in range(84, 38, -4):
                f_n = fuente("titulo", tam)
                palabras, lineas, actual = nombre.split(), [], ""
                for p_ in palabras:
                    prueba = (actual + " " + p_).strip()
                    if d.textlength(prueba, font=f_n) <= 520 or not actual:
                        actual = prueba
                    else:
                        lineas.append(actual)
                        actual = p_
                lineas.append(actual)
                if len(lineas) <= 2 and all(d.textlength(l_, font=f_n) <= 520 for l_ in lineas):
                    break
            y = 196
            for l_ in lineas:
                d.text((66, y), l_, font=f_n, fill=CREMA)
                y += round(tam * 1.12)
            d.text((70, y + 8), v["cientifico"], font=fuente("normal", 28), fill=(201, 195, 178))
            # lo que lleva la estación de ella
            x = 70
            d0 = date.fromisoformat(v["primera_fecha"])
            fecha0 = t(f"{d0.day} {MESES[d0.month - 1][:3]}", f"{MONTHS[d0.month - 1][:3]} {d0.day}")
            y_c = max(440, y + 70)
            for num, etq in [(miles(v["dias"]), plural(v["dias"], "día escuchada", "días escuchada", "day heard", "days heard")),
                             (miles(v["detecciones"]), plural(v["detecciones"], "detección", "detecciones", "detection", "detections")),
                             (fecha0, t("descubierta", "discovered"))]:
                d.text((x, y_c), num, font=fuente("titulo", 44), fill=AMBAR)
                d.text((x, y_c + 56), etq.upper(), font=fuente("negrita", 15), fill=TENUE)
                x += max(150, int(max(d.textlength(num, font=fuente("titulo", 44)), d.textlength(etq.upper(), font=fuente("negrita", 15)))) + 40)
            d.text((70, 562), "aves.selvinmejia.com", font=fuente("negrita", 22), fill=AMBAR)
            destino = sitio.salida / "og" / "especie" / (f"{v['slug']}.jpg" if idioma == "es" else f"{v['slug']}-en.jpg")
            destino.parent.mkdir(parents=True, exist_ok=True)
            img.save(destino, "JPEG", quality=84, optimize=True)
    IDIOMA[0] = "es"


def racha_mas_larga(fechas: list[str]) -> int:
    """Días seguidos más largos en una lista ordenada de fechas ISO."""
    mejor = actual = 0
    previa = None
    for f in fechas:
        d = date.fromisoformat(f)
        actual = actual + 1 if previa and (d - previa).days == 1 else 1
        mejor = max(mejor, actual)
        previa = d
    return mejor


def grafica_especie(horas: list[int], sol: tuple[float, float] | None) -> str:
    """Barras de 0:00 a 24:00 con todas las detecciones de una especie; la noche, sombreada."""
    ancho, alto, izq, abajo, arriba = 640, 200, 30, 26, 14
    banda = (ancho - izq) / 24
    barra = min(18, banda - 6)
    base = alto - abajo
    maximo = max(horas + [1])
    paso = _paso_bonito(maximo)
    tope = paso * (maximo // paso + 1)
    y = lambda v: arriba + (base - arriba) * (1 - v / tope)
    xh = lambda hh: izq + hh * banda
    total = sum(horas) or 1
    partes = [f'<svg class="grafica" viewBox="0 0 {ancho} {alto}" role="img" '
              f'aria-label="{t("Detecciones por hora del día", "Detections by hour of day")}">']
    if sol:
        sale, pone = sol
        partes.append(f'<rect class="noche" x="{izq}" y="{arriba}" width="{xh(sale) - izq:.1f}" height="{base - arriba}"/>'
                      f'<rect class="noche" x="{xh(pone):.1f}" y="{arriba}" width="{ancho - xh(pone):.1f}" height="{base - arriba}"/>')
    for v in range(0, tope + 1, paso):
        partes.append(f'<line class="rejilla{" base" if v == 0 else ""}" x1="{izq}" x2="{ancho}" y1="{y(v):.1f}" '
                      f'y2="{y(v):.1f}"/><text class="eje" x="{izq - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{miles(v)}</text>')
    pico = max(range(24), key=lambda h: horas[h])
    zonas = []
    for h, v in enumerate(horas):
        cx = xh(h) + banda / 2
        if v:
            top = y(v)
            r = min(4, base - top)
            x0, x1 = cx - barra / 2, cx + barra / 2
            partes.append(f'<path class="barra{" pico" if h == pico else ""}" data-h="{h}" d="M{x0:.1f},{base:.1f} V{top + r:.1f} '
                          f'Q{x0:.1f},{top:.1f} {x0 + r:.1f},{top:.1f} H{x1 - r:.1f} Q{x1:.1f},{top:.1f} {x1:.1f},{top + r:.1f} '
                          f'V{base:.1f} Z"/>')
        info = (f'{h}:00–{h + 1}:00 · {miles(v)} {plural(v, "detección", "detecciones", "detection", "detections")}'
                f' ({round(v / total * 100)}%)')
        zonas.append(f'<rect class="zona" data-h="{h}" x="{xh(h):.1f}" y="{arriba}" width="{banda:.1f}" height="{base - arriba}" '
                     f'data-info="{e(info)}"><title>{e(info)}</title></rect>')
        if h % 3 == 0:
            partes.append(f'<line class="marca" x1="{xh(h):.1f}" x2="{xh(h):.1f}" y1="{base}" y2="{base + 4}"/>'
                          f'<text class="eje{"" if h % 6 == 0 else " eje-sec"}" x="{xh(h):.1f}" y="{alto - 7}" text-anchor="middle">{h}:00</text>')
    partes.append(f'<text class="eje" x="{ancho - 2}" y="{alto - 7}" text-anchor="end">24:00</text>')
    if horas[pico]:
        partes.append(f'<text class="valor" x="{xh(pico) + banda / 2:.1f}" y="{y(horas[pico]) - 6:.1f}" '
                      f'text-anchor="middle">{miles(horas[pico])}</text>')
    partes += zonas + ["</svg>"]
    leyenda = (f'<p class="leyenda-graf"><span><i class="ley-noche"></i>{t("noche (amanecer y atardecer de hoy)", "night (today’s sunrise and sunset)")}</span></p>'
               if sol else "")
    filas = "".join(f"<tr><td>{h}:00–{h + 1}:00</td><td>{horas[h]}</td></tr>" for h in range(24))
    tabla = (f'<details class="tabla"><summary>{t("Ver como tabla", "Show as a table")}</summary><table><thead><tr>'
             f'<th>{t("Hora", "Hour")}</th><th>{t("Detecciones", "Detections")}</th></tr></thead><tbody>{filas}</tbody></table></details>')
    return "".join(partes) + leyenda + tabla


def barras_w(valores: list[int], etiquetas: list[str], resaltar: int, etiquetas_cada: int = 1, info=None) -> str:
    """Barras para las tarjetas del resumen: una sola serie, la destacada en tono pleno y el resto tenue."""
    n = len(valores)
    ancho, alto, abajo, arriba = 640, 150, 22, 8
    banda = ancho / n
    barra = min(30, banda - 4)
    base = alto - abajo
    tope = max(valores + [1])
    partes = [f'<svg class="grafica w-graf" viewBox="0 0 {ancho} {alto}" role="img" aria-label="{e(", ".join(f"{a}: {b}" for a, b in zip(etiquetas, valores)))}">'
              f'<line class="w-base" x1="0" x2="{ancho}" y1="{base}" y2="{base}"/>']
    zonas = []
    for i, v in enumerate(valores):
        cx = banda * i + banda / 2
        if v:
            top = arriba + (base - arriba) * (1 - v / tope)
            r = min(4, base - top)
            x0, x1 = cx - barra / 2, cx + barra / 2
            partes.append(f'<path class="w-barra{" pico" if i == resaltar else ""}" data-h="{i}" d="M{x0:.1f},{base:.1f} V{top + r:.1f} '
                          f'Q{x0:.1f},{top:.1f} {x0 + r:.1f},{top:.1f} H{x1 - r:.1f} Q{x1:.1f},{top:.1f} {x1:.1f},{top + r:.1f} '
                          f'V{base:.1f} Z"/>')
        if i % etiquetas_cada == 0:
            partes.append(f'<text class="eje" x="{cx if etiquetas_cada == 1 else banda * i:.1f}" y="{alto - 5}" '
                          f'text-anchor="{"middle" if etiquetas_cada == 1 or i else "start"}">{etiquetas[i]}</text>')
        texto = info(i, v) if info else f"{etiquetas[i]}: {v}"
        zonas.append(f'<rect class="zona" data-h="{i}" x="{banda * i:.1f}" y="0" width="{banda:.1f}" height="{base}" '
                     f'data-info="{e(texto)}"><title>{e(texto)}</title></rect>')
    return "".join(partes + zonas) + "</svg>"


def curva_especies(dias: list[dict], anio: int, primer_dia: date, hoy: date) -> str:
    """Especies acumuladas de la estación en el año (la curva de descubrimiento), en escalones: sube el día que
    aparece una nueva. El eje va desde que hubo estación ese año, no desde un enero vacío."""
    ancho, alto, abajo, arriba, der = 640, 150, 22, 14, 40
    inicio = max(date(anio, 1, 1), primer_dia)
    fin = date(anio, 12, 31) if hoy.year > anio else max(dias[-1]["d"], inicio + timedelta(days=13))
    largo = max(1, (fin - inicio).days + 1)
    x = lambda d: ((d - inicio).days + 0.5) / largo * (ancho - der)
    hi = max(d["acumuladas"] for d in dias)
    lo = dias[0]["acumuladas"] - len(dias[0]["nuevas"])  # las que ya se conocían al empezar el año
    y = lambda v: arriba + (alto - abajo - arriba) * (1 - (v - lo) / max(1, hi - lo))
    puntos, previo = [(x(inicio) - ((ancho - der) / largo) / 2, y(lo))], lo
    for d in dias:
        puntos += [(x(d["d"]), y(previo)), (x(d["d"]), y(d["acumuladas"]))]
        previo = d["acumuladas"]
    puntos.append((x(fin) if hoy.year > anio else x(dias[-1]["d"]), y(previo)))
    linea = " ".join(f"{a:.1f},{b:.1f}" for a, b in puntos)
    area = f"M{puntos[0][0]:.1f},{alto - abajo} L" + linea.replace(" ", " L") + f" L{puntos[-1][0]:.1f},{alto - abajo} Z"
    # los días con especies nuevas, marcados; el tamaño dice cuántas
    marcas = "".join(
        f'<circle class="w-dia-nuevo" cx="{x(d["d"]):.1f}" cy="{y(d["acumuladas"]):.1f}" r="{min(7, 2.5 + len(d["nuevas"])):.1f}">'
        f'<title>{fecha_corta(d["d"])}: +{len(d["nuevas"])}</title></circle>' for d in dias if d["nuevas"])
    if largo <= 75:  # pocas semanas: fechas cada semana
        paso = 7 if largo > 21 else 3
        corta = lambda d: t(f"{d.day} {MESES[d.month - 1][:3]}", f"{MONTHS[d.month - 1][:3]} {d.day}")
        etiquetas = "".join(
            f'<text class="eje" x="{x(inicio + timedelta(days=k)):.1f}" y="{alto - 5}" '
            f'text-anchor="{"start" if k == 0 else "middle"}">{corta(inicio + timedelta(days=k))}</text>'
            for k in range(0, largo, paso))
    else:
        etiquetas = "".join(
            f'<text class="eje" x="{x(date(anio, m, 1)):.1f}" y="{alto - 5}">{t("EFMAMJJASOND", "JFMAMJJASOND")[m - 1]}</text>'
            for m in range(1, 13) if inicio <= date(anio, m, 1) <= fin)
    ux, uy = puntos[-1]
    return (f'<svg class="grafica w-graf" viewBox="0 0 {ancho} {alto}" role="img" '
            f'aria-label="{t(f"De {lo} a {hi} especies en {anio}", f"From {lo} to {hi} species in {anio}")}">'
            f'<line class="w-base" x1="0" x2="{ancho - der}" y1="{alto - abajo}" y2="{alto - abajo}"/>'
            f'<path class="w-area" d="{area}"/><polyline class="w-linea" points="{linea}"/>{marcas}'
            f'<text class="w-valor" x="{ux + 9:.1f}" y="{uy + 5:.1f}">{hi}</text>{etiquetas}</svg>')

def nivel_cal(n: int, tope: int) -> int:
    """Intensidad de una celda del calendario (0 = escuchado sin nada; 1 a 4 = de menos a más)."""
    return 0 if n <= 0 else min(4, 1 + (3 * n) // max(1, tope))


def calendario_mes(anio: int, m: int, celdas: dict[int, tuple[int, str, str]], hoy: date, desde: date,
                   oidos: set[int] | None = None, etiqueta: str = "", titulo: str = "",
                   doradas: set[int] = frozenset()) -> str:
    """Un mes, lunes primero. `celdas`: día -> (intensidad, enlace, texto). Los días antes de `desde` o
    después de `hoy` van tenues; en `doradas`, los días en que una invitada descubrió una especie; los grabados sin dato (`oidos`), lisos; los que no se grabaron, punteados."""
    primero = date(anio, m, 1)
    n_dias = (date(anio + (m == 12), m % 12 + 1, 1) - primero).days
    partes = []
    for dia in range(1, n_dias + 1):
        f = date(anio, m, dia)
        estilo = f' style="grid-column-start:{f.weekday() + 1}"' if dia == 1 else ""
        if dia in celdas:
            k, href, txt = celdas[dia]
            hoy_c = (" c-hoy" if f == hoy else "") + (" c-oro" if dia in doradas else "")
            partes.append(f'<a class="c{k}{hoy_c}" href="{href}" title="{e(txt)}" aria-label="{e(txt)}"{estilo}>{dia}</a>')
        elif f > hoy or f < desde:
            partes.append(f'<span class="c-futuro"{estilo}>{dia}</span>')
        elif oidos is not None and dia in oidos:
            partes.append(f'<span class="c-no" title="{t("se grabó, no se escuchó", "recorded, not heard")}"{estilo}>{dia}</span>')
        else:
            partes.append(f'<span class="c-vacio" title="{t("sin grabar", "not recording")}"{estilo}>{dia}</span>')
    cabeza = "".join(f'<b aria-hidden="true">{x}</b>' for x in t("LMMJVSD", "MTWTFSS"))
    tit = f'<p class="cal-titulo">{titulo}</p>' if titulo else ""
    return f'{tit}<div class="cal" role="group" aria-label="{e(etiqueta or titulo)}">{cabeza}{"".join(partes)}</div>'


class Sitio:
    def __init__(self, est: Estacion, salida: Path, dir_fotos: Path, idioma: str = "es"):
        self.idioma = idioma
        self.est = est
        self.dir_fotos = dir_fotos
        self.cfg = est.cfg
        self.salida = salida
        # con Pillow se hacen las tarjetas para compartir de cada especie (tarjetas_especies); sin él, la foto del ave
        try:
            import PIL  # noqa: F401
            self.con_tarjetas = True
        except ImportError:
            self.con_tarjetas = False
        # lo que la ficha cuenta además de la estación: países y datos curiosos (ver info.py)
        archivo_info = dir_fotos.parent / "info.json"
        self.info = json.loads(archivo_info.read_text(encoding="utf-8")) if archivo_info.is_file() else {}
        # qué come cada especie, en porcentajes (EltonTraits; ver alimento.py)
        archivo_alimento = dir_fotos.parent / "alimento.json"
        self.alimento = json.loads(archivo_alimento.read_text(encoding="utf-8")) if archivo_alimento.is_file() else {}

    def escribir(self, ruta: str, contenido: str):
        destino = self.salida / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")

    def pagina(self, titulo: str, cuerpo: str, descripcion: str = "", ruta: str = "/", activa: str = "",
               imagen: str | None = None, privada: bool = False, indexar: bool = True, og: str | None = None) -> str:
        cfg = self.cfg
        en = IDIOMA[0] == "en"
        base = cfg["sitio_url"].rstrip("/")
        con_mapa = 'class="mapa"' in cuerpo
        extra_head = (f'<link rel="preload" as="image" href="/{e(imagen)}" fetchpriority="high">\n' if imagen else "")
        if con_mapa:
            extra_head += f'<link rel="stylesheet" href="/leaflet.css?v={self.version}">\n'
        extra_js = (f'<script src="/leaflet.js?v={self.version}" defer></script>\n'
                    f'<script src="/mapa.js?v={self.version}" defer></script>\n') if con_mapa else ""
        if 'class="pn-panel"' in cuerpo:
            extra_js += f'<script src="/panel.js?v={self.version}" defer></script>\n'
        if 'sm-captura"' in cuerpo:
            extra_js += f'<script src="/sumate.js?v={self.version}" defer></script>\n'
        url = base + u(ruta)
        # imagen al compartir: la foto del ave del día o de la especie; si la página no tiene, la tarjeta del sitio
        # (og.jpg / og-en.jpg, 1200×630, en estatico/)
        if og:  # una tarjeta hecha para compartir (1200×630), p. ej. la de una estación invitada
            og_imagen = (f'<meta property="og:image" content="{e(base + "/" + og)}">\n'
                         '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n')
        elif imagen:
            og_imagen = f'<meta property="og:image" content="{e(base + "/" + imagen)}">\n'
        else:
            og_imagen = (f'<meta property="og:image" content="{base}/{"og-en.jpg" if en else "og.jpg"}?v=3">\n'
                         '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n')
        og_imagen += (f'<meta property="og:site_name" content="{e(t(cfg["titulo"], cfg.get("titulo_en", "Bird Diary")))}">\n'
                      '<meta name="twitter:card" content="summary_large_image">\n'
                      f'<link rel="manifest" href="/{"manifest-en" if en else "manifest"}.webmanifest">\n')
        secciones = [("hoy", "/", t("Hoy", "Today")), ("especies", "/especies/", t("Especies", "Species")),
                     ("archivo", "/archivo/", t("Archivo", "Archive")), ("mapa", "/mapa/", t("Mapa", "Map")),
                     ("sonda", "/sonda/", t("Estación", "Station")), ("acerca", "/acerca/", t("Cómo funciona", "How it works"))]
        nav = "".join(f'<a href="{u(href)}"{ACTUAL if clave == activa else ""}>{txt}</a>' for clave, href, txt in secciones)
        desc = e(descripcion or t(f"Lo que escucha una estación de aves en {cfg['lugar']}.",
                                  f"What a bird-listening station hears in {cfg['lugar']}."))
        inicio = int(str(cfg.get("desde", "2026"))[:4])
        anios = f"{inicio}" if self.est.ahora.year <= inicio else f"{inicio}–{self.est.ahora.year}"
        titulo_sitio = t(cfg["titulo"], cfg.get("titulo_en", "Bird Diary"))
        lugar = self.est.lugar_actual or cfg["lugar"]  # dónde está la estación (cambia si viaja)
        # el mismo contenido en el otro idioma
        otra = ruta if en else "/en" + ruta
        idioma = (f'<a class="idioma" href="{otra}" hreflang="{"es" if en else "en"}" lang="{"es" if en else "en"}" '
                  f'title="{"Leer en español" if en else "Read in English"}">{ICONO_GLOBO}'
                  f'<span>{"ES" if en else "EN"}</span></a>')
        # un interruptor, como el del idioma: muestra la luna en modo claro y el sol en modo oscuro
        tema = (f'<button type="button" class="tema-boton" title="{t("Cambiar de modo claro u oscuro", "Switch light or dark mode")}" '
                f'aria-label="{t("Cambiar de modo claro u oscuro", "Switch light or dark mode")}">'
                f'{ICONO_TEMA["claro"]}{ICONO_TEMA["oscuro"]}</button>')
        # el panel es privado: que no salga en buscadores ni tenga versión en inglés
        enlaces = ('<meta name="robots" content="noindex, nofollow">\n' if privada or not indexar else
                   f'<link rel="canonical" href="{e(url)}">\n'
                   f'<link rel="alternate" hreflang="es" href="{e(base + ruta)}">\n'
                   f'<link rel="alternate" hreflang="en" href="{e(base + "/en" + ruta)}">\n'
                   f'<link rel="alternate" hreflang="x-default" href="{e(base + ruta)}">\n')
        if privada:
            idioma = ""
        # contacto y sitio del autor, como en el pie de PacketLens (config.json: "contacto" y "web_autor")
        contacto, web = cfg.get("contacto", "info@selvinmejia.com"), cfg.get("web_autor", "https://selvinmejia.com")
        sep = '<span class="sep" aria-hidden="true">·</span>'
        dominio = re.sub(r"^https?://(www\.)?", "", web or "").rstrip("/")
        firma = ((f'{sep}<a href="mailto:{e(contacto)}">{e(contacto)}</a>' if contacto else "")
                 + (f'{sep}<a href="{e(web)}" rel="noopener">{e(dominio)}</a>' if web else ""))
        cabecera = f'''<header class="cabecera">
  <a class="marca" href="{u("/")}">{AVE_SVG}
    <span><strong>{e(titulo_sitio)}</strong><small>{e(lugar)}</small></span></a>
  <nav class="nav-principal" aria-label="{t("Secciones", "Sections")}">{nav}</nav>
  <div class="ajustes"><button type="button" class="apoyar-boton" data-apoyar aria-haspopup="dialog" title="{t("Apoya la estación", "Support the station")}" aria-label="{t("Apoya la estación", "Support the station")}">{ICONO_CORAZON}</button>{idioma}{tema}</div>
</header>'''
        # pie: una sola línea centrada, como el de packetlens.selvinmejia.com. Los créditos de fotos, mapa, nombres de
        # lugares y clima (Open-Meteo pide atribución) están completos en Cómo funciona → Créditos
        pie = f'''<footer class="pie">
  <span>© {anios} {e(cfg.get("autor", "Selvin Mejía"))}</span>{firma}{sep}<a href="{u("/acerca/")}#creditos">{t("Créditos", "Credits")}</a>{sep}<button type="button" class="pie-apoyo-link" data-apoyar aria-haspopup="dialog">{ICONO_CORAZON}<span>{t("Apoya la estación", "Support the station")}</span></button>
</footer>
{self.ventana_apoyo()}'''
        if privada:
            # el panel es una herramienta aparte (como el de PacketLens): sin las secciones del sitio, sin estado de
            # la estación ni "Apoya la estación"; solo la marca, el modo claro/oscuro y un enlace al sitio en otra pestaña
            cabecera = f'''<header class="cabecera cabecera-panel">
  <span class="marca">{AVE_SVG}
    <span><strong>{e(titulo_sitio)}</strong><small>Panel privado</small></span></span>
  <div class="ajustes"><a class="ver-sitio" href="{u("/")}" target="_blank" rel="noopener">Ver el sitio <span aria-hidden="true">↗</span></a>{tema}</div>
</header>'''
            pie = ""
        return f'''<!DOCTYPE html>
<html lang="{"en" if en else "es"}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script>try{{var t=localStorage.getItem("aves-tema");if(t==="claro"||t==="oscuro")document.documentElement.dataset.tema=t;if(location.pathname==="/"&&localStorage.getItem("aves-idioma")==="en"&&document.referrer.indexOf(location.origin)!==0)location.replace("/en/")}}catch(e){{}}</script>
<title>{e(titulo)}</title>
<meta name="description" content="{desc}">
<meta property="og:type" content="website">
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{e(url)}">
<meta property="og:locale" content="{"en_US" if en else "es_GT"}">
{og_imagen}{enlaces}<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#f6f1e7">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/estilo.css?v={self.version}">
{extra_head}
</head>
<body>
{cabecera}
<main>
{cuerpo}
</main>
{pie}
<script src="/app.js?v={self.version}" defer></script>
{extra_js}
</body>
</html>
'''

    # ------------------------------------------------------------------ día

    # ------------------------------------------------------------------ apoyo (donaciones)

    def ventana_apoyo(self) -> str:
        """Ventana para apoyar la estación con PayPal (como en analizador.selvinmejia.com). Sin anuncios ni
        contenido de pago: la estación usa BirdNET, fotos y clima con licencias no comerciales."""
        montos = [("3", "$3", t("Un café", "A coffee")), ("5", "$5", t("Dos cafés", "Two coffees")),
                  ("10", "$10", t("Un almuerzo", "A lunch")), ("", t("Otro monto", "Other amount"), t("Tú eliges", "You choose"))]
        botones = "".join(
            f'<a class="apoyo-monto" href="{PAYPAL}{"/" + m + "USD" if m else ""}" target="_blank" rel="noopener" '
            f'data-monto="{m or "otro"}"><b>{e(cifra)}</b><span>{e(txt)}</span></a>' for m, cifra, txt in montos)
        return f'''<dialog class="apoyo" id="apoyo" aria-labelledby="apoyo-titulo">
  <form method="dialog" class="apoyo-cerrar-caja"><button class="apoyo-cerrar" aria-label="{t("Cerrar", "Close")}">×</button></form>
  <p class="apoyo-kicker">{ICONO_CORAZON}{t("Apoya la estación", "Support the station")}</p>
  <h2 id="apoyo-titulo">{t("¿Te gusta escuchar las aves?", "Enjoying the birds?")}</h2>
  <p class="apoyo-texto">{t("Este diario es gratis y sin anuncios. Tu apoyo ayuda a mantener la estación (micrófono, cargador, "
                          "repuestos) y a seguir mejorándolo.",
                          "This diary is free and ad-free. Your support helps keep the station running (microphone, charger, "
                          "spare parts) and keeps it improving.")}</p>
  <div class="apoyo-montos">{botones}</div>
  <p class="apoyo-gracias" role="status" hidden>{t("¡Gracias! Se abrió PayPal en otra pestaña.", "Thank you! PayPal opened in another tab.")}</p>
  <p class="apoyo-nota">{t("Se abre PayPal (paypal.me/crash88s) en otra pestaña.", "Opens PayPal (paypal.me/crash88s) in another tab.")}</p>
</dialog>'''

    # ------------------------------------------------------------------ la portada del día

    def portadas(self) -> dict:
        """Qué especie lleva la portada cada día, decidido en orden de fechas para que haya variedad:
          - una que ya salió en la portada descansa PAUSA_PORTADA días (no se repite la misma toda la semana);
          - una "residente" (se oyó en la mitad o más de los últimos 14 días) no es un hallazgo, aunque el modelo de
            BirdNET la marque como rara: aquí es de todos los días (p. ej. la Tórtola Turca).
        Devuelve {fecha: (especie, nivel, es_nueva, estrella)} y, aparte, las residentes de cada día."""
        if getattr(self, "_portadas", None) is None:
            elegidas, residentes_de, ultima_vez = {}, {}, {}
            dias = self.est.dias
            for i, dia in enumerate(dias):
                previos = [d for d in dias[max(0, i - 14):i] if (dia["d"] - d["d"]).days <= 14]
                veces: dict[str, int] = {}
                for d in previos:
                    for c in d["confirmadas"]:
                        veces[c["cientifico"]] = veces.get(c["cientifico"], 0) + 1
                residentes = ({c for c, k in veces.items() if k >= len(previos) * RESIDENTE}
                              if len(previos) >= 5 else set())
                descansan = {c for c, f in ultima_vez.items() if (dia["d"] - f).days <= PAUSA_PORTADA}
                residentes_de[dia["fecha"]] = residentes
                r = self._elegir_portada(dia, residentes | descansan)
                elegidas[dia["fecha"]] = r
                if r and not r[3]:
                    ultima_vez[r[0]["cientifico"]] = dia["d"]
            self._portadas = (elegidas, residentes_de)
        return self._portadas[0]

    def residentes(self, dia: dict) -> set:
        self.portadas()
        return self._portadas[1].get(dia["fecha"], set())

    @staticmethod
    def _elegir_portada(dia: dict, excluir: set) -> tuple[dict, tuple, bool, bool] | None:
        """El premio del día: la especie confirmada menos esperable ahí en esa época (la más rara) que no esté en
        `excluir`, con su nivel de rareza y si además es nueva para la estación. Si no queda ninguna especial (la más
        rara es común), la portada es para la estrella del día: la más escuchada (con foto, si se puede)."""
        conf = dia["confirmadas"]
        if not conf:
            return None
        candidatas = [x for x in conf if x["cientifico"] not in excluir or x["cientifico"] in dia["nuevas"]]
        p = min(candidatas, key=lambda x: (x["geo"] if x.get("geo") is not None else 1.0, -x["n"])) if candidatas else None
        nv = (nivel(p.get("geo")) or NIVELES[-1]) if p else NIVELES[-1]
        estrella = nv[1] in ("comun", "muy-comun")
        if estrella:
            p = max(conf, key=lambda x: (bool(x.get("foto")), x["n"], x["conf_max"]))
            nv = nivel(p.get("geo")) or NIVELES[-1]
        return p, nv, p["cientifico"] in dia["nuevas"], estrella

    def destacada(self, dia: dict) -> tuple[dict, tuple, bool, bool] | None:
        """La especie de la portada de ese día (ver portadas)."""
        return self.portadas().get(dia["fecha"]) or self._elegir_portada(dia, set())

    def descripcion_dia(self, dia: dict) -> str:
        """El texto corto que se ve al compartir el enlace (WhatsApp, redes), con el mismo estilo de la portada."""
        dest = self.destacada(dia)
        if not dest:
            return self.est.relato(dia)[0]
        p, nv, _, estrella = dest
        conf = dia["confirmadas"]
        n, det = len(conf), dia["detecciones"]
        if estrella:
            return (f'{t("La estrella del día", "Star of the day")}: {p["nombre"]}, '
                    f'{t("la más escuchada", "the most heard")} · '
                    f'{n} {plural(n, "especie", "especies", "species", "species")} · '
                    f'{miles(det)} {plural(det, "detección", "detecciones", "detection", "detections")}.')
        return (f'{t("El hallazgo del día", "Find of the day")}: {p["nombre"]} ({t(nv[2], nv[3])}) · '
                f'{n} {plural(n, "especie", "especies", "species", "species")} · '
                f'{miles(det)} {plural(det, "detección", "detecciones", "detection", "detections")}.')

    def portada_dia(self, dia: dict) -> str:
        """Arriba del día: el premio (la especie más rara que se oyó) en grande, como una carta coleccionable,
        un marcador con cuatro cifras y, si hace falta, hasta tres "momentos" de una línea."""
        conf = dia["confirmadas"]
        dest = self.destacada(dia)
        if not dest:  # nada confirmado todavía: una frase corta basta
            lead, resto = self.est.relato(dia)
            return (f'<h1 class="lead">{e(lead)}</h1>' + "".join(f"<p class='relato'>{e(r)}</p>" for r in resto))
        p, nv, es_nueva, estrella = dest
        curso = dia["en_curso"]
        clave = nv[1]
        nd = lambda n: f'{miles(n)} {plural(n, "detección", "detecciones", "detection", "detections")}'
        enlace = lambda x: f'<a href="{u("/especie/" + x["slug"] + "/")}">{e(x["nombre"])}</a>'
        nuevas = [x for x in conf if x["cientifico"] in dia["nuevas"]]
        kicker = (t("★ La estrella del día", "★ Star of the day") if estrella
                  else t("✦ ¡El hallazgo del día!", "✦ Find of the day!") if clave in ("muy-rara", "rara")
                  else t("✦ El hallazgo del día", "✦ Find of the day"))
        # qué tan especial es, en pocas palabras
        por_nivel = {"muy-rara": t("Casi nunca se oye aquí", "Hardly ever heard here"),
                     "rara": t("Rara aquí en esta época", "Rare here at this time of year"),
                     "poco-comun": t("No se oye todos los días", "Not heard every day"),
                     "comun": t("La menos común de hoy", "Today's least common"),
                     "muy-comun": t("La menos común de hoy", "Today's least common")}
        partes_linea = [t("La más escuchada hoy", "Heard the most today") if estrella else por_nivel[clave]]
        if es_nueva:
            partes_linea.append(t("primera vez en el diario", "first time in the diary"))
        partes_linea.append(nd(p["n"]))
        linea = " · ".join(partes_linea)
        f_ = p.get("foto")
        if f_:
            fondo = (f'background-color:{f_["color"]};' if f_.get("color") else "") + (
                f'background-image:url({f_["lqip"]});' if f_.get("lqip") else "")
            imagen = (f'<div class="portada-marco" style="{fondo}"><img src="/{e(f_["archivo"])}" alt="{t("Foto", "Photo")}: '
                      f'{e(p["nombre"])}" class="aparece" fetchpriority="high" decoding="async" '
                      f'onload="this.classList.add(\'lista\')" width="{f_["ancho"]}" height="{f_["alto"]}"></div>')
        else:
            imagen = f'<div class="portada-marco portada-sin-foto" aria-hidden="true">{AVE_SVG}</div>'
        # quién la oyó, dentro de la misma portada: así nadie la confunde con la estación invitada de ese día
        descubridora = self.est.red.get(p.get("primera_estacion")) if es_nueva else None
        if descubridora:
            autora = (f'<p class="portada-quien portada-quien-inv"><span class="hi-cara" aria-hidden="true">{avatar_estacion(descubridora)}<i>★</i></span>'
                      f'<span>{t("La descubrió la estación invitada ", "Discovered by guest station ")}{self.enlace_estacion(descubridora["id"])}</span></p>')
        elif es_nueva:
            autora = f'<p class="portada-quien">{ICONO_MICRO}<span>{t("La descubrió la estación principal", "Discovered by the main station")}</span></p>'
        elif dia["ids_invitadas"]:
            autora = f'<p class="portada-quien">{ICONO_MICRO}<span>{t("La escuchó ", "Heard by ")}{oyentes(p).replace(" y por ", " y ")}</span></p>'
        else:
            autora = ""
        heroe = (f'<figure class="portada {"portada-estrella" if estrella else "portada-r-" + clave}{" portada-inv" if descubridora else ""}"><a class="portada-enlace" href="{u("/especie/" + p["slug"] + "/")}" '
                 f'tabindex="-1" aria-hidden="true">{imagen}</a>'
                 f'<figcaption class="portada-texto"><p class="portada-kicker">{kicker}</p>'
                 f'<h1 class="portada-titulo">{enlace(p)}</h1>'
                 f'<p class="portada-linea">{linea}{"" if estrella else rareza(p, explicar=True)}</p>{autora}'
                 f'<p class="portada-megusta">{boton_megusta(p, mini=True)}</p></figcaption></figure>'
                 + (f'<p class="credito portada-credito">{credito(f_)}</p>' if f_ else ""))
        # marcador: cuatro cifras para entender el día de un vistazo
        n = len(conf)
        nn = len(dia["nuevas"])
        primera = conf[0]
        ultima = max(conf, key=lambda x: x["ultima"])
        rc = resumen_clima(dia, dia["hasta"] / 3600 if curso else None)
        tiles = [
            (t("Especies del día", "Species that day"), str(n),
             t(f'{nn} {"nueva" if nn == 1 else "nuevas"}', f"{nn} new") if nn
             else t(f'{dia["acumuladas"]} en el diario', f'{dia["acumuladas"]} in the diary')),
            (t("Cantos en total", "Songs in total"), miles(dia["detecciones"]),
             t(f'en {duracion(dia["segundos"])} de audio', f'in {duracion(dia["segundos"])} of audio')),
            (t("Primer canto", "First song"), hora(primera["primera"]), enlace(primera)),
        ]
        if rc:
            tiles.append((t("Clima", "Weather"), f'{icono_clima(rc)}{round(rc["min"])}–{round(rc["max"])}°',
                          t(f'{mm(rc["lluvia"])} mm de lluvia', f'{mm(rc["lluvia"])} mm of rain') if rc["lluvia"] >= 1
                          else (rc["cielo"] or t("sin lluvia", "no rain"))))
        else:
            tiles.append((t("Último canto", "Last song"), hora(ultima["ultima"]), enlace(ultima)))
        marcador = '<dl class="marcador">' + "".join(
            f'<div><dt>{k}</dt><dd>{v}</dd><dd class="m-nota">{nota}</dd></div>' for k, v, nota in tiles) + "</dl>"
        # momentos: lo que la portada no dijo, en una línea cada uno (máximo tres)
        momentos = []
        otras_nuevas = [x for x in nuevas if x is not p]
        if otras_nuevas:
            por_inv = lambda x: " " + chip_hallazgo(self.est.red.get(x.get("primera_estacion")))
            nombres = [enlace(x) + por_inv(x) for x in otras_nuevas[:2]] + (
                [t(f"{len(otras_nuevas) - 2} más", f"{len(otras_nuevas) - 2} more")] if len(otras_nuevas) > 2 else [])
            k = len(otras_nuevas)
            momentos.append(("m-nueva", "✦", (t(f'También nueva: {enumerar(nombres)}', f'Also new: {enumerar(nombres)}')
                                              if es_nueva else
                                              t(f'{"Nueva" if k == 1 else "Nuevas"} en el diario: {enumerar(nombres)}',
                                                f'New for the diary: {enumerar(nombres)}'))))
        residentes = self.residentes(dia)
        raras = [x for x in conf if x.get("geo") is not None and x["geo"] < RARA and x is not p
                 and x["cientifico"] not in residentes]
        if raras:
            r_ = min(raras, key=lambda x: x["geo"])
            momentos.append(("m-rara", "◆", t(f'Otra rareza: {enlace(r_)}', f'Another rarity: {enlace(r_)}') + rareza(r_)))
        activa = max(conf, key=lambda x: (x["n"], x["conf_max"]))
        if activa is not p:
            momentos.append(("m-voz", "♪", t(f'La más escuchada: {enlace(activa)} · {nd(activa["n"])}',
                                              f'Most heard: {enlace(activa)} · {nd(activa["n"])}')))
        lluvia = frase_lluvia(rc) if rc else None
        if lluvia:
            momentos.append(("m-lluvia", icono_clima({"lluvia": 1}), e(lluvia)))
        if not curso and n >= 2 and ultima is not primera:
            momentos.append(("m-ultima", "☾", t(f'La última en cantar: {enlace(ultima)}, a las {hora(ultima["ultima"])}',
                                                 f'Last to sing: {enlace(ultima)}, at {hora(ultima["ultima"])}')))
        lista = ('<ul class="momentos">' + "".join(
            f'<li class="{c}"><span class="m-icono" aria-hidden="true">{i}</span><span>{txt}</span></li>'
            for c, i, txt in momentos[:3]) + '</ul>') if momentos else ""
        # las invitadas de ese día y qué oyó cada una (antes iba junto a la fecha y parecía la autora de la portada)
        aportes = []
        for k in dia["ids_invitadas"]:
            suyas = [x for x in conf if k in (x.get("estaciones") or {})]
            que = (enumerar([enlace(x) for x in suyas]) if 0 < len(suyas) <= 3 else
                   t(f"{len(suyas)} aves", f"{len(suyas)} birds") if suyas else
                   t("todavía sin aves confirmadas", "no confirmed birds yet") if curso else t("sin aves confirmadas", "no confirmed birds"))
            r_ = self.est.red.get(k)
            aportes.append(f'<li><span class="da-cara" aria-hidden="true">{avatar_estacion(r_) if r_ else "🐣"}</span>'
                           f'<span>{self.enlace_estacion(k)}: {que}</span></li>')
        aporte = (f'<div class="dia-aportes"><p>{t("Lo que oyeron las estaciones invitadas", "What the guest stations heard")}</p>'
                  f'<ul>{"".join(aportes)}</ul></div>') if aportes else ""
        # lo de abajo es de todo el día, no del ave de la portada: va en su propio bloque, con título
        fecha_ = (t(f"{DIAS_SEMANA[dia['d'].weekday()]} {fecha_corta(dia['d'])}", f"{WEEKDAYS[dia['d'].weekday()]}, {fecha_corta(dia['d'])}"))
        titulo = t("El día hasta ahora", "The day so far") if curso else t("Resumen del día", "The day in numbers")
        nota = (t(f"Todas las aves del {fecha_}, no solo {con_articulo(p, True)}.", f"All the birds of {fecha_}, not just the {e(p['nombre'])}.")
                if n > 1 else t(f"Todo lo que se oyó el {fecha_}.", f"Everything heard on {fecha_}."))
        return (heroe + f'<section class="resumen-dia"><h2>{titulo}</h2><p class="nota">{nota}</p>{marcador}{lista}{aporte}'
                f'<p class="compartir-fila">{boton_compartir(self.descripcion_dia(dia))}</p></section>')

    def franja_red(self, dia: dict) -> str:
        """En la portada: las estaciones invitadas que escuchan para el diario, cada una con su enlace y lo que
        aportó ese día. Invita a conocerlas (y a sumarse)."""
        activas = [r for r in self.est.red.values() if r["activa"]]
        if not activas:
            return ""
        items = []
        for r in sorted(activas, key=lambda r: (self.est.orden_invitada(r["id"]), r["id"] not in dia["ids_invitadas"], -len(r["especies"]))):
            n_hoy = sum(1 for x in dia["confirmadas"] if r["id"] in (x.get("estaciones") or {}))
            emoji = avatar_estacion(r)
            det = (f'{n_hoy} {plural(n_hoy, "ave", "aves", "bird", "birds")}' if n_hoy else
                   f'{len(r["especies"])} {plural(len(r["especies"]), "especie", "especies", "species", "species")}')
            items.append(f'<li data-estacion="{r["id"]}"><a href="{u(f"/estacion/{r["id"]}/")}"><span class="fr-emoji" aria-hidden="true">{emoji}</span>'
                         f'<span class="fr-nombre">{t(f"«{e(r["nombre"])}»", f"“{e(r["nombre"])}”")}</span>'
                         f'<span class="fr-det">{det}</span></a></li>')
        return (f'<section class="franja-red"><p class="fr-titulo">{t("También escuchan para el diario", "Also listening for the diary")}</p>'
                f'<ul>{"".join(items)}</ul>'
                f'<p class="fr-pie"><a href="{u("/estaciones/")}">{t("La red de estaciones", "The station network")} →</a> · '
                f'<a href="{u("/sumate/")}">{t("Suma tu teléfono", "Add your phone")} →</a></p></section>')

    def cuerpo_dia(self, dia: dict, anterior: dict | None, siguiente: dict | None, aviso: str = "",
                   portada: bool = False) -> str:
        conf = dia["confirmadas"]
        primer_dia = dia["fecha"] == self.est.dias[0]["fecha"]
        tarjetas = "\n".join(tarjeta(x, x["cientifico"] in dia["nuevas"], self.est, dia) for x in conf)
        posibles = ""
        if dia["posibles"]:
            def quien_la_oyo(x: dict) -> str:
                """Qué estación la oyó: solo los días con invitadas (los demás, todo es de la principal)."""
                if not dia.get("ids_invitadas"):
                    return ""
                partes = ([t("la estación principal", "the main station")] if not x["solo_invitadas"] else []) + [
                    self.enlace_estacion(k) for k in x["ids_invitadas"]]
                return f'<small class="p-estacion">{ICONO_MICRO}{t("La oyó ", "Heard by ")}{enumerar(partes)}</small>'
            items = "".join(
                f'<li>{foto_grande(x)}<span class="p-txt"><strong>{e(x["nombre"])}</strong>'
                f'<i>{e(x["cientifico"])}</i><small>{rareza(x)} {t("se oyó a las", "heard at")} {hora(x["primera"])}</small>'
                f'{quien_la_oyo(x)}</span></li>' for x in dia["posibles"])
            np_ = len(dia["posibles"])
            posibles = (f'<details class="posibles" open><summary><span class="p-titulo">'
                        f'{t("Visitas fugaces", "Fleeting visitors")}</span><span class="p-cuenta">{np_}</span></summary>'
                        f'<p class="nota">' + t("Se oyeron una sola vez, sin la seguridad suficiente para entrar al diario. "
                                                "¿Andaban por ahí? Puede que sí.",
                                                "Heard just once, without enough certainty to make the diary. "
                                                "Were they around? Maybe.")
                        + f'</p><ul class="tarjetas-mini">{items}</ul></details>')
        nav = self.nav_dias(dia, anterior, siguiente)
        bloque_grafica = ""
        if dia["detecciones"]:
            pico = max(range(24), key=lambda h: dia["por_hora"][h])
            rc = resumen_clima(dia)
            clima_txt = (f'<p class="clima-linea"><span class="clima-etq">{t("Clima", "Weather")}</span> {e(linea_clima(rc))}'
                         + (f' <span class="nota">({t("lo que falta del día es pronóstico", "the rest of the day is a forecast")})</span>'
                            if dia["en_curso"] else "") + '</p>') if rc else ""
            bloque_grafica = (f'<section class="panel"><h2>{t("Actividad por hora", "Activity by hour")}</h2>'
                              f'<p class="nota">' + t(f'Cantos de las especies confirmadas; la foto es el ave que más '
                                                      f'cantó en cada hora. La más movida fue de {pico}:00 a {pico + 1}:00.',
                                                      f'Songs of confirmed species; the photo is the bird heard most in '
                                                      f'each hour. The busiest was {pico}:00 to {pico + 1}:00.')
                              + f'</p>{clima_txt}{grafica_horas(dia, self.sol(dia), self.horario_horas())}</section>')
        # orden: las aves del día, cuándo cantaron, las visitas fugaces y, al final, dónde
        lista = (f'<section><h2>{t("En orden de aparición", "In order of appearance")}</h2>'
                 f'<p class="nota">{t("La hora de cada ave es la primera vez que se oyó ese día.", "The time shown is when each bird was first heard that day.")}</p>'
                 f'<ol class="aves">{tarjetas}</ol>'
                 f'</section>' if conf else "")
        lista += bloque_grafica + posibles
        if portada:
            lista += self.franja_red(dia)
        if any(x["por_lugar"] for x in conf):
            lista += self.bloque_mapa(t("Dónde se escuchó", "Where it was heard"), fecha=dia["fecha"], alto=300,
                                      selector=False)
        lugares_dia = (" · " + e(enumerar(dia["lugares_nombres"]))) if dia["lugares_nombres"] else ""
        aviso_resumen = ""
        if dia is self.est.dias[-1] and self.est.ahora.month in (12, 1):
            a_ = self.est.ahora.year if self.est.ahora.month == 12 else self.est.ahora.year - 1
            if any(d["d"].year == a_ for d in self.est.dias):
                aviso_resumen = (f'<a class="ir-resumen ir-resumen-chico" href="{u(f"/resumen/{a_}/")}"><span class="ir-chispa" '
                                 f'aria-hidden="true">✦</span><span><strong>{t(f"Ya está el resumen de {a_}", f"The {a_} review is here")}'
                                 f'</strong></span><span class="ir-flecha" aria-hidden="true">→</span></a>')
        return f'''<article class="entrada">
  {aviso}<p class="fecha"><a href="{u("/dia/" + dia["fecha"] + "/")}">{fecha_larga(dia["d"])}</a>{lugares_dia}</p>
  {self.portada_dia(dia)}
  {aviso_resumen}
  {lista}
  {nav}
</article>'''

    def horario_horas(self) -> tuple[int, int]:
        """Horas enteras del horario de grabación, p. ej. (0, 24) o (4, 20)."""
        h = self.cfg["horario"]
        ini, fin = int(h["inicio"][:2]), int(h["fin"][:2]) + (1 if int(h["fin"][3:5]) else 0)
        return (0, 24) if fin <= ini else (ini, fin)

    def sol(self, dia: dict) -> tuple[float, float] | None:
        """Amanecer y atardecer donde estaba la estación ese día (o en el punto de config.json)."""
        la, lo = dia["lugares"][0] if dia.get("lugares") else (self.cfg["latitud"], self.cfg["longitud"])
        return sol_del_dia(dia["d"], la, lo, self.est.tz)

    # ------------------------------------------------------------------ resto

    def barra_actualizar(self) -> str:
        """Botón "Escuchar lo de hoy ahora" (ver app.js y /api/actualizar del Worker). Vive en el panel privado:
        pide la sesión de Google del panel."""
        curso = t(" Se actualiza solo cada 2 horas.", " It updates itself every 2 hours.")
        clave = t("Clave del botón", "Button password")
        return (f'<div class="actualizar" data-generado="{self.generado}">'
                f'<p class="act-texto"><span class="act-hora">{t("Diario actualizado", "Diary updated")}: '
                f'{hora(self.est.ahora.hour * 3600 + self.est.ahora.minute * 60)}</span>.{curso}</p>'
                f'<button type="button" class="act-boton">'
                f'{ICONO_CANDADO}{t("Escuchar lo de hoy ahora", "Listen to today now")}</button>'
                f'<form class="act-clave" hidden><input type="password" autocomplete="current-password" '
                f'placeholder="{clave}" aria-label="{clave}" required>'
                f'<button type="submit">{t("Guardar", "Save")}</button></form>'
                f'<p class="act-mensaje" role="status" aria-live="polite"></p></div>')

    def aviso_hoy_vacio(self, hoy: dict) -> str:
        """Arriba de la portada cuando el día de hoy todavía no tiene aves confirmadas."""
        prox = self.est.proxima_revision()
        return (f'<p class="aviso-hoy"><span class="punto-vivo" aria-hidden="true"></span>'
                f'<span>{t(f"Hoy la estación sigue escuchando y BirdNET revisa el audio {prox}; mientras tanto, esto fue lo último:", f"Today the station keeps listening and BirdNET reviews the audio {prox}; meanwhile, here is the latest:")}'
                f' <a href="{u("/dia/" + hoy["fecha"] + "/")}">{t("Ver hoy", "See today")} →</a></span></p>\n  ')

    def cuerpo_vacio(self) -> str:
        return f'''<article class="entrada">
  <p class="fecha">{t("Muy pronto", "Coming soon")}</p>
  <h1 class="lead">{t("La estación todavía no ha escuchado nada.", "The station hasn't heard anything yet.")}</h1>
  <p class="relato">{t("La estación graba todo el día y BirdNET revisa el audio cada 2 horas. La primera "
                       "entrada de este diario aparece entonces, o antes si alguien toca «Escuchar lo de hoy ahora».",
                       "The station records all day and BirdNET reviews the audio every 2 hours. The "
                       "first entry of this diary appears then, or sooner if someone taps “Listen to today now”.")}</p>
  <p class="relato"><a href="{u("/acerca/")}">{t("Cómo funciona", "How it works")} →</a></p>
</article>'''

    # ------------------------------------------------------------------ ir a otro día / otra especie
    # Tarjetas al pie: a la izquierda el anterior, a la derecha el siguiente (con fecha, cuántas especies y las caras
    # de las más escuchadas), y al centro el archivo. Con ← y → del teclado también se cambia (app.js).

    @staticmethod
    def _tarjeta_nav(href: str, sentido: str, etiqueta: str, titulo: str, detalle: str, caras: list[dict]) -> str:
        flecha = ('<path d="M15 5l-7 7 7 7"/>' if sentido == "prev" else '<path d="M9 5l7 7-7 7"/>')
        fotos = "".join(miniatura(x, "dn-cara") for x in caras)
        return (f'<a class="dn dn-{sentido}" href="{href}" rel="{sentido}">'
                f'<span class="dn-flecha" aria-hidden="true"><svg viewBox="0 0 24 24">{flecha}</svg></span>'
                f'<span class="dn-txt"><small>{etiqueta}</small><strong>{titulo}</strong>'
                + (f'<span>{detalle}</span>' if detalle else "") + '</span>'
                + (f'<span class="dn-caras" aria-hidden="true">{fotos}</span>' if fotos else "") + '</a>')

    def nav_dias(self, dia: dict, anterior: dict | None, siguiente: dict | None) -> str:
        def fecha_nav(d: date) -> str:
            return t(f"{DIAS_SEMANA[d.weekday()].capitalize()} {d.day} de {MESES[d.month - 1]}",
                     f"{WEEKDAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}")

        def tarjeta_dia(d: dict, sentido: str) -> str:
            conf = sorted(d["confirmadas"], key=lambda x: -x["n"])
            n, nn = len(conf), len(d["nuevas"])
            detalle = (f'{n} {plural(n, "especie", "especies", "species", "species")}'
                       + (f' · {nn} {plural(nn, "nueva", "nuevas", "new", "new")}' if nn else "")) if n else \
                t("sin aves confirmadas", "no confirmed birds")
            inv = {q["id"]: q for _, q in self.est.de_invitadas(d)}
            if inv:
                detalle += "".join(f' <span class="dn-oro">★ {t(f"«{e(q["nombre"])}»", f"“{e(q["nombre"])}”")}</span>' for q in inv.values())
            return self._tarjeta_nav(u("/dia/" + d["fecha"] + "/"), sentido,
                                     t("Día anterior", "Previous day") if sentido == "prev" else t("Día siguiente", "Next day"),
                                     fecha_nav(d["d"]), detalle, [x for x in conf if x.get("foto")][:3])

        izq = (tarjeta_dia(anterior, "prev") if anterior else
               f'<span class="dn dn-vacio dn-prev">{t("Aquí empezó el diario", "The diary started here")}</span>')
        der = (tarjeta_dia(siguiente, "next") if siguiente else
               f'<span class="dn dn-vacio dn-next">{t("Mañana, más cantos", "More songs tomorrow")}</span>')
        archivo = (f'<a class="dn-centro" href="{u(self.ruta_anio(dia["d"].year))}">'
                   f'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/>'
                   f'<path d="M3.5 10h17M8 3v4M16 3v4"/></svg><span>{t("Archivo", "Archive")}</span></a>')
        return f'<nav class="dias-nav" aria-label="{t("Otros días", "Other days")}">{izq}{archivo}{der}</nav>'

    def nav_especies(self, anterior: dict | None, siguiente: dict | None) -> str:
        def tarjeta_esp(v: dict, sentido: str) -> str:
            return self._tarjeta_nav(u("/especie/" + v["slug"] + "/"), sentido,
                                     t("Especie anterior", "Previous species") if sentido == "prev" else t("Siguiente especie", "Next species"),
                                     e(v["nombre"]), f'<i>{e(v["cientifico"])}</i>', [v] if v.get("foto") else [])
        izq = tarjeta_esp(anterior, "prev") if anterior else '<span class="dn dn-vacio dn-prev"></span>'
        der = tarjeta_esp(siguiente, "next") if siguiente else '<span class="dn dn-vacio dn-next"></span>'
        todas = (f'<a class="dn-centro" href="{u("/especies/")}"><svg viewBox="0 0 24 24" aria-hidden="true">'
                 f'<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/>'
                 f'<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/></svg>'
                 f'<span>{t("Todas", "All")}</span></a>')
        return f'<nav class="dias-nav" aria-label="{t("Otras especies", "Other species")}">{izq}{todas}{der}</nav>'

    def ruta_anio(self, anio: int) -> str:
        """El año más reciente vive en /archivo/; los anteriores en /archivo/AAAA/."""
        return "/archivo/" if anio == self.est.dias[-1]["d"].year else f"/archivo/{anio}/"

    def cuerpo_archivo(self, anio: int | None = None) -> str:
        h1 = f'<h1 class="sr-only">{t("Archivo", "Archive")}</h1>'
        if not self.est.dias:
            return h1 + f'<p class="relato">{t("Todavía no hay días en el diario.", "No days in the diary yet.")}</p>'
        todos = self.est.dias
        primer_dia = todos[0]
        anios = sorted({d["d"].year for d in todos}, reverse=True)
        anio = anio or anios[0]
        dias = [d for d in todos if d["d"].year == anio]
        # la intensidad del calendario es la misma en todo el sitio: el día con más especies marca el máximo
        tope = max((len(d["confirmadas"]) for d in todos), default=0) or 1
        partes = [h1]
        if len(anios) > 1:
            pestanas = "".join(
                f'<a href="{u(self.ruta_anio(a))}"{ACTUAL if a == anio else ""}>{a}</a>' for a in anios)
            partes.append(f'<nav class="anios" aria-label="{t("Años", "Years")}">{pestanas}</nav>')
        # resumen del año
        especies = {x["cientifico"] for d in dias for x in d["confirmadas"]}
        record = max(dias, key=lambda d: (len(d["confirmadas"]), d["fecha"]))
        nd, ne = len(dias), len(especies)
        desde = (t(f' (desde el {fecha_corta(primer_dia["d"])})', f' (since {fecha_corta(primer_dia["d"])})')
                 if primer_dia["d"].year == anio else "")
        resumen = t(f'<strong>{anio}</strong>: {nd} {"día escuchado" if nd == 1 else "días escuchados"}{desde} · '
                    f'{ne} {"especie" if ne == 1 else "especies"}.',
                    f'<strong>{anio}</strong>: {nd} {"day" if nd == 1 else "days"} of listening{desde} · {ne} species.')
        if record["confirmadas"] and nd > 1:
            nr = len(record["confirmadas"])
            enlace = f'<a href="{u("/dia/" + record["fecha"] + "/")}">{fecha_corta(record["d"])}</a>'
            resumen += " " + t(f'Día récord: {enlace}, con {nr} {"especie" if nr == 1 else "especies"}.',
                               f'Record day: {enlace}, with {nr} species.')
        leyenda = (f'<span class="cal-leyenda" aria-hidden="true">{t("menos", "fewer")}'
                   + "".join(f'<i class="c{k}"></i>' for k in range(1, 5)) + f'{t("más especies", "more species")}</span>')
        partes.append(f'<p class="relato archivo-resumen">{resumen}</p>')
        en_curso = anio == self.est.ahora.year
        partes.append(f'<a class="ir-resumen" href="{u(f"/resumen/{anio}/")}"><span class="ir-chispa" aria-hidden="true">✦</span>'
                      f'<span><strong>{t(f"Resumen de {anio}", f"{anio} in review")}</strong>'
                      f'<small>{t("Hasta ahora: " if en_curso else "", "So far: " if en_curso else "")}'
                      f'{t("el ave del año, la joya, los récords y el clima", "bird of the year, the gem, records and weather")}</small></span>'
                      f'<span class="ir-flecha" aria-hidden="true">→</span></a>')
        # meses, del más reciente al más viejo; sólo el más reciente abierto
        meses: dict[int, list[dict]] = {}
        for d in reversed(dias):
            meses.setdefault(d["d"].month, []).append(d)
        hoy = self.est.ahora.date()
        for i, (m, ds) in enumerate(meses.items()):
            partes.append(self.mes_archivo(anio, m, ds, tope, hoy, abierto=(i == 0), primer_dia=primer_dia,
                                           leyenda=leyenda))
        return "".join(partes)

    def mes_archivo(self, anio, m, ds, tope, hoy, abierto, primer_dia, leyenda) -> str:
        # resumen del mes: días, especies y las 3 más escuchadas
        cuenta: dict[str, dict] = {}
        for d in ds:
            for x in d["confirmadas"]:
                c = cuenta.setdefault(x["cientifico"], {**x, "n": 0, "dias_mes": 0})
                c["n"] += x["n"]
                c["dias_mes"] += 1
        top = sorted(cuenta.values(), key=lambda x: -x["n"])[:3]
        nuevas_mes = [x for d in reversed(ds) for x in d["confirmadas"] if x["cientifico"] in d["nuevas"]]
        nuevas = len(nuevas_mes)
        nd, ne = len(ds), len(cuenta)
        datos = [f'{nd} {plural(nd, "día", "días", "day", "days")}',
                 f'{ne} {plural(ne, "especie", "especies", "species", "species")}']
        if nuevas:
            datos.append(f'<span class="sello sello-nueva">{nuevas} {plural(nuevas, "nueva", "nuevas", "new", "new")}</span>')
        caras = (f'<span class="a-caras">{"".join(miniatura(x, "a-foto") for x in top)}</span>' if top else "")
        nombre = t(MESES[m - 1].capitalize(), MONTHS[m - 1])
        # calendario: lunes primero; cada día escuchado se pinta según cuántas especies tuvo
        celdas, doradas = {}, set()
        for d in ds:
            n = len(d["confirmadas"])
            txt = f'{fecha_corta(d["d"])}: {n} {plural(n, "especie", "especies", "species", "species")}'
            inv = self.est.de_invitadas(d)
            if inv:
                doradas.add(d["d"].day)
                txt += " · " + "; ".join(t(f'«{q["nombre"]}» descubrió: {x["nombre"]}', f'“{q["nombre"]}” discovered: {x["nombre"]}') for x, q in inv)
            celdas[d["d"].day] = (nivel_cal(n, tope), u("/dia/" + d["fecha"] + "/"), txt)
        calendario = (f'<div class="cal-caja">{calendario_mes(anio, m, celdas, hoy, primer_dia["d"], etiqueta=f"{nombre} {anio}", doradas=doradas)}'
                      f'{leyenda}'
                      + (f'<span class="cal-leyenda cal-leyenda-oro" aria-hidden="true"><i>★</i>{t("una invitada descubrió una especie", "a guest discovered a species")}</span>' if doradas else "")
                      + '</div>')
        # lo mejor del mes, al lado del calendario
        destacados = []
        if top:
            maximo = top[0]["n"]
            filas_top = "".join(
                f'<li>{miniatura(x, "a-foto")}<span class="mt-txt"><a href="{u("/especie/" + x["slug"] + "/")}">{e(x["nombre"])}</a>'
                f'<span class="mt-barra"><span style="width:{max(3, x["n"] / maximo * 100):.1f}%"></span></span></span>'
                f'<span class="mt-n">{miles(x["n"])}</span></li>' for x in top)
            destacados.append(f'<p class="mes-etq">{t("Las más escuchadas", "Most heard")}</p><ol class="mes-top">{filas_top}</ol>')
        inv_mes = [par for d in ds for par in self.est.de_invitadas(d)]
        if inv_mes:
            filas_inv = "".join(
                f'<li>{miniatura(x, "a-foto")}<a href="{u("/especie/" + x["slug"] + "/")}">{e(x["nombre"])}</a>{chip_hallazgo(q)}</li>'
                for x, q in inv_mes)
            destacados.append(f'<div class="mes-inv"><p class="mes-etq">★ {t("Descubiertas por las invitadas", "Discovered by guest stations")}</p>'
                              f'<ul>{filas_inv}</ul></div>')
        de_inv = {x["cientifico"] for x, _ in inv_mes}
        nuevas_mes = [x for x in nuevas_mes if x["cientifico"] not in de_inv]
        nuevas = len(nuevas_mes)
        if nuevas_mes:
            nombres = [f'<a href="{u("/especie/" + x["slug"] + "/")}">{e(x["nombre"])}</a>' for x in nuevas_mes[:4]]
            if nuevas > 4:
                nombres.append(t(f"{nuevas - 4} más", f"{nuevas - 4} more"))
            destacados.append(f'<p class="mes-etq">{t("Descubiertas por la estación principal", "Discovered by the main station") if inv_mes else t("Nuevas para el diario", "New for the diary")}</p>'
                              f'<p class="mes-linea"><span class="mes-chispa" aria-hidden="true">✦</span><span>{enumerar(nombres)}</span></p>')
        climas = [rc for rc in (clima_hasta_ahora(d) for d in ds) if rc]
        if climas:
            lluviosos = [rc for rc in climas if rc["lluvia"] >= 1]
            mm_mes = sum(rc["lluvia"] for rc in climas)
            txt_ll = (t(f'{len(lluviosos)} {plural(len(lluviosos), "día", "días", "", "")} con lluvia ({mm(mm_mes)} mm)',
                        f'{len(lluviosos)} rainy {plural(len(lluviosos), "", "", "day", "days")} ({mm(mm_mes)} mm)')
                      if lluviosos else t("sin lluvia", "no rain"))
            destacados.append(f'<p class="mes-etq">{t("Clima", "Weather")}</p><p class="mes-linea">'
                              f'{icono_clima({"lluvia": 1 if lluviosos else 0, "cielo_codigo": 1})}'
                              f'{round(min(rc["min"] for rc in climas))}–{round(max(rc["max"] for rc in climas))} °C · {txt_ll}</p>')
        arriba = (f'<div class="mes-arriba">{calendario}'
                  + (f'<div class="mes-destacados">{"".join(destacados)}</div>' if destacados else "") + '</div>')
        # lista de días: tarjetas con fecha, caras, la más escuchada, cuándo cantaron y el clima
        filas = []
        for d in ds:
            c = d["confirmadas"]
            topd = max(c, key=lambda x: x["n"]) if c else None
            if topd:
                primera = t(f'más escuchada: {e(topd["nombre"])}', f'most heard: {e(topd["nombre"])}')
            elif d["en_curso"]:
                primera = t(f'todavía sin especies confirmadas · BirdNET revisa {self.est.proxima_revision()}',
                            f'no confirmed species yet · BirdNET reviews {self.est.proxima_revision()}')
            else:
                primera = t("sin especies confirmadas", "no confirmed species")
            nn = len(d["nuevas"])
            sello = (f'<span class="sello sello-nueva">{nn} {plural(nn, "nueva", "nuevas", "new", "new")}</span>'
                     if d["nuevas"] else "")
            mini = (f'<span class="a-caras">{"".join(miniatura(x, "a-foto") for x in sorted(c, key=lambda x: -x["n"])[:4])}</span>'
                    if c else '<span class="a-caras"><span class="a-foto sin-foto"></span></span>')
            dia_sem = t(DIAS_SEMANA[d["d"].weekday()][:3], WEEKDAYS[d["d"].weekday()][:3])
            n = len(c)
            rc = resumen_clima(d, d["hasta"] / 3600 if d["en_curso"] else None)
            clima = ""
            if rc:
                ll = f'<span class="a-mm">{mm(rc["lluvia"])} mm</span>' if rc["lluvia"] >= 1 else ""
                clima = (f'<span class="a-clima" title="{e(linea_clima(rc))}">{icono_clima(rc)}'
                         f'<span>{round(rc["min"])}–{round(rc["max"])}°</span>{ll}</span>')
            act = (f'<span class="a-act" title="{t("Cuándo cantaron, de 0 a 24 h", "When they sang, 0–24 h")}">'
                   f'{mini_actividad(d["por_hora"])}</span>' if d["detecciones"] else '<span class="a-act"></span>')
            hoy_c = " a-hoy" if d["d"] == hoy else ""
            inv = self.est.de_invitadas(d)
            hallazgos = (f'<span class="a-hallazgos">{"".join(chip_hallazgo(q, x["nombre"], enlace=False) for x, q in inv)}</span>'
                         if inv else "")
            hoy_c += " a-inv" if inv else ""
            filas.append(
                f'<li><a class="a-dia{hoy_c}" href="{u("/dia/" + d["fecha"] + "/")}">'
                f'<span class="a-fecha"><b>{d["d"].day}</b><small>{dia_sem}</small></span>{mini}'
                f'<span class="a-cuerpo"><span class="a-l1"><strong>{n} {plural(n, "especie", "especies", "species", "species")}</strong>'
                f'{sello}</span><span class="a-txt">{primera}</span>{hallazgos}</span>{act}{clima}'
                f'<span class="a-ir" aria-hidden="true">›</span></a></li>')
        return (f'<details class="mes" id="{anio}-{m:02d}"{" open" if abierto else ""}>'
                f'<summary><span class="mes-nombre">{nombre} <span class="mes-anio">{anio}</span></span>'
                f'<span class="mes-datos">{" · ".join(datos)}</span>{caras}</summary>'
                f'<div class="mes-cuerpo">{arriba}<ul class="archivo">{"".join(filas)}</ul></div></details>')

    def cuerpo_especies(self) -> str:
        # número de descubrimiento (1 = la primera que escuchó la estación) y orden inicial: la más reciente primero
        descubrimiento = {v["cientifico"]: i for i, v in enumerate(
            sorted(self.est.vida.values(), key=lambda v: (v["primera_fecha"], v["primera_hora"])), 1)}
        vida = sorted(self.est.vida.values(), key=lambda v: (v["ultima_fecha"], v["ultima_hora"]), reverse=True)

        def cuando(fecha_iso: str) -> str:  # app.js lo cambia a "hoy" o "ayer" según la fecha de quien lo ve
            return (f'<time datetime="{fecha_iso}" data-relativa>'
                    f'{fecha_corta(date.fromisoformat(fecha_iso), True)}</time>')
        total = self.cfg["especies_en_guatemala"]
        n = len(vida)
        pct = n / total * 100
        partes = [f'<h1 class="sr-only">{t("Especies", "Species")}</h1>',
                  '<p class="lead lead-chico">' + t(f'{n} {"especie" if n == 1 else "especies"} de las más de {total} '
                                                    f'que tiene Guatemala.',
                                                    f'{n} of the more than {total} bird species in Guatemala.') + '</p>',
                  f'<div class="medidor" role="img" aria-label="{n} / {total}"><span style="width:{min(100, pct):.2f}%"></span></div>',
                  self.filtros_especies(vida)]
        if not vida:
            partes.append(f'<p class="relato">{t("Todavía ninguna.", "None yet.")}</p>')
        raras = sorted((v for v in vida if v.get("geo") is not None and v["geo"] < RARA), key=lambda v: v["geo"])[:6]
        if raras:
            tarjetas_raras = "".join(
                f'<li><a href="{u("/especie/" + v["slug"] + "/")}">{foto_grande(v)}</a><span class="p-txt"><strong>'
                f'<a href="{u("/especie/" + v["slug"] + "/")}">{e(v["nombre"])}</a></strong>'
                f'<i>{e(v["cientifico"])}</i><small>{rareza(v)} · {fecha_corta(date.fromisoformat(v["primera_fecha"]))}'
                f'</small>{chip_hallazgo(self.est.red.get(v.get("descubierta_id")))}</span></li>' for v in raras)
            partes.insert(3,
                f'<section class="raras"><h2>✦ {t("Las más exóticas hasta ahora", "The most exotic so far")}</h2>'
                f'<p class="nota">' + t(f"Especies que casi no se esperan aquí en esa época del año: el modelo geográfico "
                                        f"de BirdNET, que aprende de millones de avistamientos de eBird, les da menos de "
                                        f"{round(RARA * 100)}% de probabilidad. Las más raras, primero.",
                                        f"Species hardly expected here at that time of year: BirdNET's geographic model, "
                                        f"trained on millions of eBird sightings, gives them under {round(RARA * 100)}% "
                                        f"probability. Rarest first.")
                + f'</p><ul class="tarjetas-mini">{tarjetas_raras}</ul></section>'
                + f'<h2>{t("Todas las especies", "All species")}</h2>')
        items = []
        for v in vida:
            i = descubrimiento[v["cientifico"]]
            d0 = date.fromisoformat(v["primera_fecha"])
            oficial = "" if v["oficial"] == v["nombre"] else f'{e(v["oficial"])} · '
            ultima = (f'{t("Última vez", "Last heard")}: <a href="{u("/dia/" + v["ultima_fecha"] + "/")}#{v["slug"]}">'
                      f'{cuando(v["ultima_fecha"])}</a>, {t("a las", "at")} {hora(v["ultima_hora"])} · ')
            nv_ = nivel(v.get("geo"))
            buscar = " ".join([v["nombre"], v["oficial"], v["cientifico"]])
            items.append(f'''<li class="ave ave-vida" id="{v["slug"]}" data-nivel="{nv_[1] if nv_ else ""}" data-buscar="{e(sin_tildes(buscar))}" data-ultima="{v["ultima_fecha"]}T{int(v["ultima_hora"]):05d}"
    data-primera="{v["primera_fecha"]}T{int(v["primera_hora"]):05d}" data-n="{v["detecciones"]}" data-nombre="{e(v["nombre"])}">
  <span class="ave-num" title="{t(f"La {i}.ª especie del diario", f"Species no. {i} in the diary")}"><small>{t("n.º", "no.")}</small>{i}</span>
  <div class="ave-ficha">
    {foto_grande(v, u("/especie/" + v["slug"] + "/"))}
    <div class="ave-cuerpo">
    <h3><a href="{u("/especie/" + v["slug"] + "/")}">{e(v["nombre"])}</a>{rareza(v)}</h3>
    <p class="ave-sub">{oficial}<i>{e(v["cientifico"])}</i></p>
    <p class="ave-datos">{ultima}{t("Descubierta", "Discovered")}: <a href="{u("/dia/" + v["primera_fecha"] + "/")}#{v["slug"]}">{fecha_corta(d0, True)}</a>, {t("a las", "at")} {hora(v["primera_hora"])} ·
      {v["dias"]} {plural(v["dias"], "día", "días", "day", "days")} · {miles(v["detecciones"])} {plural(v["detecciones"], "detección", "detecciones", "detection", "detections")}</p>
    {chip_hallazgo(self.est.red.get(v.get("descubierta_id")))}
    {botones_escuchar(v, v["mejor"], t("Escuchar la mejor grabación", "Play the best recording"), extra=compartir_ave(v))}
    {reproductor(v["mejor"], v["nombre"], t("Mejor grabación", "Best recording") + ": " + fecha_corta(date.fromisoformat(v["mejor_fecha"]))) if v["mejor"] else ""}
    {creditos(v)}
    <p class="ave-datos"><a href="{u("/especie/" + v["slug"] + "/")}">{t("Todo sobre esta especie", "All about this species")} →</a>{f' · <a href="{u("/mapa/")}?especie={v["slug"]}">{t("Ver dónde se escuchó", "See where it was heard")} →</a>' if v["slug"] in self.slugs_mapa else ""}</p>
    </div>
  </div>
</li>''')
        partes.append(f'<ol class="aves">{"".join(items)}</ol>')
        return "".join(partes)

    def filtros_especies(self, vida: list[dict]) -> str:
        """Buscador, orden y filtro por rareza, todo en un mismo bloque; lo maneja app.js. Las rarezas son fichas
        (como cartas coleccionables: sus gemas, el nombre y cuántas hay); en el celular se deslizan de lado."""
        cuenta = {}
        for v in vida:
            n = nivel(v.get("geo"))
            if n:
                cuenta[n[1]] = cuenta.get(n[1], 0) + 1
        total = len(vida) or 1

        def ficha(clase: str, nivel_: str, gemas: str, nombre: str, n: int, presionado: bool) -> str:
            return (f'<button type="button" class="nivel {clase}" data-nivel="{nivel_}" aria-pressed="{"true" if presionado else "false"}">'
                    f'<span class="nv-gemas" aria-hidden="true">{gemas}</span><span class="nv-nombre">{nombre}</span>'
                    f'<span class="nv-n">{n}</span><span class="nv-barra" aria-hidden="true"><i style="width:{n / total * 100:.1f}%"></i></span></button>')
        fichas = [ficha("chip-todas", "", "✦", t("Todas", "All"), len(vida), True)]
        for tope, clave, r_es, r_en, gemas in reversed(NIVELES):
            if clave in cuenta:
                fichas.append(ficha(f"r-{clave}", clave, "◆" * gemas, t(r_es, r_en), cuenta[clave], False))
        ordenar = t("Ordenar", "Sort")
        iconos = {"recientes": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
                  "primeras": '<path d="M5.5 21V4M5.5 4.5h11l-2 4 2 4h-11"/>',
                  "mas": '<path d="M5 20v-6M10 20V9M15 20v-8M20 20V4"/>',
                  "nombre": '<path d="M3.5 17 7 7l3.5 10M4.8 13.5h4.4M14 7h6l-6 10h6"/>'}
        botones = "".join(
            f'<button type="button" data-orden="{k}" aria-pressed="{"true" if k == "recientes" else "false"}">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true">{iconos[k]}</svg><span>{txt}</span></button>'
            for k, txt in [("recientes", t("Recientes", "Recent")), ("primeras", t("Primeras", "First heard")),
                           ("mas", t("Más escuchadas", "Most heard")), ("nombre", "A–Z")])
        return (f'<div class="filtros">'
                f'<div class="filtros-barra"><label class="buscar"><span class="sr-only">{t("Buscar especie", "Search species")}'
                f'</span><input type="search" placeholder="{t("Buscar por nombre…", "Search by name…")}" autocomplete="off"></label>'
                f'<div class="orden" role="group" aria-label="{ordenar}"><span class="orden-txt">{ordenar}</span>{botones}</div></div>'
                f'<div class="chips niveles" role="group" aria-label="{t("Filtrar por rareza", "Filter by rarity")}">{"".join(fichas)}</div>'
                f'<p class="filtros-notas"><span class="orden-nota">{t("La que se escuchó más recientemente va primero.", "Most recently heard first.")}</span>'
                f'<span class="filtro-nota" aria-live="polite"></span></p></div>')

    # ------------------------------------------------------------------ una especie

    def cuerpo_especie(self, v: dict, anterior: dict | None, siguiente: dict | None) -> str:
        est = self.est
        total_dias = len(est.dias)
        pct = round(v["dias"] / total_dias * 100) if total_dias else 0
        horas = v["horas"]
        pico = max(range(24), key=lambda h: horas[h])
        # en qué horas se concentra la mitad de sus cantos (la ventana más corta que la contiene)
        total = sum(horas) or 1
        ventana = next((a, a + largo) for largo in range(1, 25) for a in range(0, 25 - largo)
                       if sum(horas[a:a + largo]) >= total / 2)
        racha = racha_mas_larga(sorted(v["por_dia"]))
        oficial = "" if v["oficial"] == v["nombre"] else f'{e(v["oficial"])} · '
        wiki = t("https://es.wikipedia.org/wiki/", "https://en.wikipedia.org/wiki/") + v["cientifico"].replace(" ", "_")
        inat = "https://www.inaturalist.org/taxa/search?q=" + v["cientifico"].replace(" ", "+")
        d0, d1 = date.fromisoformat(v["primera_fecha"]), date.fromisoformat(v["ultima_fecha"])
        frases = []
        if v["senal_fecha"]:
            ds_ = date.fromisoformat(v["senal_fecha"])
            fs_ = fecha_corta(ds_, ds_.year != d0.year)
            frases.append(t(f'Ya había dado señales el {fs_}, pero es tan rara aquí que entró al diario al juntar más pruebas.',
                            f'There were hints on {fs_}, but it is so rare here that it joined the diary once there was more evidence.'))
        frases += [t(f'Se ha escuchado en {v["dias"]} de los {total_dias} {plural(total_dias, "día", "días", "", "")} del diario ({pct}%).',
                    f'Heard on {v["dias"]} of {total_dias} {plural(total_dias, "", "", "day", "days")} ({pct}%).')]
        if v["detecciones"] >= 5:
            frases.append(t(f'La mitad de sus cantos caen entre las {ventana[0]}:00 y las {ventana[1]}:00; la hora más '
                            f'movida es de {pico}:00 a {pico + 1}:00.',
                            f'Half of its songs fall between {ventana[0]}:00 and {ventana[1]}:00; the busiest hour is '
                            f'{pico}:00 to {pico + 1}:00.'))
        if racha >= 3:
            frases.append(t(f'Su racha más larga: {racha} días seguidos.', f'Its longest streak: {racha} days in a row.'))
        if v.get("geo") is not None and v["geo"] < RARA:
            frases.append(t(f'Es una rareza aquí: el modelo geográfico de BirdNET le daba {round(v["geo"] * 100)}% de '
                            f'probabilidad.', f'A rarity here: BirdNET’s geographic model gave it a '
                            f'{round(v["geo"] * 100)}% chance.'))
        mapa = (f' · <a href="{u("/mapa/")}?especie={v["slug"]}">{t("Ver dónde se escuchó", "See where it was heard")} →</a>'
                if v["slug"] in self.slugs_mapa else "")
        cabeza = f'''<p class="volver"><a href="{u("/especies/")}">← {t("Todas las especies", "All species")}</a></p>
<div class="esp-cabeza">
  {galeria_especie(v)}
  <div class="esp-texto">
    <p class="esp-num">{t("Especie", "Species")} {t("n.º", "no.")} {v["num"]}</p>
    <h1 class="titulo">{e(v["nombre"])}{rareza(v)}</h1>
    <p class="ave-sub">{oficial}<i>{e(v["cientifico"])}</i> · <a href="{wiki}" rel="noopener">Wikipedia</a> ·
      <a href="{inat}" rel="noopener">iNaturalist</a></p>
    {descubierta(est.red.get(v.get("descubierta_id")), t("el ", "on ") + fecha_corta(d0, d0.year != est.ahora.year) + t(" a las ", " at ") + hora(v["primera_hora"]))}
    {"".join(f'<p class="relato">{f}</p>' for f in frases)}
    {botones_escuchar(v, v["mejor"], t("Escuchar la mejor grabación", "Play the best recording"))}
    {reproductor(v["mejor"], v["nombre"], t("Mejor grabación", "Best recording") + ": " + fecha_corta(date.fromisoformat(v["mejor_fecha"])), descargar=True) if v["mejor"] else ""}
    {creditos(v)}
    <p class="compartir-fila">{boton_megusta(v)}{boton_compartir(t(f'{v["nombre"]}, escuchada por una estación de aves en {self.cfg["lugar"]}.', f'{v["nombre"]}, heard by a bird-listening station in {self.cfg.get("lugar_en", self.cfg["lugar"])}.'))}</p>
  </div>
</div>'''
        datos = cifras([
            (t("Descubierta", "Discovered"), f'<a href="{u("/dia/" + v["primera_fecha"] + "/")}">{fecha_corta(d0, d0.year != est.ahora.year)}</a>'),
            (t("Última vez", "Last heard"), f'<a href="{u("/dia/" + v["ultima_fecha"] + "/")}"><time datetime="{v["ultima_fecha"]}" data-relativa>'
                                             f'{fecha_corta(d1, d1.year != est.ahora.year)}</time></a>'),
            (t("Días", "Days"), f'{v["dias"]}'),
            (t("Detecciones", "Detections"), miles(v["detecciones"]))])
        sol = self.sol(est.dias[-1]) if est.dias else None
        horas_panel = self.ritmo_especie(v, sol)
        # calendarios de los últimos 12 meses: más verde = más detecciones ese día
        hoy = est.ahora.date()
        desde = est.dias[0]["d"]
        grabados_por_mes: dict[tuple[int, int], set[int]] = {}
        for d in est.dias:
            grabados_por_mes.setdefault((d["d"].year, d["d"].month), set()).add(d["d"].day)
        meses = sorted(grabados_por_mes)[-12:]
        tope = max(n for n, _, _ in v["por_dia"].values())
        cals = []
        for (a, m) in reversed(meses):
            celdas = {}
            for f, (n, p0, p1) in v["por_dia"].items():
                fd = date.fromisoformat(f)
                if (fd.year, fd.month) == (a, m):
                    txt = f'{fecha_corta(fd)}: {n} {plural(n, "detección", "detecciones", "detection", "detections")}, {hora(p0)}–{hora(p1)}'
                    celdas[fd.day] = (nivel_cal(n, tope), u("/dia/" + f + "/") + "#" + v["slug"], txt)
            nombre_mes = t(MESES[m - 1].capitalize(), MONTHS[m - 1])
            cals.append(f'<div class="cal-mini">{calendario_mes(a, m, celdas, hoy, desde, grabados_por_mes[(a, m)], titulo=f"{nombre_mes} {a}", doradas={d0.day} if v.get("descubierta_id") in est.red and (d0.year, d0.month) == (a, m) else set())}</div>')
        leyenda = (f'<p class="cal-leyenda"><i class="c-no"></i>{t("se grabó, no se escuchó", "recorded, not heard")}'
                   f'<span class="sep"></span>{t("menos", "fewer")}' + "".join(f'<i class="c{k}"></i>' for k in range(1, 5))
                   + f'{t("más detecciones", "more detections")}<span class="sep"></span><i class="c-vacio"></i>{t("sin grabar", "not recording")}</p>')
        if v.get("descubierta_id") in est.red and (d0.year, d0.month) in meses:
            leyenda += f'<p class="cal-leyenda cal-leyenda-oro"><i>★</i>{t("el día que la descubrieron", "the day it was discovered")}</p>'
        ultimos = t(" (últimos 12 meses)", " (last 12 months)") if len(grabados_por_mes) > 12 else ""
        dias_panel = (f'<section><h2>{t("Cuándo se ha escuchado", "When it has been heard")}{ultimos}</h2>'
                      f'<div class="cal-grid">{"".join(cals)}</div>{leyenda}'
                      f'<p class="nota">{t("Toca un día para ver su entrada en el diario.", "Tap a day to see its diary entry.")}{mapa}</p></section>')
        nav = self.nav_especies(anterior, siguiente)
        sobre, mundo = self.sobre_especie(v)
        return f'<article class="especie-pag">{cabeza}{sobre}{datos}{mundo}{horas_panel}{dias_panel}{nav}</article>'

    def ritmo_especie(self, v: dict, sol: tuple[float, float] | None) -> str:
        """Su ritmo en tres tarjetas: un reloj de 24 horas (cuándo canta, con la noche sombreada), los meses del año en
        que se ha oído y qué estaciones la escucharon."""
        est = self.est
        horas = v["horas"]
        tope = max(horas + [1])
        cx = cy = 110
        r0, r1 = 46, 88

        def gajo(h: int, desde: float, hasta: float, clase: str, titulo: str = "") -> str:
            g0, g1 = math.radians((h + .1) / 24 * 360 - 90), math.radians((h + .9) / 24 * 360 - 90)
            return (f'<path class="{clase}" d="M{cx + desde * math.cos(g0):.2f} {cy + desde * math.sin(g0):.2f} '
                    f'L{cx + hasta * math.cos(g0):.2f} {cy + hasta * math.sin(g0):.2f} '
                    f'A{hasta:.2f} {hasta:.2f} 0 0 1 {cx + hasta * math.cos(g1):.2f} {cy + hasta * math.sin(g1):.2f} '
                    f'L{cx + desde * math.cos(g1):.2f} {cy + desde * math.sin(g1):.2f} '
                    f'A{desde:.2f} {desde:.2f} 0 0 0 {cx + desde * math.cos(g0):.2f} {cy + desde * math.sin(g0):.2f}Z">'
                    + (f'<title>{titulo}</title>' if titulo else "") + '</path>')
        piezas = []
        noche = set()
        if sol:  # horas de noche (la hora entera queda del lado donde cae su mitad)
            a_, b_ = sol
            noche = {h for h in range(24) if not (a_ <= h + .5 < b_)}
        for h in range(24):
            # cada hora tiene su carril (tenue; más oscuro de noche) y encima la barra de sus detecciones
            piezas.append(gajo(h, r0, r1, "rl-carril rl-noche" if h in noche else "rl-carril"))
            if horas[h]:
                largo = r0 + (r1 - r0) * max(.08, horas[h] / tope)
                piezas.append(gajo(h, r0, largo, "rl-gajo",
                                   f'{h}:00–{h + 1}:00 · {miles(horas[h])} {plural(horas[h], "detección", "detecciones", "detection", "detections")}'))
        # la carátula: las 24 horas numeradas, una marca por hora (y medias), y la manecilla en su hora
        caratula = [f'<circle class="rl-cara" cx="{cx}" cy="{cy}" r="{r1 + 26}"/>']
        for k in range(48):
            g = math.radians(k / 48 * 360 - 90)
            mayor = k % 2 == 0
            r_a, r_b = (r1 + 3, r1 + (9 if k % 12 == 0 else 7)) if mayor else (r1 + 3, r1 + 5)
            caratula.append(f'<line class="{"rl-marca" if mayor else "rl-marca-media"}" x1="{cx + r_a * math.cos(g):.2f}" '
                            f'y1="{cy + r_a * math.sin(g):.2f}" x2="{cx + r_b * math.cos(g):.2f}" y2="{cy + r_b * math.sin(g):.2f}"/>')
        for h in range(24):
            g = math.radians(h / 24 * 360 - 90)
            caratula.append(f'<text class="rl-num{" rl-num-mayor" if h % 6 == 0 else ""}" x="{cx + (r1 + 17) * math.cos(g):.2f}" '
                            f'y="{cy + (r1 + 17) * math.sin(g) + 3.5:.2f}">{h}</text>')
        pico = max(range(24), key=lambda h: horas[h])
        gp = math.radians((pico + .5) / 24 * 360 - 90)
        mano = (f'<line class="rl-mano" x1="{cx - 12 * math.cos(gp):.2f}" y1="{cy - 12 * math.sin(gp):.2f}" '
                f'x2="{cx + (r1 - 8) * math.cos(gp):.2f}" y2="{cy + (r1 - 8) * math.sin(gp):.2f}"/>'
                f'<circle class="rl-pin" cx="{cx}" cy="{cy}" r="6"/><circle class="rl-pin-centro" cx="{cx}" cy="{cy}" r="2.2"/>')
        sol_luna = (f'<text class="rl-icono" x="{cx}" y="{cy + 34}">☀️</text><text class="rl-icono" x="{cx}" y="{cy - 26}">🌙</text>')
        reloj = (f'<svg class="rl-reloj" viewBox="-20 -20 260 260" role="img" '
                 f'aria-label="{t(f"Reloj de 24 horas: canta más entre las {pico}:00 y las {(pico + 1) % 24}:00", f"24-hour clock: sings most between {pico}:00 and {(pico + 1) % 24}:00")}">'
                 + "".join(caratula) + "".join(piezas) + mano + '</svg>'
                 f'<p class="rl-pie">{t("Su hora", "Peak hour")}: <b>{pico}:00 – {(pico + 1) % 24}:00</b></p>')
        # los meses: una gráfica con eje (detecciones por mes); los meses sin grabar, rayados
        grabados = {d["d"].month for d in est.dias}
        pm = v.get("por_mes") or [0] * 12
        maximo = max(pm + [1])
        celdas_m = []
        for m in range(12):
            corto = t(MESES[m][:3], MONTHS[m][:3]).capitalize()
            largo = t(MESES[m].capitalize(), MONTHS[m])
            if m + 1 not in grabados:
                celdas_m.append(f'<li class="rm-no" title="{largo}: {t("sin grabar", "not recorded")}"><span>{corto}</span><b>—</b></li>')
            else:
                f_ = pm[m] / maximo if pm[m] else 0
                celdas_m.append(f'<li class="{"rm-si" if pm[m] else "rm-cero"}{" rm-mejor" if pm[m] == maximo and pm[m] else ""}" '
                                f'style="--f:{f_:.2f}" title="{largo}: {miles(pm[m])} {plural(pm[m], "detección", "detecciones", "detection", "detections")}">'
                                f'<span>{corto}</span><b>{miles(pm[m])}<small>{plural(pm[m], "vez", "veces", "time", "times")}</small></b></li>')
        meses_svg = f'<ol class="rm-mosaico">{"".join(celdas_m)}</ol>'
        # las estaciones
        pe = v.get("por_estacion") or {"": v["detecciones"]}
        total = sum(pe.values()) or 1
        filas = []
        for k, n in sorted(pe.items(), key=lambda kv: -kv[1]):
            if k:
                r = est.red.get(k)
                if not r:
                    continue
                cara = avatar_estacion(r)
                nombre = f'<a href="{u(f"/estacion/{k}/")}">{t(f"«{e(r["nombre"])}»", f"“{e(r["nombre"])}”")}</a>'
            else:
                cara = "📡"
                nombre = f'<a href="{u("/sonda/")}">{t("Estación principal", "Main station")}</a>'
            filas.append(f'<li><span class="re-cara" aria-hidden="true">{cara}</span><span class="re-txt">{nombre}'
                         f'<span class="re-barra"><i style="width:{max(3, round(n / total * 100))}%"></i></span></span>'
                         f'<span class="re-num"><b>{miles(n)}</b><small>{round(n / total * 100)}%</small></span></li>')
        return (f'<section class="ritmo"><h2>{t("Su ritmo", "Its rhythm")}</h2><div class="ritmo-rejilla">'
                f'<div class="ritmo-caja ritmo-reloj"><h3>{t("A qué hora canta", "When it sings")}</h3>{reloj}'
                f'<p class="nota">{t("Reloj de 24 horas: medianoche arriba, mediodía abajo. Cada barra verde es una hora (más larga, más cantos); los carriles claros son de día y los oscuros, de noche.", "A 24-hour clock: midnight at the top, noon at the bottom. Each green bar is an hour (longer means more songs); light lanes are daytime, dark ones night.")}</p></div>'
                f'<div class="ritmo-caja ritmo-meses"><h3>{t("En qué meses", "Which months")}</h3>{meses_svg}'
                f'<p class="nota">{t("Cuántas veces se oyó en cada mes: más verde, más cantos. Con raya, la estación aún no escuchaba.", "How many times it was heard each month: greener means more songs. A dash means the station wasn’t listening yet.")}</p></div>'
                f'<div class="ritmo-caja ritmo-quien"><h3>{t("Quién la escuchó", "Who heard it")}</h3><ul class="re-lista">{"".join(filas)}</ul>'
                f'<p class="nota">{t("Detecciones de cada estación de la red.", "Detections by each station in the network.")}</p></div>'
                f'</div></section>')

    def vida_de(self, cientifico: str) -> list | None:
        """Lo de EltonTraits para esa especie (dieta, dónde busca comida, si es nocturna y su peso; ver alimento.py)."""
        a = self.alimento
        x = a.get(cientifico) or a.get((a.get("_sinonimos") or {}).get(cientifico, ""))
        return x if x and len(x) == 19 else None

    def sobre_especie(self, v: dict) -> tuple[str, str]:
        """«Sobre esta ave»: qué come y una fila de tarjetas con datos curiosos (familia, peso, dónde busca comida,
        de día o de noche, conservación, registros en el mundo), y en qué países vive (GBIF, con un mapa del mundo
        que pinta app.js). Solo lo que se puede decir con datos: si falta una fuente, esa tarjeta no sale."""
        info = self.info.get(v["cientifico"]) or {}
        en = IDIOMA[0] == "en"
        vida = self.vida_de(v["cientifico"])
        hechos = []  # (clave, icono, etiqueta, valor, detalle)
        fam, orden = info.get("familia") or {}, info.get("orden") or {}
        if fam.get("nombre"):
            comun = fam.get("comun_en" if en else "comun_es")
            comun = (comun[0].lower() + comun[1:]) if comun and not en else comun
            oc = orden.get("comun_en" if en else "comun_es") if orden.get("nombre") else None
            if oc and comun and oc.lower() == comun.lower():  # p. ej. palomas: familia y orden se llaman igual
                oc = None
            detalle = (e(comun) if comun else "") + (
                (" · " if comun else "") + t(f'orden <i>{e(orden["nombre"])}</i>', f'order <i>{e(orden["nombre"])}</i>')
                if orden.get("nombre") else "")
            hechos.append(("familia", "✦", t("Familia", "Family"), f'<i>{e(fam["nombre"])}</i>', detalle))
            parientes = [x for x in self.est.vida.values() if x is not v and
                         ((self.info.get(x["cientifico"]) or {}).get("familia") or {}).get("nombre") == fam["nombre"]]
            if parientes:
                nombres = [f'<a href="{u("/especie/" + x["slug"] + "/")}">{e(x["nombre"])}</a>'
                           for x in sorted(parientes, key=lambda x: -x["detecciones"])[:3]]
                if len(parientes) > 3:
                    nombres.append(t(f"{len(parientes) - 3} más", f"{len(parientes) - 3} more"))
                hechos.append(("parientes", "∞", t("Parientes aquí", "Relatives here"), str(len(parientes)),
                               t("La estación también oyó a ", "The station also heard ") + enumerar(nombres)))
        if vida and vida[18]:
            g = vida[18]
            peso = (f'{miles(round(g))} g' if g < 1000 else f'{str(round(g / 1000, 1)).replace(".", t(",", "."))} kg') \
                if g >= 10 else f'{str(g).replace(".", t(",", "."))} g'
            obj = min(PESOS, key=lambda x: abs(math.log(g / x[0])))
            hechos.append(("peso", "⚖", t("Peso", "Weight"), peso,
                           t(f"Más o menos lo que pesa {obj[1]}.", f"About as much as {obj[2]}.")))
        if vida and sum(vida[10:17]):
            estratos = sorted(((vida[10 + i], i) for i in range(7) if vida[10 + i] > 0), reverse=True)
            (p0, i0), resto = estratos[0], estratos[1:]
            detalle = (t("También ", "Also ") + ESTRATOS[resto[0][1]][1 if en else 0].lower() + "."
                       if resto and resto[0][0] >= 20 else t("Casi siempre ahí.", "Almost always there."))
            hechos.append(("estrato", "⌂", t("Busca comida", "Feeds"), ESTRATOS[i0][1 if en else 0], detalle))
        if vida:
            hechos.append(("noche" if vida[17] else "dia", "☾" if vida[17] else "☀", t("Activa", "Active"),
                           t("De noche", "At night") if vida[17] else t("De día", "By day"),
                           t("Caza y canta en la oscuridad.", "It hunts and sings in the dark.") if vida[17]
                           else t("Como la mayoría de las aves.", "Like most birds.")))
        uicn = info.get("uicn")
        if uicn:
            nombre_estado = UICN.get(uicn, (uicn, uicn))[1 if en else 0]
            hechos.append(("uicn", "!", t("Conservación", "Conservation"),
                           f'<span class="uicn uicn-{e(uicn.lower())}">{e(nombre_estado)}</span>',
                           t("Lista Roja de la UICN", "IUCN Red List")))
        g = info.get("gbif") or {}
        paises = g.get("paises") or {}
        if paises:
            top = max(paises, key=paises.get)
            np_ = len(paises)
            hechos.append(("gbif", "◎", t("Registros en el mundo", "Records worldwide"),
                           miles(g.get("total") or sum(paises.values())),
                           t(f'{np_} {plural(np_, "país", "países", "", "")}; más en ',
                             f'{np_} {plural(np_, "", "", "country", "countries")}; most in ')
                           + f'<span data-pais="{e(top)}">{e(top)}</span>'))
        if info.get("observaciones"):
            hechos.append(("inat", "◉", t("En iNaturalist", "On iNaturalist"), miles(info["observaciones"]),
                           t("observaciones de la comunidad", "community observations")))
        bloque_dieta = dieta(vida[:10] if vida else None)
        tarjetas = "".join(f'<div class="dato d-{k}"><span class="dato-icono" aria-hidden="true">{ic}</span>'
                           f'<p class="dato-et">{et}</p><p class="dato-valor">{val}</p><p class="dato-det">{det}</p></div>'
                           for k, ic, et, val, det in hechos)
        fuentes = [x for x, si in [
            ('<a href="https://doi.org/10.1890/13-1917.1" rel="noopener">EltonTraits</a>', bool(vida)),
            ('<a href="https://www.inaturalist.org/" rel="noopener">iNaturalist</a>', bool(fam or uicn or info.get("observaciones"))),
            ('<a href="https://www.gbif.org/" rel="noopener">GBIF</a>', bool(paises))] if si]
        sobre = (f'<section class="sobre-ave"><h2>{t("Sobre esta ave", "About this bird")}</h2>'
                 f'<div class="sobre-grid">{bloque_dieta}{tarjetas}</div>'
                 f'<p class="nota sobre-fuentes">{t("Datos típicos de la especie", "Typical data for the species")}: '
                 f'{" · ".join(fuentes)}.</p></section>') if (bloque_dieta or tarjetas) else ""
        mundo = ""
        if paises:
            datos_paises = json.dumps(paises, separators=(",", ":"))
            mundo = (f'<section class="mundo-sec"><h2>{t("Dónde vive en el mundo", "Where it lives in the world")}</h2>'
                     f'<p class="nota">{t("Países con registros de la especie en GBIF (museos, eBird, iNaturalist y más). Más verde, más registros.", "Countries with records of the species on GBIF (museums, eBird, iNaturalist and more). Greener means more records.")}</p>'
                     f'<div class="mundo-ave" data-paises="{e(datos_paises)}" role="img" '
                     f'aria-label="{t("Mapa del mundo con los países donde se ha registrado", "World map of the countries where it has been recorded")}">'
                     f'<p class="mundo-cargando">{t("Cargando el mapa…", "Loading the map…")}</p></div>'
                     f'<p class="nota mundo-fuente">{t("Datos", "Data")}: <a href="https://www.gbif.org/species/{e(str(g.get("clave", "")))}" rel="noopener">GBIF.org</a></p></section>')
        return sobre, mundo

    # ------------------------------------------------------------------ resumen del año ("Wrapped")

    def anual(self, anio: int) -> dict:
        """Todo lo que cuenta el resumen de un año."""
        dias = [d for d in self.est.dias if d["d"].year == anio]
        esp: dict[str, dict] = {}
        por_hora, por_mes, nuevas = [0] * 24, {}, []
        for d in dias:
            por_hora = [a + b for a, b in zip(por_hora, d["por_hora"])]
            mes = por_mes.setdefault(d["d"].month, {"dias": 0, "especies": set(), "n": 0})
            mes["dias"] += 1
            mes["n"] += d["detecciones"]
            for x in d["confirmadas"]:
                mes["especies"].add(x["cientifico"])
                a = esp.get(x["cientifico"])
                if a is None:
                    a = esp[x["cientifico"]] = {
                        **{k: x[k] for k in ("cientifico", "slug", "nombre", "oficial", "articulo", "foto", "sonido")},
                        "n": 0, "dias": 0, "horas": [0] * 24, "primeras": [], "ultimas": [], "fechas": [], "geo": None}
                a["n"] += x["n"]
                a["dias"] += 1
                a["horas"] = [p + q for p, q in zip(a["horas"], x["horas"])]
                a["primeras"].append(x["primera"])
                a["ultimas"].append(x["ultima"])
                a["fechas"].append(d["fecha"])
                if x.get("geo") is not None:
                    a["geo"] = min(a["geo"] if a["geo"] is not None else 1.0, x["geo"])
            nuevas += [(d, c) for c in d["nuevas"]]
        return {"dias": dias, "esp": esp, "por_hora": por_hora, "por_mes": por_mes, "nuevas": nuevas}

    def cuerpo_resumen(self, anio: int) -> str:
        est = self.est
        A = self.anual(anio)
        dias, esp = A["dias"], A["esp"]
        nd, ne = len(dias), len(esp)
        en_curso = anio == est.ahora.year
        horas_audio = sum(d["segundos"] for d in dias) / 3600
        detecciones = sum(d["detecciones"] for d in dias)
        ranking = sorted(esp.values(), key=lambda x: -x["n"])
        tarjetas = []

        def tarjeta_w(clase: str, kicker: str, cuerpo: str) -> str:
            return f'<section class="w-card {clase}"><p class="w-kicker">{kicker}</p>{cuerpo}</section>'

        def enlace(x: dict) -> str:
            return f'<a href="{u("/especie/" + x["slug"] + "/")}">{e(x["nombre"])}</a>'

        def caras_w(aves: list[dict], icono: str = "") -> str:
            """Las fotos (encimadas si son varias) con un iconito en la esquina: arriba de cada columna."""
            insignia = f'<svg class="w-insignia" viewBox="0 0 24 24" aria-hidden="true">{icono}</svg>' if icono else ""
            return (f'<div class="w-caras">' + "".join(
                f'<a href="{u("/especie/" + x["slug"] + "/")}" tabindex="-1" aria-hidden="true">{miniatura(x, "w-cara")}</a>'
                for x in aves) + f'{insignia}</div>')

        # 1. portada: el año, las cifras grandes y un racimo con las fotos de las más escuchadas
        hasta = (t(f'Hasta el {fecha_corta(dias[-1]["d"])}.', f'Through {fecha_corta(dias[-1]["d"])}.') if en_curso else "")
        cifras_ = [(ne, plural(ne, "especie", "especies", "species", "species")),
                   (nd, plural(nd, "día de escucha", "días de escucha", "day listening", "days listening")),
                   (round(horas_audio), plural(round(horas_audio), "hora de audio", "horas de audio", "hour of audio", "hours of audio")),
                   (detecciones, plural(detecciones, "canto", "cantos", "song", "songs"))]
        racimo = "".join(f'<span class="w-r{i}">{miniatura(x, "w-cara")}</span>'
                         for i, x in enumerate([x for x in sorted(esp.values(), key=lambda x: -x["n"]) if x.get("foto")][:7]))
        tarjetas.append(tarjeta_w("w-portada", t("Resumen del año", "Year in review"),
            f'<div class="w-racimo" aria-hidden="true">{racimo}</div>'
            f'<p class="w-anio">{anio}</p><div class="w-stats">'
            + "".join(f'<div><b>{miles(n)}</b><span>{txt}</span></div>' for n, txt in cifras_)
            + f'</div><p class="w-texto w-hasta">{t("Lo que escuchó la estación este año.", "What the station heard this year.")} {hasta}</p>'))
        if not ranking:
            return '<h1 class="sr-only">' + t(f"Resumen {anio}", f"{anio} in review") + "</h1>" + "".join(tarjetas)

        # 2. el ave del año
        top = ranking[0]
        pct = round(top["dias"] / nd * 100)
        tarjetas.append(tarjeta_w("w-ave", t("El ave del año", "Bird of the year"),
            f'<div class="w-ave-caja">{foto_grande(top, u("/especie/" + top["slug"] + "/"))}<div>'
            f'<p class="w-nombre">{enlace(top)}</p><p class="w-sub"><i>{e(top["cientifico"])}</i> {rareza(top)}</p>'
            f'<p class="w-grande w-grande-2">{miles(top["n"])} <span>{plural(top["n"], "detección", "detecciones", "detection", "detections")}</span></p>'
            f'<p class="w-texto">' + t(f'La escuchamos {top["dias"]} de {nd} días ({pct}%). Su hora favorita: de '
                                     f'{max(range(24), key=lambda h: top["horas"][h])}:00 a '
                                     f'{max(range(24), key=lambda h: top["horas"][h]) + 1}:00.',
                                     f'We heard it on {top["dias"]} of {nd} days ({pct}%). Its favorite hour: '
                                     f'{max(range(24), key=lambda h: top["horas"][h])}:00 to '
                                     f'{max(range(24), key=lambda h: top["horas"][h]) + 1}:00.') + '</p></div></div>'))

        # 3. las cinco más escuchadas
        if len(ranking) >= 3:
            maximo = ranking[0]["n"]
            filas = "".join(
                f'<li><span class="w-pos">{i}</span>{miniatura(x, "a-foto")}<span class="w-fila-txt">{enlace(x)}'
                f'<span class="w-barra-fila"><span style="width:{max(2, x["n"] / maximo * 100):.1f}%"></span></span></span>'
                f'<span class="w-num">{miles(x["n"])}</span></li>' for i, x in enumerate(ranking[:5], 1))
            tarjetas.append(tarjeta_w("w-top", t("Las más escuchadas", "Most heard"),
                                      f'<ol class="w-ranking">{filas}</ol>'
                                      f'<p class="w-nota">{t("Detecciones en el año.", "Detections this year.")}</p>'))

        # 3b. las favoritas del público: los «Me gusta» del año. app.js las pide a /api/megusta?anio= y muestra la
        # tarjeta solo si alguien ya votó; aquí van listas (ocultas) todas las especies del año para que elija.
        filas_fav = "".join(
            f'<li data-s="{e(x["slug"])}" hidden><span class="w-pos"></span>{miniatura(x, "a-foto")}<span class="w-fila-txt">{enlace(x)}'
            f'<span class="w-barra-fila"><span></span></span></span><span class="w-num">{ICONO_PULGAR}<b></b></span></li>' for x in ranking)
        tarjetas.append(f'<section class="w-card w-favoritas" data-anio="{anio}" hidden>'
                        f'<p class="w-kicker">{t("Las favoritas del público", "Visitors’ favorites")}</p>'
                        f'<ol class="w-ranking">{filas_fav}</ol>'
                        f'<p class="w-nota">{t("«Me gusta» que dieron los visitantes en las fichas de cada ave este año.", "Likes visitors gave on each bird’s page this year.")}</p></section>')

        # 4. la joya: la menos esperable del año (si al menos es poco común)
        con_geo = [x for x in esp.values() if x["geo"] is not None]
        if con_geo:
            joya = min(con_geo, key=lambda x: x["geo"])
            if joya["geo"] < 0.25:
                f0 = date.fromisoformat(joya["fechas"][0])
                tarjetas.append(tarjeta_w("w-joya", t("La joya del año", "Gem of the year"),
                    f'<div class="w-ave-caja">{foto_grande(joya, u("/especie/" + joya["slug"] + "/"))}<div>'
                    f'<p class="w-nombre">{enlace(joya)}</p><p class="w-sub"><i>{e(joya["cientifico"])}</i> {rareza(joya)}</p>'
                    f'<p class="w-texto">' + t(f'El modelo geográfico de BirdNET le daba apenas {round(joya["geo"] * 100)}% de '
                                             f'probabilidad aquí. La escuchamos el {fecha_corta(f0)}'
                                             + (f' y {joya["dias"] - 1} {plural(joya["dias"] - 1, "día más", "días más", "", "")}.' if joya["dias"] > 1 else '.'),
                                             f'BirdNET’s geographic model gave it just a {round(joya["geo"] * 100)}% chance '
                                             f'here. We heard it on {fecha_corta(f0)}'
                                             + (f' and {joya["dias"] - 1} more {plural(joya["dias"] - 1, "", "", "day", "days")}.' if joya["dias"] > 1 else '.'))
                    + '</p></div></div>'))

        # 5. descubrimientos: la curva de especies acumuladas
        nuevas = A["nuevas"]
        if nuevas:
            primera_d, primera_c = nuevas[0]
            ultima_d, ultima_c = nuevas[-1]
            nombre_de = lambda c: est.vida[c]
            texto = t(f'La primera nueva del año fue {enlace(nombre_de(primera_c))} ({fecha_corta(primera_d["d"])})',
                      f'The first new one of the year was {enlace(nombre_de(primera_c))} ({fecha_corta(primera_d["d"])})')
            if len(nuevas) > 1:
                texto += t(f'; la más reciente, {enlace(nombre_de(ultima_c))} ({fecha_corta(ultima_d["d"])}).',
                           f'; the latest, {enlace(nombre_de(ultima_c))} ({fecha_corta(ultima_d["d"])}).')
            else:
                texto += "."
            nn = len(nuevas)
            # el muro de las nuevas: sus fotos, de la primera a la más reciente
            especies_nuevas = [est.vida[c] for _, c in nuevas]
            oro = lambda v: ' class="w-oro"' if v.get("descubierta_id") in est.red else ""
            de_inv = [v for v in especies_nuevas if v.get("descubierta_id") in est.red]
            invitadas_w = (f'<div class="w-hallazgos"><p>★ {t("Descubiertas por las estaciones invitadas", "Discovered by guest stations")}</p>'
                           + "".join(f'<span>{miniatura(v, "w-cara")}<a href="{u("/especie/" + v["slug"] + "/")}">{e(v["nombre"])}</a>{chip_hallazgo(est.red[v["descubierta_id"]])}</span>'
                                     for v in de_inv) + '</div>') if de_inv else ""
            muro = ('<div class="w-muro">' + "".join(
                f'<a href="{u("/especie/" + v["slug"] + "/")}" title="{e(v["nombre"])}"{oro(v)}>{miniatura(v, "w-cara")}</a>'
                for v in especies_nuevas[:24])
                + (f'<span class="w-mas">+{nn - 24}</span>' if nn > 24 else "") + '</div>')
            tarjetas.append(tarjeta_w("w-nuevas", t("Descubrimientos", "Discoveries"),
                f'<p class="w-grande">+{nn} <span>{plural(nn, "especie nueva", "especies nuevas", "new species", "new species")} '
                f'{t("para el diario", "for the diary")}</span></p>'
                f'{curva_especies(dias, anio, est.dias[0]["d"], est.ahora.date())}{muro}{invitadas_w}<p class="w-texto">{texto}</p>'))

        # 5b. familias y 5c. por el mundo (con lo de info.json: iNaturalist y GBIF), si ya hay fichas suficientes
        tarjetas.extend(self.tarjetas_mundo(esp, tarjeta_w, enlace, caras_w))

        # 6. horarios: la madrugadora, la que se duerme tarde y las de la noche
        def mediana(xs):
            xs = sorted(xs)
            return xs[len(xs) // 2]
        constantes = [x for x in esp.values() if x["dias"] >= 3]
        partes_h = []
        madrug = [x for x in constantes if 3 * 3600 <= mediana(x["primeras"]) < 12 * 3600]
        if madrug:
            m_ = min(madrug, key=lambda x: mediana(x["primeras"]))
            partes_h.append(f'<div>{caras_w([m_], ICONOS_CLIMA["sol"])}<p class="w-etq">{t("La madrugadora", "The early bird")}</p><p class="w-nombre">{enlace(m_)}</p>'
                            f'<p class="w-texto">{t("suele empezar a las", "usually starts at")} <strong>{hora(mediana(m_["primeras"]))}</strong></p></div>')
        tarde = [x for x in constantes if 15 * 3600 <= mediana(x["ultimas"]) < 24 * 3600]
        if tarde:
            n_ = max(tarde, key=lambda x: mediana(x["ultimas"]))
            if not madrug or n_ is not m_:
                partes_h.append(f'<div>{caras_w([n_], LUNA_W)}<p class="w-etq">{t("La última en dormirse", "Last to bed")}</p><p class="w-nombre">{enlace(n_)}</p>'
                                f'<p class="w-texto">{t("suele cantar hasta las", "usually sings until")} <strong>{hora(mediana(n_["ultimas"]))}</strong></p></div>')
        sol = self.sol(dias[-1])
        if sol:
            noche = lambda x: sum(v for h, v in enumerate(x["horas"]) if h < int(sol[0]) - 1 or h > int(sol[1]) + 1)
            nocturnas = sorted((x for x in esp.values() if x["n"] >= 10 and noche(x) / x["n"] >= 0.4), key=lambda x: -noche(x))
            if nocturnas:
                partes_h.append(f'<div>{caras_w(nocturnas[:3], ESTRELLAS_W)}<p class="w-etq">{t("Cantaron de noche", "Night singers")}</p><p class="w-nombre">'
                                f'{enumerar([enlace(x) for x in nocturnas[:3]])}</p><p class="w-texto">'
                                f'{t("la mayoría de sus cantos fueron con el sol abajo", "most of their songs came after dark")}</p></div>')
        if partes_h:
            tarjetas.append(tarjeta_w("w-horarios", t("Horarios", "Schedules"), f'<div class="w-columnas">{"".join(partes_h)}</div>'))

        # 7. la hora de oro
        ph = A["por_hora"]
        if sum(ph):
            pico = max(range(24), key=lambda h: ph[h])
            tarjetas.append(tarjeta_w("w-hora", t("La hora de oro", "Golden hour"),
                f'<p class="w-grande">{pico}:00 <span>{t(f"a {pico + 1}:00, la hora con más cantos del año", f"to {pico + 1}:00, the year’s busiest hour")}</span></p>'
                + barras_w(ph, [f"{h}:00" for h in range(24)], pico, etiquetas_cada=3,
                           info=lambda i, v: f'{i}:00–{i + 1}:00 · {miles(v)} {plural(v, "detección", "detecciones", "detection", "detections")}')))

        # 8. el mejor mes (por especies distintas)
        pm = A["por_mes"]
        if len(pm) >= 2:
            mejor = max(pm, key=lambda m: (len(pm[m]["especies"]), pm[m]["n"]))
            valores = [len(pm[m]["especies"]) if m in pm else 0 for m in range(1, 13)]
            nombres = [t(MESES[m - 1][:3].capitalize(), MONTHS[m - 1][:3]) for m in range(1, 13)]
            nm = len(pm[mejor]["especies"])
            tarjetas.append(tarjeta_w("w-mes", t("El mejor mes", "Best month"),
                f'<p class="w-grande">{t(MESES[mejor - 1].capitalize(), MONTHS[mejor - 1])} <span>{nm} '
                f'{plural(nm, "especie distinta", "especies distintas", "different species", "different species")}</span></p>'
                + barras_w(valores, nombres, mejor - 1, etiquetas_cada=1,
                           info=lambda i, v: f'{nombres[i]} · {v} {plural(v, "especie", "especies", "species", "species")}'
                           + (f' · {pm[i + 1]["dias"]} {plural(pm[i + 1]["dias"], "día", "días", "day", "days")}' if i + 1 in pm else ""))))

        # 9. récords
        record = max(dias, key=lambda d: (len(d["confirmadas"]), d["fecha"]))
        racha = racha_mas_larga([d["fecha"] for d in dias])
        fiel = max(esp.values(), key=lambda x: (x["dias"], x["n"]))
        nr = len(record["confirmadas"])
        del_record = [esp[x["cientifico"]] for x in sorted(record["confirmadas"], key=lambda x: -x["n"])
                      if x["cientifico"] in esp and x.get("foto")][:3]
        puntos = ('<p class="w-racha" aria-hidden="true">' + '<i></i>' * min(racha, 14)
                  + (f'<span>+{racha - 14}</span>' if racha > 14 else "") + '</p>')
        tarjetas.append(tarjeta_w("w-records", t("Récords", "Records"), '<div class="w-columnas">'
            f'<div>{caras_w(del_record)}<p class="w-etq">{t("Día récord", "Record day")}</p><p class="w-cifra">{nr}</p><p class="w-texto">'
            f'{plural(nr, "especie", "especies", "species", "species")} {t("el", "on")} '
            f'<a href="{u("/dia/" + record["fecha"] + "/")}">{fecha_corta(record["d"])}</a></p></div>'
            f'<div>{puntos}<p class="w-etq">{t("Racha de escucha", "Listening streak")}</p><p class="w-cifra">{racha}</p><p class="w-texto">'
            f'{plural(racha, "día seguido", "días seguidos", "day in a row", "days in a row")}</p></div>'
            f'<div>{caras_w([fiel])}<p class="w-etq">{t("La más fiel", "Most loyal")}</p><p class="w-cifra">{fiel["dias"]}</p><p class="w-texto">'
            f'{plural(fiel["dias"], "día", "días", "day", "days")}: {enlace(fiel)}</p></div></div>'))

        # 9b. las estaciones invitadas del año: cuántas, qué aportaron y sus reconocimientos
        tarjeta_red = self.tarjeta_red_anio(anio, dias, tarjeta_w)
        if tarjeta_red:
            tarjetas.append(tarjeta_red)

        # 10. el clima
        con_clima = [(d, clima_hasta_ahora(d)) for d in dias if d.get("clima")]
        con_clima = [(d, rc) for d, rc in con_clima if rc]
        if len(con_clima) >= 3:
            caliente = max(con_clima, key=lambda p: p[1]["max"])
            frio = min(con_clima, key=lambda p: p[1]["min"])
            lluvioso = max(con_clima, key=lambda p: p[1]["lluvia"])
            dia_link = lambda d: f'<a href="{u("/dia/" + d["fecha"] + "/")}">{fecha_corta(d["d"])}</a>'
            ic_w = lambda x: f'<svg class="w-ic-clima" viewBox="0 0 24 24" aria-hidden="true">{x}</svg>'
            cols = [f'<div>{ic_w(ICONOS_CLIMA["sol"])}<p class="w-etq">{t("El más caluroso", "Hottest")}</p><p class="w-cifra">{round(caliente[1]["max"])}°</p>'
                    f'<p class="w-texto">{dia_link(caliente[0])}</p></div>',
                    f'<div>{ic_w(COPO_W)}<p class="w-etq">{t("El más frío", "Coldest")}</p><p class="w-cifra">{round(frio[1]["min"])}°</p>'
                    f'<p class="w-texto">{dia_link(frio[0])}</p></div>']
            if lluvioso[1]["lluvia"] >= 1:
                nl = len(lluvioso[0]["confirmadas"])
                cols.append(f'<div>{ic_w(ICONOS_CLIMA["lluvia"])}<p class="w-etq">{t("El más lluvioso", "Rainiest")}</p><p class="w-cifra">{mm(lluvioso[1]["lluvia"])} '
                            f'<small>mm</small></p><p class="w-texto">{dia_link(lluvioso[0])} · {nl} '
                            f'{plural(nl, "especie", "especies", "species", "species")}</p></div>')
            # ¿cantan menos con lluvia? horas de día grabadas, con y sin lluvia
            con, sin = [], []
            for d, _ in con_clima:
                s_ = self.sol(d)
                if not s_:
                    continue
                ll = d["clima"].get("lluvia") or [None] * 24
                for h in d["horas_grabadas"]:
                    if s_[0] <= h and h + 1 <= s_[1] and ll[h] is not None:
                        (con if ll[h] >= LLUEVE_MM else sin).append(d["por_hora"][h])
            efecto = ""
            if len(con) >= 6 and len(sin) >= 6 and sum(sin):
                pc = sum(con) / len(con)
                ps = sum(sin) / len(sin)
                cambio = round((pc - ps) / ps * 100)
                if abs(cambio) >= 5:
                    efecto = (f'<p class="w-texto w-efecto">' + (
                        t(f'Con lluvia, de día, se escucharon <strong>{abs(cambio)}% menos</strong> cantos por hora '
                          f'({len(con)} horas con lluvia comparadas con {len(sin)} sin lluvia).',
                          f'When it rained during the day, we heard <strong>{abs(cambio)}% fewer</strong> songs per hour '
                          f'({len(con)} rainy hours compared with {len(sin)} dry ones).') if cambio < 0 else
                        t(f'Curioso: con lluvia, de día, se escucharon <strong>{cambio}% más</strong> cantos por hora '
                          f'({len(con)} horas con lluvia comparadas con {len(sin)} sin lluvia).',
                          f'Curiously, when it rained during the day we heard <strong>{cambio}% more</strong> songs per hour '
                          f'({len(con)} rainy hours compared with {len(sin)} dry ones).')) + '</p>')
            tarjetas.append(tarjeta_w("w-clima", t("El clima", "The weather"),
                                      f'<div class="w-columnas">{"".join(cols)}</div>{efecto}'))

        # 11. cierre
        tarjetas.append(tarjeta_w("w-cierre", t("Gracias por escuchar", "Thanks for listening"),
            f'<p class="w-grande w-grande-2">{t("Nos vemos en los cantos de mañana.", "See you in tomorrow’s songs.")}</p>'
            f'<p class="w-texto"><a href="{u(self.ruta_anio(anio))}">{t(f"El archivo de {anio}", f"The {anio} archive")} →</a> · '
            f'<a href="{u("/especies/")}">{t("Todas las especies", "All species")} →</a></p>'
            f'<p class="w-texto w-apoyo">{boton_compartir(t(f"El {anio} de la estación del Diario de Aves: {ne} especies de aves escuchadas en Guatemala.", f"The Bird Diary station’s {anio}: {ne} bird species heard in Guatemala."))}'
            f'<button type="button" class="w-apoyar" data-apoyar aria-haspopup="dialog">'
            f'{ICONO_CORAZON}{t("Apoya la estación", "Support the station")}</button></p>'))
        h1 = f'<h1 class="sr-only">{t(f"Resumen {anio}", f"{anio} in review")}</h1>'
        otros = sorted({d["d"].year for d in est.dias}, reverse=True)
        pestanas = ""
        if len(otros) > 1:
            pestanas = (f'<nav class="anios" aria-label="{t("Años", "Years")}">' + "".join(
                f'<a href="{u(f"/resumen/{a}/")}"{ACTUAL if a == anio else ""}>{a}</a>' for a in otros) + '</nav>')
        return f'<div class="wrapped">{h1}{pestanas}{"".join(tarjetas)}</div>'

    def tarjeta_red_anio(self, anio: int, dias: list[dict], tarjeta_w) -> str:
        """La tarjeta del resumen para las estaciones invitadas: cuántas escucharon ese año, cuántas especies
        aportaron, y quién escuchó más especies, quién fue más constante y quién descubrió más. Solo cuenta aves
        confirmadas; sin invitadas con aves ese año, no hay tarjeta."""
        est = self.est
        por: dict[str, dict] = {}
        for d in dias:
            for x in d["confirmadas"]:
                for ident in (x.get("estaciones") or {}):
                    if ident not in est.red:
                        continue
                    r = por.setdefault(ident, {"especies": set(), "dias": set()})
                    r["especies"].add(x["cientifico"])
                    r["dias"].add(d["fecha"])
        if not por:
            return ""
        for ident, r in por.items():
            r["descubiertas"] = [v for v in est.red[ident]["descubiertas"] if v["primera_fecha"].startswith(str(anio))]
        aportadas = set().union(*(r["especies"] for r in por.values()))
        orden = sorted(por, key=lambda k: (-len(por[k]["especies"]), -len(por[k]["dias"]), est.red[k]["nombre"].lower()))

        def avatar(ident: str) -> str:
            return f'<span class="w-est-avatar" aria-hidden="true">{avatar_estacion(est.red[ident])}</span>'

        def columna(ident: str, etiqueta: str, cifra: int, texto: str) -> str:
            return (f'<div>{avatar(ident)}<p class="w-etq">{etiqueta}</p><p class="w-cifra">{cifra}</p>'
                    f'<p class="w-texto">{texto}: {self.enlace_estacion(ident)}</p></div>')

        mas = orden[0]
        cols = [columna(mas, t("Más especies", "Most species"), len(por[mas]["especies"]),
                        plural(len(por[mas]["especies"]), "especie", "especies", "species", "species"))]
        constante = max(orden, key=lambda k: len(por[k]["dias"]))
        cols.append(columna(constante, t("La más constante", "Most steady"), len(por[constante]["dias"]),
                            plural(len(por[constante]["dias"]), "día con aves", "días con aves", "day with birds", "days with birds")))
        descubridora = max(orden, key=lambda k: len(por[k]["descubiertas"]))
        nd_ = len(por[descubridora]["descubiertas"])
        if nd_:
            cols.append(columna(descubridora, t("Descubridora del año", "Discoverer of the year"), nd_,
                                plural(nd_, "especie nueva", "especies nuevas", "new species", "new species")))
        muro = '<div class="w-muro">' + "".join(
            f'<a href="{u(f"/estacion/{k}/")}" title="{e(est.red[k]["nombre"])}">{avatar(k)}</a>' for k in orden) + '</div>'
        n, na = len(por), len(aportadas)
        return tarjeta_w("w-red", t("Las estaciones invitadas", "Guest stations"),
            f'<p class="w-grande">{n} <span>{plural(n, "teléfono invitado escuchó", "teléfonos invitados escucharon", "guest phone listened", "guest phones listened")} '
            f'{t(f"y aportaron {na} {plural(na, 'especie', 'especies', '', '')}", f"and added {na} {plural(na, '', '', 'species', 'species')}")}</span></p>'
            f'{muro}<div class="w-columnas">{"".join(cols)}</div>'
            f'<p class="w-texto"><a href="{u("/estaciones/")}">{t("La red de estaciones", "The station network")} →</a> · '
            f'<a href="{u("/sumate/")}">{t("Suma tu teléfono", "Add your phone")} →</a></p>')

    def tarjetas_mundo(self, esp: dict, tarjeta_w, enlace, caras_w) -> list[str]:
        """Dos tarjetas del resumen con lo que se sabe de cada especie fuera de la estación (info.json): las familias
        del año y «por el mundo» (la más viajera, la más de aquí y la más difícil de ver). Solo si hay fichas para la
        mayoría de las especies del año."""
        con_info = [(x, self.info[x["cientifico"]]) for x in esp.values() if self.info.get(x["cientifico"])]
        if len(con_info) < max(3, len(esp) // 2):
            return []
        en = IDIOMA[0] == "en"
        salida = []
        # familias
        familias: dict[str, dict] = {}
        for x, inf in con_info:
            f = inf.get("familia") or {}
            if f.get("nombre"):
                g = familias.setdefault(f["nombre"], {"comun": f.get("comun_en" if en else "comun_es"), "aves": []})
                g["aves"].append(x)
        if len(familias) >= 3:
            orden_f = sorted(familias.items(), key=lambda kv: (-len(kv[1]["aves"]), -sum(a["n"] for a in kv[1]["aves"])))
            nf = len(familias)
            maximo = len(orden_f[0][1]["aves"])
            filas = []
            for nombre, g in orden_f[:5]:
                comun = g["comun"] or ""
                if comun and not en:
                    comun = comun[0].lower() + comun[1:]
                aves = sorted(g["aves"], key=lambda a: -a["n"])
                na = len(aves)
                filas.append(
                    f'<li>{caras_w(aves[:3])}<span class="w-fila-txt"><span><i>{e(nombre)}</i>'
                    + (f' <small>{e(comun)}</small>' if comun else "") + '</span>'
                    f'<span class="w-barra-fila"><span style="width:{max(4, na / maximo * 100):.1f}%"></span></span></span>'
                    f'<span class="w-num">{na}</span></li>')
            top_n, top_g = orden_f[0]
            ntop = len(top_g["aves"])
            texto = t(f'La familia con más especies este año: <i>{e(top_n)}</i>, con {ntop} '
                      f'{plural(ntop, "especie", "especies", "", "")}.',
                      f'The family with the most species this year: <i>{e(top_n)}</i>, with {ntop} species.')
            salida.append(tarjeta_w("w-familias", t("Familias", "Families"),
                f'<p class="w-grande">{nf} <span>{plural(nf, "familia de aves", "familias de aves", "bird family", "bird families")} '
                f'{t("en el año", "this year")}</span></p><ol class="w-ranking w-ranking-fam">{"".join(filas)}</ol>'
                f'<p class="w-texto">{texto}</p>'))
        # por el mundo
        con_paises = [(x, inf) for x, inf in con_info if (inf.get("gbif") or {}).get("paises")]
        cols = []
        if len(con_paises) >= 3:
            npais = lambda par: len(par[1]["gbif"]["paises"])
            viajera = max(con_paises, key=lambda par: (npais(par), par[1]["gbif"].get("total") or 0))
            local = min(con_paises, key=lambda par: (npais(par), par[1]["gbif"].get("total") or 0))
            nv, nl = npais(viajera), npais(local)
            cols.append(f'<div>{caras_w([viajera[0]])}<p class="w-etq">{t("La más viajera", "The globetrotter")}</p>'
                        f'<p class="w-cifra">{nv}</p><p class="w-texto">{plural(nv, "país", "países", "country", "countries")} '
                        f'{t("con registros", "with records")}: {enlace(viajera[0])}</p></div>')
            if local[0] is not viajera[0]:
                cols.append(f'<div>{caras_w([local[0]])}<p class="w-etq">{t("La más de aquí", "The most local")}</p>'
                            f'<p class="w-cifra">{nl}</p><p class="w-texto">{t("solo", "only")} {plural(nl, "país", "países", "country", "countries")}: '
                            f'{enlace(local[0])}</p></div>')
        con_obs = [(x, inf) for x, inf in con_info if inf.get("observaciones")]
        if len(con_obs) >= 3:
            dificil = min(con_obs, key=lambda par: par[1]["observaciones"])
            no = dificil[1]["observaciones"]
            cols.append(f'<div>{caras_w([dificil[0]])}<p class="w-etq">{t("La más difícil de ver", "The hardest to see")}</p>'
                        f'<p class="w-cifra">{miles(no)}</p><p class="w-texto">'
                        f'{t("observaciones en iNaturalist, en todo el mundo", "iNaturalist observations worldwide")}: {enlace(dificil[0])}</p></div>')
        if cols:
            todos = set()
            for _, inf in con_paises:
                todos.update(inf["gbif"]["paises"])
            pie = (f'<p class="w-texto w-efecto">' + t(f'Entre todas, las aves de este año se han registrado en <strong>{len(todos)} países</strong>.',
                                                     f'Together, this year’s birds have been recorded in <strong>{len(todos)} countries</strong>.')
                   + '</p>') if todos else ""
            salida.append(tarjeta_w("w-mundo", t("Por el mundo", "Around the world"),
                                    f'<div class="w-columnas">{"".join(cols)}</div>{pie}'))
        return salida

    def cuerpo_mapa(self) -> str:
        n = len(self.mapa["lugares"])
        aviso = ("" if n else '<p class="relato">' + t(
            "Todavía no hay ubicaciones. La estación las manda cuando Termux:API tiene permiso de ubicación «todo el "
            "tiempo»; aparecen aquí después del siguiente procesamiento.",
            "No locations yet. The station sends them when Termux:API has “allow all the time” location permission; "
            "they show up here after the next processing run.") + '</p>')
        return f'''<article class="texto mapa-pagina">
<h1 class="sr-only">{t("Mapa", "Map")}</h1>
{aviso}
{self.bloque_mapa(t("Zonas con aves", "Areas with birds"), alto=480)}
</article>'''

    def enlace_estacion(self, ident: str, nombre: str | None = None) -> str:
        """«B3R» con enlace a su página."""
        nombre = nombre or self.est.nombre_invitada(ident)
        return f'<a class="enlace-estacion" href="{u(f"/estacion/{ident}/")}">{t(f"«{e(nombre)}»", f"“{e(nombre)}”")}</a>'

    def logros_html(self, r: dict) -> str:
        idioma = "en" if IDIOMA[0] == "en" else "es"
        items = "".join(
            f'<li class="{"ganado" if l["ganado"] else "por-ganar"}"><span class="logro-icono" aria-hidden="true">{l["icono"]}</span>'
            f'<span><strong>{e(l[idioma][0])}</strong><small>{e(l[idioma][1])}</small></span></li>' for l in r["logros"])
        n = sum(l["ganado"] for l in r["logros"])
        return (f'<section class="est-logros"><h2>{t("Logros", "Achievements")} <span class="est-cuenta">{n} / {len(r["logros"])}</span></h2>'
                f'<ul class="logros">{items}</ul></section>')

    def pokedex(self, r: dict) -> str:
        """Su colección, como una pokédex: cada especie que escuchó con su número del diario (en el orden en que el
        diario las fue descubriendo), su foto, su rareza y sus marcas; y las que le faltan, como siluetas."""
        vida = self.est.vida
        mias = sorted((x for x in r["especies"].values() if x["cientifico"] in vida), key=lambda x: vida[x["cientifico"]]["num"])
        suyas_desc = {v["cientifico"] for v in r["descubiertas"]}
        suyas_grab = {v["cientifico"] for v in r["grabaciones"]}
        def carta(x: dict) -> str:
            v = vida[x["cientifico"]]
            n = nivel(v.get("geo"))
            marcas = ((f'<span class="pk-marca pk-oro" title="{t("La descubrió para el diario", "Discovered it for the diary")}">★</span>' if v["cientifico"] in suyas_desc else "")
                      + (f'<span class="pk-marca" title="{t("Suya es la mejor grabación", "Has the best recording")}">🎙️</span>' if v["cientifico"] in suyas_grab else ""))
            return (f'<li class="pk-carta{" pk-" + n[1] if n else ""}"><a href="{u("/especie/" + v["slug"] + "/")}">'
                    f'<span class="pk-num">#{v["num"]:03d}</span><span class="pk-marcas">{marcas}</span>'
                    f'<span class="pk-foto">{foto_grande(v)}</span>'
                    f'<span class="pk-nombre">{e(v["nombre"])}</span>'
                    f'<span class="pk-gemas" title="{e(t(n[2], n[3])) if n else ""}">{"◆" * n[4] if n else ""}</span>'
                    f'<small>{x["dias"]} {plural(x["dias"], "día", "días", "day", "days")} · {miles(x["n"])} '
                    f'{plural(x["n"], "vez", "veces", "time", "times")}</small></a></li>')
        tengo = {x["cientifico"] for x in mias}
        faltan = sorted(v["num"] for c, v in vida.items() if c not in tengo)
        pct = round(len(mias) / max(1, len(vida)) * 100)
        siluetas = "".join(f'<li class="pk-falta"><span class="pk-num">#{k:03d}</span>{AVE_SVG}<span>???</span></li>' for k in faltan)
        return (f'<section class="pokedex"><div class="pk-cabeza"><h2>{t("Su colección", "Its collection")}</h2>'
                f'<p class="pk-avance"><b>{len(mias)}</b> / {len(vida)} {t("especies del diario", "diary species")}'
                f'<span class="pk-barra"><i style="width:{max(pct, 2)}%"></i></span></p></div>'
                f'<p class="nota">{t("Como una pokédex: el número es el orden en que el diario descubrió cada especie.", "Like a Pokédex: the number is the order in which the diary discovered each species.")}</p>'
                f'<ul class="pk-lista">{"".join(carta(x) for x in mias)}</ul>'
                + (f'<details class="pk-faltan"><summary>{t(f"Le faltan {len(faltan)} por escuchar", f"{len(faltan)} still to hear")}</summary>'
                   f'<ul class="pk-lista pk-lista-faltan">{siluetas}</ul></details>' if faltan else "")
                + '</section>')

    def cuerpo_estacion(self, r: dict) -> str:
        """La página de una estación invitada: quién es, qué ha escuchado, qué descubrió, sus mejores grabaciones,
        sus logros y su año. Es lo que la persona comparte."""
        est = self.est
        vida = est.vida
        def ave_mini(v: dict, extra: str = "") -> str:
            return (f'<li><a href="{u("/especie/" + v["slug"] + "/")}">{foto_grande(v)}</a><span class="p-txt"><strong>'
                    f'<a href="{u("/especie/" + v["slug"] + "/")}">{e(v["nombre"])}</a></strong>'
                    f'<i>{e(v["cientifico"])}</i><small>{extra}</small></span></li>')
        horas = r["segundos"] / 3600
        desde = date.fromisoformat(r["desde"]) if r.get("desde") else None
        cab_datos = [t("Estación invitada", "Guest station")]
        if desde:
            cab_datos.append(t(f"desde el {fecha_corta(desde, True)}", f"since {fecha_corta(desde, True)}"))
        if r["zona"]:
            cab_datos.append(e(r["zona"]))
        if not r["activa"]:
            cab_datos.append(t("ya no escucha", "no longer listening"))
        emoji = (f'<span class="est-emoji{" est-emoji-micro" if not (r["emoji"] or r["foto"]) else ""}" aria-hidden="true">'
                 f'{avatar_estacion(r)}</span>')
        frase = f'<p class="est-frase">{e(r["frase"])}</p>' if r["frase"] else ""
        datos = cifras([
            (t("Especies", "Species"), miles(len(r["especies"]))),
            (t("Días con aves", "Days with birds"), miles(len(r["dias_aves"]))),
            (t("Horas escuchando", "Hours listening"), f"{horas:.1f}" if horas < 10 else miles(round(horas))),
            (t("Descubiertas", "Discovered"), miles(len(r["descubiertas"]))),
        ])
        partes = []
        if r["descubiertas"]:
            partes.append(f'<section class="est-hallazgos"><h2>{ICONO_ESTRELLA} {t("Descubrió para el diario", "Discovered for the diary")}</h2>'
                          f'<p class="nota">{t("Especies que esta estación fue la primera en confirmar.", "Species this station was the first to confirm.")}</p>'
                          f'<ul class="tarjetas-mini">'
                          + "".join(ave_mini(v, fecha_corta(date.fromisoformat(v["primera_fecha"]), True)) for v in r["descubiertas"])
                          + '</ul></section>')
        if r["grabaciones"]:
            grab = "".join(
                f'<li class="est-grabacion"><a href="{u("/especie/" + v["slug"] + "/")}">{foto_grande(v)}</a><div>'
                f'<strong><a href="{u("/especie/" + v["slug"] + "/")}">{e(v["nombre"])}</a></strong>'
                f'<small>{fecha_corta(date.fromisoformat(v["mejor_fecha"]), True)} · {round(v["mejor"]["confianza"] * 100)}% '
                f'{t("de confianza", "confidence")}</small>'
                f'{botones_escuchar(v, v["mejor"], t("Escuchar su grabación", "Play its recording"))}</div></li>'
                for v in r["grabaciones"])
            partes.append(f'<section><h2>{ICONO_MICRO} {t("Sus grabaciones estrella", "Its star recordings")}</h2>'
                          f'<p class="nota">{t("De estas aves, la mejor grabación de todo el diario es de esta estación.", "For these birds, the best recording in the whole diary comes from this station.")}</p>'
                          f'<ul class="est-grabaciones">{grab}</ul></section>')
        partes.append(self.logros_html(r))
        especies = [x for x in r["especies"].values() if x["cientifico"] in vida]
        if especies:
            partes.append(self.pokedex(r))
        else:
            partes.append(f'<p class="relato">{t("Todavía no hay aves de esta estación en el diario. BirdNET revisa su audio cada 2 horas.", "No birds from this station in the diary yet. BirdNET checks its audio every 2 hours.")}</p>')
        # su año, estilo resumen
        for anio in sorted({f[:4] for f in r["dias_aves"]}, reverse=True):
            cuenta: dict[str, int] = {}
            dias_anio = 0
            for dia in est.dias:
                if not dia["fecha"].startswith(anio):
                    continue
                hubo = False
                for esp in dia["confirmadas"]:
                    m = (esp.get("estaciones") or {}).get(r["id"])
                    if m:
                        cuenta[esp["cientifico"]] = cuenta.get(esp["cientifico"], 0) + m["n"]
                        hubo = True
                dias_anio += hubo
            top = [vida[c] for c, _ in sorted(cuenta.items(), key=lambda x: -x[1]) if c in vida][:5]
            partes.append(f'<section class="est-anio"><h2>{t(f"Su {anio}", f"Its {anio}")}</h2>'
                          f'<p class="relato">{t(f"En {anio} escuchó {len(cuenta)} {plural(len(cuenta), "especie", "especies", "", "")} en {dias_anio} {plural(dias_anio, "día", "días", "", "")}.", f"In {anio} it heard {len(cuenta)} {plural(len(cuenta), "", "", "species", "species")} on {dias_anio} {plural(dias_anio, "", "", "day", "days")}.")}'
                          f'{" " + t("Las que más cantaron:", "The ones that sang the most:") if top else ""}</p>'
                          + (f'<ol class="est-top">' + "".join(
                              f'<li><a href="{u("/especie/" + v["slug"] + "/")}">{foto_grande(v)}<span>{e(v["nombre"])}</span></a></li>'
                              for v in top) + '</ol>' if top else "") + '</section>')
        texto_compartir = t(f'Mi teléfono es una estación de aves: ya escuchó {len(r["especies"])} especies para el Diario de Aves de Guatemala.',
                            f'My phone is a bird station: it has heard {len(r["especies"])} species for the Guatemala Bird Diary.')
        return f'''<article class="texto estacion-pagina">
<p class="volver"><a href="{u("/estaciones/")}">← {t("La red de estaciones", "The station network")}</a></p>
<header class="est-cabeza" data-estacion="{r['id']}">
  {emoji}
  <div>
    <p class="est-kicker">{" · ".join(cab_datos)}</p>
    <h1 class="titulo">{t(f"«{e(r['nombre'])}»", f"“{e(r['nombre'])}”")}</h1>
    {frase}
    <p class="compartir-fila">{boton_compartir(texto_compartir)}</p>
  </div>
</header>
{datos}
{"".join(partes)}
<p class="est-cta">{t("¿Tienes un teléfono que ya no usas? Puede ser una estación más.", "Got a phone you no longer use? It can be one more station.")}
  <a href="{u("/sumate/")}">{t("Así funciona", "How it works")} →</a></p>
</article>'''

    def hallazgos_red(self, activas: list[dict]) -> str:
        """Las especies que las invitadas descubrieron para el diario, de la más reciente a la más vieja."""
        pares = sorted(((v, r) for r in activas for v in r["descubiertas"]),
                       key=lambda p: (p[0]["primera_fecha"], p[0]["primera_hora"]), reverse=True)
        if not pares:
            return ""
        items = "".join(
            f'<li><a href="{u("/especie/" + v["slug"] + "/")}">{foto_grande(v)}</a><span class="p-txt"><strong>'
            f'<a href="{u("/especie/" + v["slug"] + "/")}">{e(v["nombre"])}</a></strong>'
            f'<small>{fecha_corta(date.fromisoformat(v["primera_fecha"]), True)}, {hora(v["primera_hora"])}</small>{chip_hallazgo(r)}</span></li>'
            for v, r in pares[:8])
        return (f'<section class="est-hallazgos"><h2>★ {t("Lo que descubrieron las invitadas", "What the guests discovered")}</h2>'
                f'<p class="nota">{t("Especies que una estación invitada confirmó antes que nadie en el diario.", "Species a guest station confirmed before anyone else in the diary.")}</p>'
                f'<ul class="tarjetas-mini">{items}</ul></section>')

    def semana_red(self, activas: list[dict]) -> str:
        """La semana en la red: quién destacó entre las invitadas en los últimos 7 días (más especies, más horas,
        más detecciones y el canto más temprano). Amable: solo los tres primeros de cada cosa, sin últimos lugares."""
        est = self.est
        hoy = est.ahora.date()
        desde = hoy - timedelta(days=6)
        dias = [d for d in est.dias if desde <= d["d"] <= hoy]
        datos = {r["id"]: {"r": r, "esp": set(), "seg": 0, "n": 0, "temprano": None} for r in activas}
        for d in dias:
            for ident, seg in d["seg_invitadas"].items():
                if ident in datos:
                    datos[ident]["seg"] += seg
            for x in d["confirmadas"]:
                for ident, m in (x.get("estaciones") or {}).items():
                    if ident not in datos:
                        continue
                    q = datos[ident]
                    q["esp"].add(x["cientifico"])
                    q["n"] += m["n"]
                    if 3 * 3600 <= m["primera"] < 12 * 3600 and (q["temprano"] is None or m["primera"] < q["temprano"]):
                        q["temprano"] = m["primera"]
        categorias = [
            ("🏆", t("Más especies", "Most species"), lambda q: len(q["esp"]), lambda v: f'{v} {plural(v, "especie", "especies", "species", "species")}', True),
            ("⏱️", t("Más horas escuchando", "Most hours listening"), lambda q: q["seg"] / 3600, lambda v: f'{v:.1f} h', True),
            ("🔊", t("Más detecciones", "Most detections"), lambda q: q["n"], lambda v: miles(v), True),
            ("🌅", t("El canto más temprano", "Earliest song"), lambda q: q["temprano"], lambda v: hora(v), False),
        ]
        cajas = []
        for icono, titulo, valor, texto, mayor in categorias:
            filas = [(valor(q), q["r"]) for q in datos.values() if valor(q)]
            filas.sort(key=lambda x: -x[0] if mayor else x[0])
            if not filas:
                continue
            items = "".join(
                f'<li><span class="sr-pos">{i + 1}</span><span class="sr-cara" aria-hidden="true">{avatar_estacion(r)}</span>'
                f'<a href="{u(f"/estacion/{r["id"]}/")}">{t(f"«{e(r["nombre"])}»", f"“{e(r["nombre"])}”")}</a><b>{texto(v)}</b></li>'
                for i, (v, r) in enumerate(filas[:3]))
            cajas.append(f'<div class="sr-caja"><p class="sr-titulo"><span aria-hidden="true">{icono}</span>{titulo}</p><ol>{items}</ol></div>')
        rango = f'{fecha_corta(desde)} – {fecha_corta(hoy)}'
        if not cajas:
            cuerpo = f'<p class="nota">{t("Esta semana las invitadas todavía no han escuchado aves. ¡La tabla se llena sola!", "No guest station has heard birds this week yet. The table fills itself!")}</p>'
        else:
            cuerpo = f'<div class="sr-rejilla">{"".join(cajas)}</div>'
        return (f'<section class="semana-red"><div class="sr-cabeza"><h2>{t("La semana en la red", "This week in the network")}</h2>'
                f'<p class="rt-kicker">{rango}</p></div>{cuerpo}</section>')

    def cuerpo_red(self) -> str:
        """/estaciones/: la red como una constelación (la principal al centro, las invitadas alrededor), las cifras de
        toda la red, la principal destacada, una tarjeta por invitada (avatar, si escucha, cifras y logros) y una
        tarjeta vacía para la próxima."""
        est = self.est
        activas = sorted((r for r in est.red.values() if r["activa"]),
                         key=lambda r: (est.orden_invitada(r["id"]), -len(r["especies"]), r["nombre"].lower()))
        nombre_de = lambda r: t(f"«{e(r['nombre'])}»", f"“{e(r['nombre'])}”")

        def fotos_de(cientificos: list[str], n: int) -> str:
            return "".join([foto_grande(est.vida[c]) for c in cientificos if c in est.vida][:n])

        def numero(valor, etiqueta: str) -> str:
            return f'<div><b>{valor}</b><span>{etiqueta}</span></div>'

        # la constelación: la principal al centro y las invitadas en un óvalo alrededor
        n = len(activas)
        nodos, lineas = [], []
        # las invitadas y, al final, un lugar vacío («¿Tú?»), repartidos en la órbita empezando arriba a la izquierda
        total = n + 1
        pos = []
        for k in range(total):
            ang = math.radians(-150 + 360 * k / total)
            pos.append((50 + 36 * math.cos(ang), 46 + 30 * math.sin(ang)))
        for k, r in enumerate(activas):
            x, y = pos[k]
            lineas.append(f'<line x1="50" y1="46" x2="{x:.1f}" y2="{y:.1f}" style="animation-delay:{k * .6:.1f}s"/>')
            nodos.append(f'<a class="rc-nodo" href="{u(f"/estacion/{r["id"]}/")}" style="left:{x:.1f}%;top:{y:.1f}%" '
                         f'title="{e(r["nombre"])}"><span class="rc-avatar">{avatar_estacion(r)}</span>'
                         f'<span class="rc-nombre">{nombre_de(r)}</span></a>')
        xv, yv = pos[-1]
        lineas.append(f'<line class="rc-linea-vacia" x1="50" y1="46" x2="{xv:.1f}" y2="{yv:.1f}"/>')
        nodos.append(f'<a class="rc-nodo rc-vacio" href="{u("/sumate/")}" style="left:{xv:.1f}%;top:{yv:.1f}%">'
                     f'<span class="rc-avatar">+</span><span class="rc-nombre">{t("¿Tú?", "You?")}</span></a>')
        constelacion = (f'<div class="rc-cielo" aria-hidden="true"><svg viewBox="0 0 100 100" preserveAspectRatio="none">'
                        f'<ellipse class="rc-orbita" cx="50" cy="46" rx="36" ry="30"/>{"".join(lineas)}</svg>'
                        f'<a class="rc-nodo rc-centro" href="{u("/sonda/")}" style="left:50%;top:46%" tabindex="-1">'
                        f'<span class="rc-avatar">📡</span><span class="rc-nombre">{t("Principal", "Main")}</span></a>'
                        + "".join(nodos) + '</div>')

        # cifras de la red (lo que aportaron las invitadas)
        aportadas = set().union(*(set(r["especies"]) for r in activas)) if activas else set()
        dias_inv = len(set().union(*(set(r["dias_aves"]) for r in activas))) if activas else 0
        desc_inv = sum(len(r["descubiertas"]) for r in activas)
        horas_inv = sum(r["segundos"] for r in activas) / 3600
        cifras_red = ('<div class="rc-cifras">'
                      + numero(1 + n, plural(1 + n, "estación", "estaciones", "station", "stations"))
                      + numero(len(aportadas), t("especies de las invitadas", "species from guests"))
                      + numero(desc_inv, plural(desc_inv, "descubierta por ellas", "descubiertas por ellas", "discovery by them", "discoveries by them"))
                      + numero(f"{horas_inv:.0f}", t("horas escuchando", "hours listening"))
                      + '</div>')

        # la principal, destacada
        principal = est.vistosas(est.vida)
        horas_p = sum(d.get("segundos", 0) for d in est.dias) / 3600
        desde_p = fecha_corta(est.dias[0]["d"], est.dias[0]["d"].year != est.ahora.year) if est.dias else ""
        tarjeta_principal = (
            f'<li class="rt rt-principal"><a href="{u("/sonda/")}">'
            f'<div class="rt-fotos">{fotos_de(principal, 3)}</div>'
            f'<div class="rt-cuerpo"><p class="rt-kicker"><span class="rt-punto"></span>{t("La estación principal", "The main station")}'
            f'{" · " + t("desde el ", "since ") + desde_p if desde_p else ""}</p>'
            f'<p class="rt-nombre">📡 {t("El Android de siempre", "The original Android")}</p>'
            f'<p class="rt-frase">{t("Escucha día y noche desde el inicio del diario.", "Listening day and night since the diary began.")}</p>'
            f'<div class="rt-numeros">{numero(miles(len(est.vida)), t("especies", "species"))}'
            f'{numero(miles(len(est.dias)), t("días escuchando", "days listening"))}'
            f'{numero(miles(round(horas_p)), t("horas de audio", "hours of audio"))}</div>'
            f'<p class="rt-ir">{t("Ver cómo está la estación", "See how the station is doing")} →</p></div></a></li>')

        def tarjeta_inv(r: dict) -> str:
            top = est.vistosas(list(r["especies"]))
            ganados = [l for l in r["logros"] if l["ganado"]]
            idioma = "en" if IDIOMA[0] == "en" else "es"
            datos = [t("Invitada", "Guest")]
            if r.get("desde"):
                d0 = date.fromisoformat(r["desde"])
                datos.append(t("desde el ", "since ") + fecha_corta(d0, d0.year != est.ahora.year))
            if r["zona"]:
                datos.append(e(r["zona"]))
            fotos = fotos_de(top, 3) or f'<span class="red-sin">{AVE_SVG}</span>'
            pct = round(len(ganados) / max(1, len(r["logros"])) * 100)
            return (
                f'<li class="rt red-tarjeta" data-estacion="{r["id"]}"><a href="{u(f"/estacion/{r["id"]}/")}">'
                f'<div class="rt-fotos">{fotos}<p class="rt-estado red-estado" hidden></p></div>'
                f'<div class="rt-cuerpo"><span class="rt-avatar red-emoji" aria-hidden="true">{avatar_estacion(r)}</span>'
                f'<p class="rt-kicker">{" · ".join(datos)}</p>'
                f'<p class="rt-nombre red-nombre">{nombre_de(r)}</p>'
                + (f'<p class="rt-frase red-frase">{e(r["frase"])}</p>' if r["frase"] else "")
                + f'<div class="rt-numeros">{numero(len(r["especies"]), plural(len(r["especies"]), "especie", "especies", "species", "species"))}'
                f'{numero(len(r["dias_aves"]), plural(len(r["dias_aves"]), "día con aves", "días con aves", "day with birds", "days with birds"))}'
                f'{numero(len(r["descubiertas"]), plural(len(r["descubiertas"]), "descubierta", "descubiertas", "discovery", "discoveries"))}</div>'
                f'<div class="rt-logros"><p><span>{t("Logros", "Achievements")}</span><b>{len(ganados)} / {len(r["logros"])}</b></p>'
                f'<span class="rt-barra"><i style="width:{max(pct, 3)}%"></i></span>'
                f'<p class="rt-insignias">' + "".join(f'<span title="{e(l[idioma][0])}">{l["icono"]}</span>' for l in ganados) + '</p></div>'
                f'<p class="rt-ir">{t("Ver su página", "See its page")} →</p></div></a></li>')

        tarjeta_vacia = (f'<li class="rt rt-vacia"><a href="{u("/sumate/")}"><span class="rt-mas" aria-hidden="true">+</span>'
                         f'<p class="rt-nombre">{t("Tu teléfono aquí", "Your phone here")}</p>'
                         f'<p class="rt-frase">{t("Un teléfono que ya no usas y el navegador bastan.", "An old phone and a browser are all it takes.")}</p>'
                         f'<p class="rt-ir">{t("Súmate", "Join")} →</p></a></li>')
        return f"""<article class="texto red-pagina">
<header class="rc-cabeza">
  <div class="rc-intro">
    <p class="rt-kicker">{t("Teléfonos que escuchan aves para el diario", "Phones listening to birds for the diary")}</p>
    <h1 class="titulo">{t("La red de estaciones", "The station network")}</h1>
    <p class="relato">{t("Cada punto es un teléfono escuchando. Lo que oye cualquiera de ellos llega al mismo diario.", "Each dot is a phone listening. Whatever any of them hears goes into the same diary.")}</p>
    {cifras_red}
  </div>
  {constelacion}
</header>
{self.semana_red(activas)}
{self.hallazgos_red(activas)}
<ul class="rt-lista">{"".join(tarjeta_inv(r) for r in activas)}{tarjeta_vacia}{tarjeta_principal}</ul>
</article>"""

    def cuerpo_sumate(self) -> str:
        """Estación invitada: cualquiera con un teléfono suma su micrófono al diario desde el navegador.

        Selvin crea la invitación (POST /api/admin/estaciones) y manda el enlace /sumate/#<clave>; sumate.js guarda
        la clave en el teléfono, graba en bloques de 10 min y los sube a /api/invitada/subir/. Sin clave, la página
        explica cómo pedir una."""
        contacto = self.cfg.get("contacto", "info@selvinmejia.com")
        # breves: a la gente no le gusta leer (icono, título y media línea)
        consejos = [
            ("🔌", t("Al cargador", "Plugged in"), t("Así escucha día y noche.", "So it listens day and night.")),
            ("🪟", t("Junto a una ventana", "By a window"), t("Sin lluvia ni sol directo.", "Away from rain and direct sun.")),
            ("🌙", t("Página abierta", "Page open"), t("Usa «Pantalla en reposo»: casi no gasta.", "Use “Rest screen”: it uses almost nothing.")),
            ("🤫", t("Lugar tranquilo", "A quiet spot"), t("Las voces se descartan.", "Voices are discarded.")),
        ]
        lista = "".join(f'<li><span class="sm-c-icono" aria-hidden="true">{i}</span><div><strong>{a}</strong><span>{b}</span></div></li>'
                        for i, a, b in consejos)
        return f'''<article class="texto sm-captura" data-bloque="600">
<header class="sm-cabeza">
  <p class="sm-sello">{t("Estación invitada", "Guest station")}</p>
  <h1 class="titulo sm-titulo">{t("Escucha aves con tu teléfono", "Listen to birds with your phone")}</h1>
  <p class="relato sm-nombre" hidden></p>
</header>
<section class="sm-sin-clave" hidden>
  <p class="relato">{t("Para sumar tu teléfono como estación necesitas una invitación: es un enlace personal que te "
                       "manda Selvin. Ábrelo en el teléfono que va a escuchar.",
                       "To add your phone as a station you need an invitation: a personal link from Selvin. "
                       "Open it on the phone that will listen.")}</p>
  <p class="relato">{t("¿Quieres una?", "Want one?")} <a href="mailto:{e(contacto)}?subject={t("Quiero%20una%20estaci%C3%B3n%20de%20aves", "Bird%20station%20invitation")}">{e(contacto)}</a></p>
</section>
<section class="sm-panel" hidden>
  <div class="sm-estado" data-estado="parada">
    <span class="sm-punto"></span>
    <div><p class="sm-estado-txt">{t("Lista para escuchar", "Ready to listen")}</p><p class="sm-estado-det"></p></div>
  </div>
  <div class="sm-nivel" aria-hidden="true"><span></span></div>
  <div class="sm-botones">
    <button type="button" class="sm-empezar">{t("Empezar a escuchar", "Start listening")}</button>
    <button type="button" class="sm-reposo" hidden>{t("Pantalla en reposo", "Rest screen")}</button>
    <button type="button" class="sm-parar" hidden>{t("Detener", "Stop")}</button>
  </div>
  <dl class="sm-datos">
    <div><dt>{t("Bloques subidos", "Blocks uploaded")}</dt><dd data-d="subidos">0</dd></div>
    <div><dt>{t("Por subir", "Waiting to upload")}</dt><dd data-d="cola">0</dd></div>
    <div><dt>{t("Batería", "Battery")}</dt><dd data-d="bateria">—</dd></div>
    <div><dt>{t("Ubicación", "Location")}</dt><dd data-d="ubicacion">—</dd></div>
  </dl>
  <p class="sm-aviso" hidden></p>
</section>
<section class="sm-aves" hidden>
  <h2>{t("Lo que ha escuchado tu teléfono", "What your phone has heard")}</h2>
  <dl class="sm-logros"></dl>
  <p class="sm-insignias"></p>
  <p class="sm-aves-titulo"></p>
  <ul class="sm-aves-lista"></ul>
  <div class="sm-descubiertas" hidden></div>
  <div class="sm-coleccion pokedex" hidden></div>
  <p class="nota">{t("BirdNET revisa el audio cada 2 horas y aquí aparecen tus aves, con tu nombre también en el diario.",
                     "BirdNET checks the audio every 2 hours and your birds show up here, with your name in the diary too.")}
    <a href="{u("/")}">{t("Ver el diario", "See the diary")} →</a></p>
</section>
<section class="sm-perfil" hidden>
  <h2>{t("Tu estación", "Your station")}</h2>
  <p class="nota">{t("Así te ven en el diario.", "How the diary shows you.")}</p>
  <form class="sm-perfil-form">
    <label class="sm-frase-etq"><span>{t("Nombre", "Name")} <small>{t("hasta 10", "up to 10")}</small></span>
      <input class="sm-nombre-input" maxlength="10" minlength="2" required autocomplete="off"></label>
    <div class="sm-emojis" role="radiogroup" aria-label="{t("Emoji o foto", "Emoji or photo")}">
      <label class="sm-foto-btn" title="{t("Tu foto", "Your photo")}"><input type="file" accept="image/*" class="sm-foto-input" hidden>
        <span class="sm-foto-cara">📷</span></label>
      {"".join(f'<button type="button" data-emoji="{x}" aria-pressed="false">{x}</button>' for x in ["🐦", "🦜", "🦉", "🦅", "🕊️", "🐤", "🌳", "🌿", "🌺", "🏡", "🌄", "🌋", "☕", "🎧", "📡", "⭐"])}
    </div>
    <label class="sm-frase-etq"><span>{t("Frase", "Line")} <small>{t("hasta 40", "up to 40")}</small></span>
      <input class="sm-frase" maxlength="40" placeholder="{t("Desde el jardín, en Antigua", "From the garden, in Antigua")}"></label>
    <p class="sm-perfil-pie"><button type="submit" class="sm-boton">{t("Guardar", "Save")}</button>
      <span class="sm-perfil-ok" role="status"></span>
      <a class="sm-mi-pagina" hidden>{t("Mi página", "My page")} →</a></p>
  </form>
</section>
<section class="sm-consejos">
  <h2>{t("Para que escuche bien", "For good listening")}</h2>
  <ul>{lista}</ul>
  <p class="nota">{t("BirdNET revisa tu audio cada 2 horas. El audio se borra y tu ubicación sale aproximada (~1 km).",
                     "BirdNET checks your audio every 2 hours. Audio is deleted and your location is shown approximately (~1 km).")}
  <a href="{u("/")}">{t("Ver el diario", "See the diary")} →</a></p>
</section>
<div class="sm-cortina" hidden><p class="sm-cortina-txt"></p></div>
</article>'''

    def cuerpo_sonda(self) -> str:
        cfg = self.cfg
        tarjetas = [
            ("almacenamiento", t("Almacenamiento", "Storage")), ("memoria", t("Memoria", "Memory")), ("cpu", "CPU"),
            ("temperatura", t("Temperatura", "Temperature")), ("bateria", t("Batería", "Battery")),
            ("salud", t("Salud de la batería", "Battery health")), ("conexion", t("Conexión", "Connection")),
            ("hoy", t("Audio de hoy", "Audio today")),
            ("estabilidad", t("Estabilidad", "Stability")),
        ]
        senal = "".join(f"<span>{x}</span>" for x in (t("débil", "weak"), t("aceptable", "fair"), t("buena", "good"),
                                                       t("excelente", "excellent")))
        celdas = "".join(
            f'<div class="tarjeta" data-k="{k}"><p class="t-nombre">{e(nombre)}</p><p class="t-valor">—</p>'
            f'<div class="t-medidor" hidden><span></span></div>'
            + ('<div class="t-escala" hidden><span class="z-ok"></span><span class="z-tibia"></span>'
               '<span class="z-caliente"></span><i></i></div><div class="t-escala-eje" hidden>'
               '<span>15°</span><span>35°</span><span>42°</span><span>55°</span></div>' if k == "temperatura" else "")
            + ('<div class="t-senal" hidden><span></span><span></span><span></span><span></span></div>'
               f'<div class="t-senal-eje" hidden>{senal}</div>' if k == "conexion" else "")
            + ('<div class="t-horas" hidden></div><div class="t-horas-eje" hidden></div>' if k == "hoy" else "")
            + '<p class="t-detalle"></p></div>'
            for k, nombre in tarjetas)
        return f'''<article class="texto sonda-pagina">
<h1 class="sr-only">{t("Estación", "Station")}</h1>
<div class="sonda" data-inicio="{e(cfg["horario"]["inicio"])}" data-fin="{e(cfg["horario"]["fin"])}">
  <section class="sonda-estado">
    <span class="punto"></span>
    <div><p class="s-titulo">{t("Consultando la estación…", "Checking the station…")}</p><p class="s-detalle"></p></div>
  </section>
  <div class="sonda-grid">{celdas}</div>
  <p class="s-pie"></p>
</div>
<section class="sonda-invitadas" hidden>
  <h2>{t("Estaciones invitadas", "Guest stations")}</h2>
  <ul></ul>
  <p class="nota"><a href="{u("/estaciones/")}">{t("Ver la red", "See the network")} →</a> ·
  <a href="{u("/sumate/")}">{t("Súmate", "Join")} →</a></p>
</section>
<p class="sonda-diario">{t("BirdNET revisa el audio cada 2 horas", "BirdNET reviews the audio every 2 hours")}:
  {t("el diario se actualizó a las", "the diary was updated at")} {hora(self.est.ahora.hour * 3600 + self.est.ahora.minute * 60)}.</p>
<p class="sonda-intro">{t("La estación es el Android que escucha afuera. Cada 10 minutos reporta cómo está; esta página se "
                          "actualiza sola cada 30 segundos.",
                          "The station is the Android phone listening outdoors. It reports its health every 10 minutes; "
                          "this page refreshes itself every 30 seconds.")}</p>
</article>'''

    def cuerpo_acerca(self) -> str:
        cfg = self.cfg
        tel = cfg.get("telefono", {})
        ini, fin = cfg["horario"]["inicio"], cfg["horario"]["fin"]
        h_ini = int(ini[:2]) + int(ini[3:]) / 60
        h_fin = int(fin[:2]) + int(fin[3:]) / 60
        horas = round(h_fin - h_ini) if h_fin > h_ini else 16
        km = round(cfg.get("precision_mapa_m", 1000) / 1000, 1)
        bloque_min = round(int(tel.get("bloque_s", 600)) / 60)
        cola_gb = round(int(tel.get("max_cola_mb", 3000)) / 1000)
        kbps = e(str(tel.get("bitrate", "96k")).rstrip("kK"))
        minima, sola = round(cfg["confianza_minima"] * 100), round(cfg["confianza_sola"] * 100)
        muy = round(self.est.umbral_muy_rara * 100)
        rep_n, rep_c = self.est.repetidas_muy_rara[0], round(self.est.repetidas_muy_rara[1] * 100)
        n_dias, n_esp = len(self.est.dias), len(self.est.vida)
        a, b = hhmm(ini), hhmm(fin)
        todo_el_dia = horas >= 24 or ini == fin
        lugar = e(cfg["lugar"])

        def paso(n: int, icono: str, titulo: str, texto: str) -> str:
            return (f'<li class="flujo-paso"><span class="flujo-icono">{icono}</span>'
                    f'<span class="flujo-n">{n:02d}</span><h3>{titulo}</h3><p>{texto}</p></li>')

        def garantia(icono: str, titulo: str, texto: str) -> str:
            return f'<div class="garantia"><span class="g-icono">{icono}</span><h3>{titulo}</h3><p>{texto}</p></div>'

        def criterio(cifra: str, texto: str) -> str:
            return f'<div class="criterio"><span class="c-cifra">{cifra}</span><p>{texto}</p></div>'

        flujo = "".join([
            paso(1, ICONOS["mic"], t("Escucha", "Listen"),
                 t(f"Un teléfono graba {'todo el día' if todo_el_dia else f'de {a} a {b}'}.",
                   f"A phone records {'around the clock' if todo_el_dia else f'from {a} to {b}'}.")),
            paso(2, ICONOS["nube"], t("Sube", "Upload"),
                 t("Cada bloque va a la nube con su hora y lugar.", "Each block goes to the cloud with its time and place.")),
            paso(3, ICONOS["onda"], t("Reconoce", "Identify"),
                 t("BirdNET identifica las aves cada 2 horas.", "BirdNET identifies the birds every 2 hours.")),
            paso(4, ICONOS["libro"], t("Publica", "Publish"),
                 t("El diario se escribe solo, con fotos y cantos.", "The diary writes itself, with photos and songs.")),
        ])
        ficha = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in [
            (t("Equipo", "Hardware"), t("Teléfono Android con IP Webcam (micrófono) y Termux (grabación y envío)",
                                        "Android phone with IP Webcam (microphone) and Termux (recording and upload)")),
            ("Audio", t(f"44.1 kHz mono, guardado en Opus a {kbps} kbps; 64 kbps con datos móviles",
                        f"44.1 kHz mono, stored as Opus at {kbps} kbps; 64 kbps on mobile data")),
            (t("Horario", "Schedule"), t(f"{'Las 24 horas' if todo_el_dia else f'De {a} a {b}'}, todos los días, "
                                         f"en bloques de {bloque_min} minutos",
                                         f"{'Around the clock' if todo_el_dia else f'{a} to {b}'}, every day, in "
                                         f"{bloque_min}-minute blocks")),
            (t("Conexión", "Connection"), t(f"Wi-Fi o datos móviles; sin señal guarda hasta {cola_gb} GB y los sube después",
                                            f"Wi-Fi or mobile data; without signal it keeps up to {cola_gb} GB and "
                                            f"uploads later")),
            (t("Ubicación", "Location"), t("GPS en cada bloque de audio, para el filtro geográfico y el mapa",
                                           "GPS on every audio block, for the geographic filter and the map")),
            (t("Salud", "Health"), t(f'Reporta memoria, batería, temperatura y señal cada 10 minutos en '
                                     f'<a href="{u("/sonda/")}">Estación</a>',
                                     f'Reports memory, battery, temperature and signal every 10 minutes on the '
                                     f'<a href="{u("/sonda/")}">Station</a> page')),
            (t("Mantenimiento", "Maintenance"), t("Se actualiza sola: revisa ajustes y versiones nuevas cada 15 minutos",
                                                  "Updates itself: checks settings and new versions every 15 minutes")),
        ])
        criterios = "".join([
            criterio("3 s", t("BirdNET escucha el audio en ventanas de tres segundos y da, para cada una, la especie "
                              "más probable y qué tan seguro está.",
                              "BirdNET listens in three-second windows and gives, for each one, the most likely "
                              "species and how confident it is.")),
            criterio(ICONOS["mapa"], t("Solo considera las especies que su modelo geográfico espera en el lugar donde "
                                       "estaba la estación, en esa semana del año.",
                                       "It only considers the species its geographic model expects where the station "
                                       "was, in that week of the year.")),
            criterio(f"{minima}%", t(f"Una especie entra al diario con dos detecciones de {minima}% de confianza o "
                                     f"más, o con una sola de {sola}% o más. Las demás quedan como «Visitas fugaces».",
                                     f"A species enters the diary with two detections at {minima}% confidence or "
                                     f"more, or a single one at {sola}% or more. The rest show up as “Fleeting visitors”.")),
            criterio(f"{muy}%", t(f"Las «muy raras» (casi imposibles aquí según BirdNET) necesitan más pruebas: entran si "
                                  f"alguna vez tuvieron una detección de {muy}% o más, o {rep_n} de {rep_c}% o más en "
                                  f"momentos distintos. Si no, se descartan como error.",
                                  f"“Very rare” species (nearly impossible here according to BirdNET) need more proof: they "
                                  f"enter if they ever had one detection at {muy}% or more, or {rep_n} at {rep_c}% or more at "
                                  f"different moments. Otherwise they're discarded as errors.")),
            criterio("6 s", t("Del mejor canto de cada especie se guarda un clip de seis segundos con su "
                              "espectrograma: es lo que suena en «Escuchar la grabación del día».",
                              "From each species' best song, a six-second clip is kept with its spectrogram: it's "
                              "what plays in “Play the day’s recording”.")),
        ])
        privacidad = "".join([
            garantia(ICONOS["papelera"], t("Sin audio guardado", "No audio kept"),
                     t("Se borra al procesarlo; solo quedan clips de 6 s, nunca con voces.",
                       "Deleted once processed; only 6-second clips remain, never with voices.")),
            garantia(ICONOS["pin"], t(f"Lugar aproximado", "Approximate place"),
                     t(f"El mapa muestra zonas de ~{km:g} km, no el punto exacto.",
                       f"The map shows ~{km:g} km areas, not the exact spot.")),
            garantia(ICONOS["ojo"], t("Sin cookies ni rastreo", "No cookies or tracking"),
                     t("Visitas y «Me gusta» se cuentan anónimos: sin IP ni anuncios.",
                       "Visits and likes are counted anonymously: no IP, no ads.")),
        ])
        creditos = "".join(f"<li><strong>{x}</strong> · {y}</li>" for x, y in [
            ('<a href="https://birdnet.cornell.edu/">BirdNET</a>',
             t("modelo de identificación v2.4 del Centro K. Lisa Yang de Bioacústica del Cornell Lab of Ornithology "
               "y la Universidad Tecnológica de Chemnitz.",
               "v2.4 identification model by the K. Lisa Yang Center for Conservation Bioacoustics at the Cornell Lab "
               "of Ornithology and Chemnitz University of Technology.")),
            ('<a href="https://www.inaturalist.org/">iNaturalist</a>',
             t("fotos y cantos de referencia compartidos por su comunidad con licencias Creative Commons; cada uno "
               "lleva su autor y enlace al original.",
               "reference photos and recordings shared by its community under Creative Commons licenses; each one "
               "credits its author and links to the original.")),
            ('<a href="https://www.gbif.org/">GBIF</a>',
             t("los países con registros de cada especie (el mapa del mundo de su ficha), de museos, eBird, "
               "iNaturalist y cientos de fuentes más.",
               "the countries with records of each species (the world map on its page), from museums, eBird, "
               "iNaturalist and hundreds of other sources.")),
            ('<a href="https://doi.org/10.1890/13-1917.1">EltonTraits 1.0</a>',
             t("qué come cada especie, en porcentajes (Wilman y colaboradores, 2014; dominio público).",
               "what each species eats, in percentages (Wilman et al., 2014; public domain).")),
            ('<a href="https://www.esri.com/">Esri</a>',
             t('las vistas del mapa: satélite (Esri, Maxar, Earthstar Geographics), calles y relieve (Esri, HERE, Garmin, '
               'USGS y colaboradores de OpenStreetMap), dibujado con <a href="https://leafletjs.com/">Leaflet</a>.',
               'the map views: satellite (Esri, Maxar, Earthstar Geographics), streets and terrain (Esri, HERE, Garmin, '
               'USGS and OpenStreetMap contributors), drawn with <a href="https://leafletjs.com/">Leaflet</a>.')),
            ('<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
             t("nombres de los lugares donde escuchó la estación (Nominatim), © sus colaboradores (ODbL).",
               "names of the places where the station listened (Nominatim), © its contributors (ODbL).")),
            ('<a href="https://open-meteo.com/">Open-Meteo</a>',
             t("el clima hora por hora de cada día (temperatura, lluvia, cielo y viento), con datos CC BY 4.0.",
               "the hour-by-hour weather of each day (temperature, rain, sky and wind), CC BY 4.0 data.")),
            (t("Cloudflare y GitHub", "Cloudflare and GitHub"),
             t("Workers y R2 guardan el audio y sirven el sitio; GitHub Actions lo procesa.",
               "Workers and R2 store the audio and serve the site; GitHub Actions processes it.")),
        ])
        autor = e(cfg.get("autor", "Selvin Mejía"))
        return f'''<article class="acerca">
<header class="acerca-cabeza">
  <h1 class="titulo-grande">{t("Un micrófono afuera, una red neuronal y un diario que se escribe solo",
                                "A microphone outdoors, a neural network and a diary that writes itself")}</h1>
  <p class="relato">{t("Una estación acústica escucha todos los días, en casa o de viaje. Cada canto que reconoce "
                       "queda registrado con su hora, su lugar y, cuando se puede, la foto del ave.",
                       "An acoustic station listens every day, at home or on the road. Every song it recognizes is "
                       "logged with its time, its place and, when possible, a photo of the bird.")}</p>
</header>
{cifras([(t("Horas de escucha al día", "Listening hours per day"), str(horas)),
         (t("Especies que reconoce BirdNET", "Species BirdNET knows"), miles(6522)),
         (t("Días en el diario", "Days in the diary"), miles(n_dias)),
         (t("Especies registradas", "Species recorded"), miles(n_esp))])}

<section>
  <h2>{t("Cómo funciona", "How it works")}</h2>
  <ol class="flujo">{flujo}</ol>
</section>

<section>
  <h2>{t("Cómo sabe qué ave es", "How it knows which bird it is")}</h2>
  <p>{t(f"Una especie entra al diario si BirdNET la oye dos veces con {minima}% de confianza o más (o una con {sola}%) "
        f"y si es esperable en ese lugar y esa semana. La rareza dice qué tan probable era encontrarla ahí:",
        f"A species enters the diary when BirdNET hears it twice at {minima}% confidence or more (or once at {sola}%) "
        f"and it is expected at that place and week. Rarity tells how likely it was to be found there:")}</p>
  {leyenda_rareza()}
</section>

<section>
  <h2>{t("Privacidad", "Privacy")}</h2>
  <div class="garantias">{privacidad}</div>
</section>

<details class="acerca-mas">
  <summary>{t("Todos los detalles técnicos y créditos", "All the technical details and credits")}</summary>
  <section class="dos-columnas">
    <div>
      <h2>{t("La estación", "The station")}</h2>
      <p>{t("No hace falta ninguna computadora encendida: un teléfono Android graba, sube el audio y se vigila a sí "
            "mismo. Puede viajar; cada detección conserva dónde se escuchó.",
            "No computer needs to be on: an Android phone records, uploads the audio and monitors itself. It can "
            "travel; each detection keeps the place where it was heard.")}</p>
    </div>
    <dl class="ficha">{ficha}</dl>
  </section>
  <section>
    <h2>{t("Los criterios, uno por uno", "The criteria, one by one")}</h2>
    <div class="criterios">{criterios}</div>
    <p class="nota-pie">{t("Los nombres usan el nombre local cuando lo hay (cenzontle, zanate, cristofué…); si no, el "
                           "de iNaturalist en español o el de BirdNET. El nombre científico siempre acompaña.",
                           "Names are BirdNET's English common names; local Guatemalan names (cenzontle, zanate, "
                           "cristofué…) are noted when there is one. The scientific name is always shown.")}</p>
  </section>
  <section id="creditos">
    <h2>{t("Créditos", "Credits")}</h2>
    <ul class="creditos-lista">{creditos}</ul>
  </section>
</details>

<section class="apoyo-seccion">
  <h2>{t("Apoya la estación", "Support the station")}</h2>
  <p>{t("El diario es gratis y sin anuncios. Si te gusta, puedes invitar un café: ayuda a pagar el micrófono, el "
        "cargador y los repuestos de la estación.",
        "The diary is free and ad-free. If you enjoy it, you can buy me a coffee: it helps pay for the station's "
        "microphone, charger and spare parts.")}</p>
  <button type="button" class="apoyar-grande" data-apoyar aria-haspopup="dialog">{ICONO_CORAZON}{t("Apoya la estación", "Support the station")}</button>
</section>

<aside class="advertencia">
  {t("<strong>Ojo:</strong> es identificación automática con el micrófono de un teléfono; puede equivocarse. "
     "Tómalo como curiosidad, no como registro científico.",
     "<strong>Note:</strong> this is automatic identification with a phone's microphone; it can be wrong. "
     "Take it as a curiosity, not a scientific record.")}
</aside>

<p class="firma">{t("Un proyecto de", "A project by")} <strong>{autor}</strong> · {lugar}</p>
</article>'''

    # ------------------------------------------------------------------ todo

    def generar(self):
        IDIOMA[0] = self.idioma
        es = self.idioma == "es"
        est = self.est
        titulo_sitio = t(self.cfg["titulo"], self.cfg.get("titulo_en", "Bird Diary"))
        if self.salida.exists():
            for hijo in self.salida.iterdir():
                if hijo.name == "clips":
                    continue  # clips locales de prueba
                shutil.rmtree(hijo) if hijo.is_dir() else hijo.unlink()
        self.salida.mkdir(parents=True, exist_ok=True)
        estaticos = Path(__file__).resolve().parent / "estatico"
        self.version = str(int(max(p.stat().st_mtime for p in estaticos.iterdir())))
        self.generado = self.est.ahora.isoformat(timespec="seconds")
        self.mapa = self.datos_mapa()
        self.slugs_mapa = {x["slug"] for x in self.mapa["especies"]}
        self.escribir("datos/mapa.json", json.dumps(self.mapa, ensure_ascii=False))
        if es:
            self.generar_comunes(estaticos)
        self.generar_paginas(titulo_sitio)

    def generar_comunes(self, estaticos: Path):
        """Lo que es igual en los dos idiomas: archivos estáticos, fotos, cantos y lo que lee el teléfono."""
        for p in estaticos.iterdir():
            if p.is_file():
                shutil.copyfile(p, self.salida / p.name)
        if self.dir_fotos.is_dir():
            shutil.copytree(self.dir_fotos, self.salida / "fotos", dirs_exist_ok=True)
        if (self.dir_fotos.parent / "sonidos").is_dir():
            shutil.copytree(self.dir_fotos.parent / "sonidos", self.salida / "sonidos", dirs_exist_ok=True)
        (self.salida / "telefono").mkdir(exist_ok=True)
        for p in (RAIZ / "telefono").glob("*.sh"):
            shutil.copyfile(p, self.salida / "telefono" / p.name)
        # ajustes que el teléfono toma cada 15 min (ver telefono/estacion.sh)
        tel = self.cfg.get("telefono", {})
        self.escribir("telefono/estacion.env", "".join(f"{k}={v}\n" for k, v in [
            ("INICIO", self.cfg["horario"]["inicio"].replace(":", "")),
            ("FIN", self.cfg["horario"]["fin"].replace(":", "")),
            ("BITRATE", tel.get("bitrate", "96k")),
            ("BLOQUE_S", int(tel.get("bloque_s", 600))),
            ("MAX_COLA_MB", int(tel.get("max_cola_mb", 3000))),
            ("AUDIO_SOLO", 1 if tel.get("audio_solo", True) else 0),  # IP Webcam sin cámara (ver estacion.sh)
        ]))

    def generar_paginas(self, titulo_sitio: str):
        est = self.est
        es = self.idioma == "es"
        dias = est.dias
        for i, dia in enumerate(dias):
            ant = dias[i - 1] if i else None
            sig = dias[i + 1] if i + 1 < len(dias) else None
            lead = self.descripcion_dia(dia)
            titulo = f'{fecha_corta(dia["d"], True).capitalize()} · {titulo_sitio}'
            self.escribir(f'dia/{dia["fecha"]}/index.html',
                          self.pagina(titulo, self.cuerpo_dia(dia, ant, sig), lead, f'/dia/{dia["fecha"]}/',
                                      imagen=self.imagen(dia)))
        if dias:
            ult = dias[-1]
            # si hoy todavía no hay ninguna especie confirmada (temprano, o la estación estuvo apagada), la portada muestra
            # el último día con aves, con un aviso arriba: quien llega por un enlace compartido no ve un día vacío
            i = len(dias) - 1
            if not ult["confirmadas"]:
                i = next((k for k in range(len(dias) - 1, -1, -1) if dias[k]["confirmadas"]), i)
            portada = dias[i]
            aviso = self.aviso_hoy_vacio(ult) if portada is not ult else ""
            lead = self.descripcion_dia(portada)
            inicio = self.pagina(f'{titulo_sitio} · {self.cfg["lugar"]}',
                                 self.cuerpo_dia(portada, dias[i - 1] if i else None, dias[i + 1] if i + 1 < len(dias) else None,
                                                 aviso, portada=True), lead, "/", "hoy", imagen=self.imagen(portada))
        else:
            inicio = self.pagina(f'{titulo_sitio} · {self.cfg["lugar"]}', self.cuerpo_vacio(), "", "/", "hoy")
        self.escribir("index.html", inicio)
        nv = len(est.vida)
        self.escribir("archivo/index.html", self.pagina(f'{t("Archivo", "Archive")} · {titulo_sitio}',
                                                        self.cuerpo_archivo(), ruta="/archivo/", activa="archivo"))
        # cada año tiene su página (la del año en curso también, para que los enlaces no se rompan al cambiar de año)
        # y su resumen estilo "Wrapped" en /resumen/AAAA/
        for anio in sorted({d["d"].year for d in dias}):
            self.escribir(f"archivo/{anio}/index.html", self.pagina(
                f'{t("Archivo", "Archive")} {anio} · {titulo_sitio}', self.cuerpo_archivo(anio),
                ruta=f"/archivo/{anio}/", activa="archivo"))
            top = max(self.anual(anio)["esp"].values(), key=lambda x: x["n"], default=None)
            self.escribir(f"resumen/{anio}/index.html", self.pagina(
                t(f"Resumen {anio}", f"{anio} in review") + f" · {titulo_sitio}", self.cuerpo_resumen(anio),
                t(f"El año {anio} en la estación de aves: especies, récords, horarios y clima.",
                  f"{anio} at the bird station: species, records, schedules and weather."),
                f"/resumen/{anio}/", "archivo",
                imagen=top["foto"]["archivo"] if top and top.get("foto") else None))
        self.escribir("especies/index.html", self.pagina(
            f'{t("Especies", "Species")} · {titulo_sitio}', self.cuerpo_especies(),
            t(f"{nv} especies escuchadas por la estación.", f"{nv} species heard by the station."), "/especies/", "especies"))
        vida = list(est.vida.values())  # en orden de descubrimiento
        for i, v in enumerate(vida):
            self.escribir(f'especie/{v["slug"]}/index.html', self.pagina(
                f'{v["nombre"]} · {titulo_sitio}',
                self.cuerpo_especie(v, vida[i - 1] if i else None, vida[i + 1] if i + 1 < len(vida) else None),
                t(f'{v["nombre"]} ({v["cientifico"]}): {v["dias"]} días escuchada por la estación, {miles(v["detecciones"])} detecciones.',
                  f'{v["nombre"]} ({v["cientifico"]}): heard by the station on {v["dias"]} days, {miles(v["detecciones"])} detections.'),
                f'/especie/{v["slug"]}/', "especies", imagen=v["foto"]["archivo"] if v.get("foto") else None,
                og=(f'og/especie/{v["slug"]}.jpg' if es else f'og/especie/{v["slug"]}-en.jpg') if self.con_tarjetas else None))
        self.escribir("acerca/index.html", self.pagina(f'{t("Cómo funciona", "How it works")} · {titulo_sitio}',
                                                       self.cuerpo_acerca(), ruta="/acerca/", activa="acerca"))
        self.escribir("mapa/index.html", self.pagina(
            f'{t("Mapa", "Map")} · {titulo_sitio}', self.cuerpo_mapa(),
            t("Dónde ha escuchado la estación cada especie.", "Where the station has heard each species."), "/mapa/", "mapa"))
        self.escribir("sonda/index.html", self.pagina(
            f'{t("Estación", "Station")} · {titulo_sitio}', self.cuerpo_sonda(),
            t("Salud de la estación acústica: batería, temperatura, conexión, memoria, almacenamiento y CPU.",
              "Health of the acoustic station: battery, temperature, connection, memory, storage and CPU."),
            "/sonda/", "sonda"))
        # la red de estaciones invitadas y la página de cada una (activas, o con aves en el diario)
        visibles = [r for r in est.red.values() if r["activa"] or r["dias_aves"]]
        for r in visibles:
            self.escribir(f'estacion/{r["id"]}/index.html', self.pagina(
                t(f'Estación «{r["nombre"]}»', f'Station “{r["nombre"]}”') + f" · {titulo_sitio}", self.cuerpo_estacion(r),
                t(f'La estación invitada «{r["nombre"]}» ha escuchado {len(r["especies"])} especies de aves para el diario.',
                  f'Guest station “{r["nombre"]}” has heard {len(r["especies"])} bird species for the diary.'),
                f'/estacion/{r["id"]}/', "sonda", og=f'og/estacion/{r["id"]}.jpg' if es else f'og/estacion/{r["id"]}-en.jpg'))
        self.escribir("estaciones/index.html", self.pagina(
            f'{t("La red de estaciones", "The station network")} · {titulo_sitio}', self.cuerpo_red(),
            t("Los teléfonos que escuchan aves para el diario: la estación principal y las invitadas.",
              "The phones listening to birds for the diary: the main station and the guests."), "/estaciones/", "sonda"))
        if es:
            tarjetas_estaciones(self, visibles)
            tarjetas_especies(self)
        self.escribir("sumate/index.html", self.pagina(
            f'{t("Súmate con tu teléfono", "Join with your phone")} · {titulo_sitio}', self.cuerpo_sumate(),
            t("Convierte tu teléfono en una estación que escucha aves para el diario.",
              "Turn your phone into a bird-listening station for the diary."), "/sumate/", "sonda", indexar=False))
        self.escribir("404.html", self.pagina(
            f'{t("No encontrado", "Not found")} · {titulo_sitio}',
            f'<div class="nf">'
            f'<div class="nf-cifra" aria-hidden="true"><span>4</span><span class="nf-nido">{AVE_SVG}<i></i><i></i><i></i></span><span>4</span></div>'
            f'<h1 class="titulo" data-no-encontrado>{t("Aquí no canta nadie.", "Nobody sings here.")}</h1><p class="relato">'
            f'{t("El quetzal buscó por toda la rama y esa página no existe. Puede que el enlace esté mal escrito o que la página haya volado.", "The quetzal searched the whole branch and that page does not exist. The link may be mistyped, or the page has flown away.")}</p>'
            # una ficha que ya no existe (una especie que se retiró del diario): app.js cambia el texto
            f'<p class="relato ficha-retirada" hidden>{t("Esta especie ya no está en el diario: se retiró porque no hubo pruebas suficientes de que se escuchara aquí.", "This species is no longer in the diary: it was removed because there wasn’t enough evidence it was heard here.")}</p>'
            f'<div class="nf-terminal" aria-hidden="true"><p class="nf-barra"><b></b><b></b><b></b><span>birdnet — {t("escuchando", "listening")}</span></p>'
            f'<pre><span class="nf-prompt">$</span> birdnet analizar <span class="nf-ruta">/???</span>\n'
            f'<span class="nf-gris">› {t("escuchando 600 s de audio…", "listening to 600 s of audio…")}</span>\n'
            f'<span class="nf-gris">› {t("espectrograma", "spectrogram")}:</span> <span class="nf-plano">▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁</span>\n'
            f'<span class="nf-gris">› Pharomachrus mocinno ·</span> {t("confianza", "confidence")} 0.00\n'
            f'<span class="nf-error">✗ HTTP 404 · {t("0 especies · silencio total", "0 species · total silence")}</span><span class="nf-cursor">▌</span></pre></div>'
            f'<nav class="nf-salidas"><a class="nf-boton" href="{u("/")}">{t("Volver al diario", "Back to the diary")} →</a>'
            f'<a href="{u("/especies/")}">{t("Ver las especies", "See the species")}</a>'
            f'<a href="{u("/mapa/")}">{t("Abrir el mapa", "Open the map")}</a>'
            f'<a href="{u("/estaciones/")}">{t("Las estaciones", "The stations")}</a></nav></div>'))
        if not es:
            return
        ultimo = dias[-1] if dias else None
        self.escribir_sitemap()
        self.escribir("panel/index.html", self.pagina(f"Panel · {titulo_sitio}", self.cuerpo_panel(),
                                                      "Panel privado del diario.", "/panel/", privada=True))
        self.escribir("datos/panel.json", json.dumps(self.datos_panel(), ensure_ascii=False))
        # lo que escuchó cada estación invitada, para su página de escucha (/sumate/, sumate.js)
        for ident in self.est.invitadas:
            self.escribir(f"datos/invitadas/{ident}.json", json.dumps(self.datos_invitada(ident), ensure_ascii=False))
        self.escribir("datos/diagnostico.json", json.dumps(self.diagnostico(), ensure_ascii=False, indent=1))
        self.escribir("datos/actualizado.json", json.dumps({
            "generado": self.generado,
            "fecha": ultimo["fecha"] if ultimo else None,
            "hasta": hora(ultimo["hasta"]) if ultimo else None,
            "en_curso": bool(ultimo and ultimo["en_curso"]),
            "pedido": os.environ.get("AVES_PEDIDO") or None,  # lo pone el workflow cuando lo pidió el botón
        }, ensure_ascii=False))
        self.escribir("datos/resumen.json", json.dumps([
            {"fecha": d["fecha"], "especies": len(d["confirmadas"]), "detecciones": d["detecciones"],
             "segundos_grabados": d["segundos"], "relato": " ".join([est.relato(d)[0]] + est.relato(d)[1]),
             "lista": [{"cientifico": x["cientifico"], "nombre": x["nombre"], "primera": hora(x["primera"]),
                        "detecciones": x["n"]} for x in d["confirmadas"]]}
            for d in dias], ensure_ascii=False, indent=1))

    # ------------------------------------------------------------------ buscadores e instalación

    def escribir_sitemap(self):
        """sitemap.xml (español e inglés), robots.txt (sin el panel ni la API) y los manifiestos para instalar el sitio."""
        base = self.cfg["sitio_url"].rstrip("/")
        est = self.est
        rutas = ["/", "/especies/", "/archivo/", "/mapa/", "/sonda/", "/acerca/"]
        rutas += [f'/dia/{d["fecha"]}/' for d in est.dias]
        rutas += [f'/especie/{v["slug"]}/' for v in est.vida.values()]
        rutas += [f"/resumen/{a}/" for a in sorted({d["d"].year for d in est.dias})]
        rutas += ["/estaciones/"] + [f"/estacion/{r['id']}/" for r in est.red.values() if r["activa"]]
        hoy = est.ahora.date().isoformat()
        urls = "".join(
            f'<url><loc>{e(base + pre + r)}</loc><lastmod>{hoy if r in ("/", "/especies/", "/archivo/", "/mapa/") else (r[5:15] if r.startswith("/dia/") else hoy)}</lastmod>'
            f'<xhtml:link rel="alternate" hreflang="es" href="{e(base + r)}"/><xhtml:link rel="alternate" hreflang="en" href="{e(base + "/en" + r)}"/></url>'
            for r in rutas for pre in ("", "/en"))
        self.escribir("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                                     f'xmlns:xhtml="http://www.w3.org/1999/xhtml">{urls}</urlset>\n')
        self.escribir("robots.txt", f"User-agent: *\nDisallow: /panel/\nDisallow: /api/\n\nSitemap: {base}/sitemap.xml\n")
        for idioma, nombre in (("es", "manifest"), ("en", "manifest-en")):
            es_ = idioma == "es"
            self.escribir(f"{nombre}.webmanifest", json.dumps({
                "name": self.cfg["titulo"] if es_ else self.cfg.get("titulo_en", "Bird Diary"),
                "short_name": "Aves" if es_ else "Birds",
                "description": (f"Lo que escucha una estación de aves en {self.cfg['lugar']}." if es_
                                else f"What a bird-listening station hears in {self.cfg.get('lugar_en', self.cfg['lugar'])}."),
                "lang": idioma, "start_url": "/" if es_ else "/en/", "scope": "/", "display": "standalone",
                "background_color": "#f6f1e7", "theme_color": "#3f7d38",
                "icons": [{"src": "/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
                          {"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"}],
            }, ensure_ascii=False, indent=1))

    # ------------------------------------------------------------------ panel privado

    def datos_invitada(self, ident: str) -> dict:
        """Las aves de una estación invitada: las del último día en que escuchó algo, cuántas especies lleva, cuáles
        descubrió para el diario y de cuáles es suya la mejor grabación. Lo muestra sumate.js mientras escucha."""
        est = self.est

        # solo las aves confirmadas: las visitas fugaces (una detección dudosa) no cuentan como aves de la estación
        def aves_de(dia: dict) -> list[dict]:
            salida = []
            for esp in dia["confirmadas"]:
                m = (esp.get("estaciones") or {}).get(ident)
                if not m:
                    continue
                foto = esp.get("foto") or {}
                salida.append({
                    "nombre": esp["nombre"], "slug": esp["slug"], "foto": f'/{foto["archivo"]}' if foto.get("archivo") else None,
                    "seg": m["primera"], "veces": m["n"],
                    "descubierta": esp["cientifico"] in dia["nuevas"] and esp.get("primera_estacion") == ident,
                    "grabacion": (esp.get("mejor") or {}).get("estacion") == ident,
                })
            return sorted(salida, key=lambda x: x["seg"])

        por_dia = [(d, aves_de(d)) for d in est.dias]
        con_aves = [(d, a) for d, a in por_dia if a]
        ultimo = con_aves[-1] if con_aves else None
        especies = {a["slug"] for _, aves in con_aves for a in aves}
        info = est.invitadas.get(ident) or {}
        return {
            "id": ident, "nombre": info.get("nombre"), "desde": info.get("desde"), "generado": self.generado,
            "hoy": est.ahora.date().isoformat(),
            "ultimo": {"fecha": ultimo[0]["fecha"], "aves": ultimo[1]} if ultimo else None,
            "especies": len(especies),
            "dias": len(con_aves),
            "descubiertas": [{"nombre": v["nombre"], "slug": v["slug"], "fecha": v["primera_fecha"]}
                             for v in est.vida.values() if v.get("descubierta_id") == ident],
            "grabaciones": sum(1 for v in est.vida.values() if (v.get("mejor") or {}).get("estacion") == ident),
            # sus logros (los mismos de su página): ganados y por ganar
            "logros": [{"icono": l["icono"], "nombre": l["es"][0], "nombre_en": l["en"][0], "ganado": l["ganado"]}
                       for l in (est.red.get(ident) or {}).get("logros", [])],
            "pagina": ident in est.red and bool(est.red[ident]["activa"] or est.red[ident]["dias_aves"]),
            # su colección (pokédex): todas sus especies con el número del diario, y cuántas tiene el diario
            "coleccion": self.coleccion(ident),
            "total_diario": len(est.vida),
        }

    def coleccion(self, ident: str) -> list[dict]:
        est = self.est
        r = est.red.get(ident)
        if not r:
            return []
        desc = {v["cientifico"] for v in r["descubiertas"]}
        grab = {v["cientifico"] for v in r["grabaciones"]}
        salida = []
        for x in r["especies"].values():
            v = est.vida.get(x["cientifico"])
            if not v:
                continue
            n = nivel(v.get("geo"))
            foto = v.get("foto") or {}
            salida.append({"num": v["num"], "nombre": v["nombre"], "slug": v["slug"],
                           "foto": f'/{foto["archivo"]}' if foto.get("archivo") else None,
                           "dias": x["dias"], "veces": x["n"], "rareza": [n[1], n[4]] if n else None,
                           "descubierta": x["cientifico"] in desc, "grabacion": x["cientifico"] in grab})
        return sorted(salida, key=lambda a: a["num"])

    def datos_panel(self) -> dict:
        """Lo de la estación que el panel cruza con las visitas: cada especie (nombre, foto, días, rareza) y cada
        día (especies, detecciones, horas grabadas y especies nuevas, como índices en la lista de especies)."""
        est = self.est
        vida = list(est.vida.values())
        indice = {v["cientifico"]: i for i, v in enumerate(vida)}
        return {
            "generado": self.generado,
            "especies": [{"s": v["slug"], "n": v["nombre"], "c": v["cientifico"], "d": v["dias"], "x": v["detecciones"],
                          "f": v["foto"]["archivo"] if v.get("foto") else None,
                          "v": bool(v.get("foto") and es_vertical(v["foto"])),
                          "k": (nivel(v.get("geo")) or NIVELES[-1])[1],
                          "p": v["primera_fecha"], "e": v.get("descubierta_por")} for v in vida],
            # cada invitada, para su fila del panel: totales y sus últimos 30 días (especies y horas por día)
            "invitadas": {r["id"]: {
                "esp": len(r["especies"]), "da": len(r["dias_aves"]), "h": round(r["segundos"] / 3600, 1),
                "desc": len(r["descubiertas"]), "logros": sum(l["ganado"] for l in r["logros"]),
                "dias": [[d["fecha"], sum(1 for x in d["confirmadas"] if r["id"] in (x.get("estaciones") or {})),
                          round(d["seg_invitadas"].get(r["id"], 0) / 3600, 1)] for d in est.dias[-30:]],
            } for r in est.red.values()},
            "dias": [{"f": d["fecha"], "d": d["detecciones"], "h": round(d["segundos"] / 3600, 1),
                      "s": [indice[x["cientifico"]] for x in d["confirmadas"] if x["cientifico"] in indice],
                      "n": [indice[c] for c in d["nuevas"] if c in indice]}
                     for d in est.dias],
        }

    def cuerpo_panel(self) -> str:
        """El panel privado (/panel/): visitas, países, qué aves interesan (solo las que siguen en el diario), cantos y apoyo.
        Lo llena panel.js con /api/panel (pide la clave del botón) y datos/panel.json."""
        def hoja(clave: str, titulo: str, nota: str = "") -> str:
            n = f'<p class="pn-nota">{nota}</p>' if nota else ""
            return (f'<article class="pn-caja" data-caja="{clave}"><h3>{titulo}</h3>{n}<div class="pn-cuerpo"></div></article>')
        rangos = "".join(f'<button type="button" data-dias="{d}" aria-pressed="{"true" if d == 30 else "false"}">{txt}</button>'
                         for d, txt in [(7, "7 días"), (30, "30 días"), (90, "90 días"), (365, "1 año")])
        return f'''<div class="pn-panel">
<section class="pn-entrar" hidden>
  <p class="pn-kicker">{ICONOS["candado"]}Panel privado</p>
  <h1 class="titulo">¿Cómo va el diario?</h1>
  <p class="relato">Visitas, desde qué países, qué aves interesan más, las estaciones invitadas y el botón para
    escuchar lo de hoy. <span class="pn-con-google" hidden>Entra con tu cuenta de Google.</span><span class="pn-con-clave" hidden>Entra con la clave del panel.</span></p>
  <div class="pn-google" hidden><div class="pn-google-boton"></div></div>
  <form class="pn-form" hidden>
    <input type="password" name="clave" autocomplete="current-password" placeholder="Clave" aria-label="Clave" required>
    <button type="submit">Entrar</button>
  </form>
  <p class="pn-error" role="alert" hidden></p>
</section>
<div class="pn-tablero" hidden>
  <header class="pn-alba">
    {PANEL_BOSQUE}
    <div class="pn-cabeza">
      {AVE_SVG}
      <div class="pn-saludo">
        <h1 class="titulo">¿Cómo va el diario?</h1>
        <p class="pn-periodo"></p>
      </div>
      <div class="pn-controles">
        <div class="pn-rangos" role="group" aria-label="Periodo">{rangos}</div>
        <div class="pn-sesion"><span class="pn-quien" hidden></span>
          <button type="button" class="pn-salir">Salir</button>
          <button type="button" class="pn-salir pn-salir-todo" hidden title="Cierra la sesión del panel en todos tus dispositivos">Salir en todos lados</button></div>
      </div>
    </div>
  </header>
  <div class="pn-hojas">
  <p class="pn-aviso" role="status" hidden></p>
  <section class="pn-noche" data-caja="publico">
    <div class="pn-cab"><h2>Desde dónde nos visitan</h2><p class="pn-nota">Visitas por país, según Cloudflare (sin guardar la IP de nadie).</p></div>
    <div class="pn-cuerpo"></div>
  </section>
  <div class="pn-arriba">
    <section class="pn-alertas" hidden aria-live="polite"></section>
    <section class="pn-escuchar"><h2>Actualizar el diario</h2>{self.barra_actualizar()}</section>
  </div>
  <div class="pn-kpis pn-cifras"></div>
  <section class="pn-resumen" hidden></section>
  <section class="pn-tramo">
    <h2>Día a día</h2>
    <p class="pn-nota">Una visita es una persona que abre el sitio (cuenta una vez por pestaña). Pasa el dedo o el ratón por las barras.</p>
    <div class="pn-par">{hoja("dias", "Visitas")}{hoja("cantosdia", "Cantos escuchados")}</div>
    <div class="pn-dias-tabla"></div>
  </section>
  <section class="pn-tramo">
    <h2>Cómo llegan</h2>
    <div class="pn-tres">
      {hoja("llegan", "De dónde llegan")}
      {hoja("horas", "A qué hora entran", "Hora de Guatemala.")}
      {hoja("equipo", "Con qué y en qué idioma")}
    </div>
  </section>
  <section class="pn-tramo">
    <h2>Las aves que más interesan</h2>
    <p class="pn-nota">Fichas abiertas y cantos escuchados por especie: buenas candidatas para compartir.</p>
    <article class="pn-caja" data-caja="aves"><div class="pn-cuerpo"></div></article>
    <article class="pn-caja" data-caja="megusta"><h3>Las aves con más «Me gusta»</h3>
      <p class="pn-nota">Corazones que dan los visitantes en la ficha de cada ave (un voto por navegador; se puede quitar).</p><div class="pn-cuerpo"></div></article>
  </section>
  <section class="pn-noche" data-caja="estacion">
    <div class="pn-cab"><h2>El plumaje de la estación</h2><p class="pn-nota">Lo que escuchó la estación en esos mismos días. Una pluma por especie: entre más larga, más días se escuchó.</p></div>
    <div class="pn-cuerpo"></div>
  </section>
  <section class="pn-tramo">
    <h2>Uso del sitio</h2>
    <div class="pn-par">
      {hoja("secciones", "Qué ven", "Páginas vistas por sección.")}
      {hoja("paginas", "Páginas más vistas")}
      {hoja("zonas", "Zonas del mapa", "Las que más abren.")}
      {hoja("filtros", "Filtros de rareza")}
    </div>
  </section>
  <section class="pn-tramo">
    <h2>Apoyo y difusión</h2>
    <p class="pn-nota">Quién abre «Apoyar», quién va a PayPal (la donación llega a tu correo) y qué comparten.</p>
    <div class="pn-par">
      {hoja("apoyo", "De la visita al apoyo")}
      {hoja("compartir", "Botón Compartir")}
      {hoja("botones", "Qué botón la abrió")}
      {hoja("montos", "Monto elegido")}
    </div>
  </section>
  <section class="pn-tramo">
    <h2>Detrás del diario</h2>
    <article class="pn-caja pn-invitadas" data-caja="estaciones">
      <h3>Estaciones invitadas</h3>
      <p class="pn-nota">Otras personas suman su teléfono desde el navegador. Escribe el nombre de la estación (el que se verá
        en las aves que escuche), crea la invitación y mándale el enlace. Es personal: quien lo tenga sube audio como esa estación.</p>
      <div class="pn-solicitudes" id="solicitudes" hidden>
        <h4>Quieren sumarse</h4>
        <ul class="pn-sol-lista"></ul>
      </div>
      <form class="pn-inv-form">
        <input type="text" name="nombre" maxlength="40" minlength="2" required placeholder="Nombre de la estación, p. ej. Casa de Ana" aria-label="Nombre de la estación">
        <button type="submit">Crear invitación</button>
      </form>
      <p class="pn-error pn-inv-error" role="alert" hidden></p>
      <div class="pn-inv-enlace" hidden>
        <p class="pn-inv-titulo"></p>
        <input type="text" readonly aria-label="Enlace de la invitación">
        <div class="pn-inv-acciones">
          <button type="button" class="pn-inv-copiar">Copiar enlace</button>
          <button type="button" class="pn-inv-mensaje">Copiar mensaje</button>
          <button type="button" class="pn-inv-compartir">Compartir…</button>
          <a class="pn-inv-wa" target="_blank" rel="noopener">WhatsApp</a>
        </div>
        <p class="pn-inv-ok" role="status"></p>
        <p class="pn-nota">Este enlace solo se muestra ahora. Si se pierde, usa «Enlace nuevo» en la lista.</p>
      </div>
      <ul class="pn-inv-lista"></ul>
      <details class="pn-inv-bajas" hidden><summary></summary><ul class="pn-inv-lista"></ul></details>
    </article>
    {hoja("actions", "Minutos de GitHub Actions", "El repositorio es público: GitHub no cobra los minutos y el diario "
          "se actualiza cada 2 horas. Aquí se ve en qué se van.")}
    <label class="pn-nocontar"><input type="checkbox"> No contar mis visitas en este navegador</label>
  </section>
  </div>
</div>
</div>'''

    def diagnostico(self) -> dict:
        """Calidad del audio y lo que BirdNET sospechó (aunque no llegue al umbral) en el último día."""
        archivos = sorted(self.dir_fotos.parent.glob("dias/*.json"))
        if not archivos:
            return {}
        dia = json.loads(archivos[-1].read_text(encoding="utf-8"))
        diag = dia.get("diagnostico", {})
        cal = list(diag.get("calidad", {}).values())
        mediana = lambda k: sorted(c[k] for c in cal if k in c)[len(cal) // 2] if cal else None
        return {
            "fecha": dia["fecha"],
            "bloques": len(dia.get("bloques", [])),
            "minutos_grabados": round(dia.get("segundos_grabados", 0) / 60),
            "nivel_db": mediana("nivel_db"),
            "agudos_db": mediana("agudos_db"),
            "umbral": self.cfg["confianza_minima"],
            "candidatas": [{"especie": k, "max": v[0], "n": v[1]} for k, v in
                           sorted(diag.get("candidatas", {}).items(), key=lambda kv: -kv[1][0])[:20]],
        }

    def datos_mapa(self) -> dict:
        metros = float(self.cfg.get("precision_mapa_m", 1000))
        zonas: dict[tuple, dict] = {}
        for dia in self.est.dias:
            publicos = [zona_publica(la, lo, metros) for la, lo in dia["lugares"]]
            for esp in dia["confirmadas"]:
                for idx, n in esp["por_lugar"].items():
                    if idx >= len(publicos):
                        continue
                    z = zonas.setdefault(publicos[idx], {"lat": publicos[idx][0], "lon": publicos[idx][1],
                                                          "especies": {}, "por_dia": {}, "nombre": None})
                    nombres = dia["nombres_por_lugar"]
                    if idx < len(nombres) and nombres[idx]:
                        z["nombre"] = nombres[idx]
                    e_ = z["especies"].setdefault(esp["slug"], {
                        "slug": esp["slug"], "nombre": esp["nombre"], "cientifico": esp["cientifico"],
                        "foto": ("/" + esp["foto"]["archivo"]) if esp.get("foto") else None, "n": 0, "dias": 0,
                        "p": self.est.prioridad_foto(esp["cientifico"]),
                        **({"inv": [q["id"], q["nombre"]]} if (q := self.est.red.get(self.est.vida[esp["cientifico"]].get("descubierta_id"))) else {}),
                        **({"vertical": True, "color": esp["foto"].get("color")} if es_vertical(esp.get("foto")) else {})})
                    e_["n"] += n
                    if esp.get("geo") is not None:  # rareza: la más baja de los días en que se oyó ahí
                        e_["geo"] = min(e_.get("geo") or 1.0, esp["geo"])
                        _, clave, r_es, r_en, gemas = nivel(e_["geo"])
                        e_["rareza"] = [clave, t(r_es, r_en), gemas]
                    e_["dias"] += 1
                    e_["ultima"] = dia["fecha"]
                    z["por_dia"].setdefault(dia["fecha"], []).append(esp["slug"])
        # la zona donde está la estación ahora (el último lugar del último día con ubicación)
        actual = None
        for dia in reversed(self.est.dias):
            if dia["lugares"]:
                i = dia["ultimo_lugar"]
                actual = zona_publica(*dia["lugares"][min(i, len(dia["lugares"]) - 1)], metros)
                break
        lugares = []
        for clave, z in zonas.items():
            z["especies"] = sorted(z["especies"].values(), key=lambda x: -x["n"])
            z["dias"] = sorted(z["por_dia"])
            z["actual"] = clave == actual
            lugares.append(z)
        especies = sorted({(x["slug"], x["nombre"]) for z in lugares for x in z["especies"]}, key=lambda t: t[1])
        return {"precision_m": metros, "centro": [self.cfg["latitud"], self.cfg["longitud"]],
                "lugares": lugares, "especies": [{"slug": a, "nombre": b} for a, b in especies]}

    def filtro_mapa(self) -> str:
        """Elegir una especie en el mapa: un buscador y las aves como fichas con su foto (las más escuchadas primero),
        en dos filas que se deslizan de lado; así sigue siendo cómodo con cien especies. Lo maneja mapa.js."""
        por_esp: dict[str, dict] = {}
        for z in self.mapa["lugares"]:
            for x in z["especies"]:
                d = por_esp.setdefault(x["slug"], {**x, "n": 0, "zonas": 0})
                d["n"] += x["n"]
                d["zonas"] += 1
        especies = sorted(por_esp.values(), key=lambda x: (-x["n"], x["nombre"]))

        def cara(x: dict) -> str:
            if x.get("foto"):
                clase = ' class="vertical"' if x.get("vertical") else ""
                return f'<img src="{e(x["foto"])}" alt="" loading="lazy"{clase}>'
            return f'<span class="mf-sin">{AVE_SVG}</span>'
        fichas = [f'<button type="button" class="mf-todas" data-especie="" aria-pressed="true">'
                  f'<span class="mf-cara" aria-hidden="true">✦</span><span class="mf-txt"><strong>{t("Todas", "All")}</strong>'
                  f'<small>{len(especies)} {plural(len(especies), "especie", "especies", "species", "species")}</small></span></button>']
        for x in especies:
            zonas = f'{x["zonas"]} {plural(x["zonas"], "zona", "zonas", "area", "areas")}'
            fichas.append(f'<button type="button" data-especie="{e(x["slug"])}" aria-pressed="false" '
                          f'data-buscar="{e(sin_tildes(x["nombre"] + " " + x.get("cientifico", "")).lower())}" '
                          f'title="{e(x["nombre"])} · {zonas} · {miles(x["n"])} {plural(x["n"], "detección", "detecciones", "detection", "detections")}">'
                          f'<span class="mf-cara">{cara(x)}</span><span class="mf-txt"><strong>{e(x["nombre"])}</strong>'
                          f'<small>{zonas}</small></span></button>')
        return (f'<div class="mapa-filtro"><div class="mf-barra"><label class="buscar"><span class="sr-only">'
                f'{t("Buscar especie en el mapa", "Search species on the map")}</span><input type="search" '
                f'placeholder="{t("Buscar especie…", "Search species…")}" autocomplete="off"></label>'
                f'<p class="mf-estado" aria-live="polite"></p></div>'
                f'<div class="mf-lista" role="group" aria-label="{t("Ver una especie en el mapa", "Show one species on the map")}">'
                f'{"".join(fichas)}</div><p class="nota mf-vacio" hidden>{t("Ninguna especie coincide.", "No species match.")}</p></div>')

    def bloque_mapa(self, titulo: str, fecha: str = "", alto: int = 420, selector: bool = True) -> str:
        filtro = self.filtro_mapa() if selector else ""
        # en la página del mapa, tocar una zona abre su ficha debajo; en un día, una ventanita
        ficha = ' data-ficha="1"' if selector else ""
        panel = '<div class="mapa-zona" hidden aria-live="polite"></div>' if selector else ""
        return (f'<section class="mapa" data-fecha="{e(fecha)}" data-datos="{u("/datos/mapa.json")}"{ficha}>'
                f'<div class="mapa-cabeza"><h2>{e(titulo)}</h2></div>{filtro}'
                f'<div class="mapa-lienzo" style="height:{alto}px"></div>'
                f'<p class="nota mapa-resumen"></p>{panel}<template class="ave-svg">{AVE_SVG}</template></section>')

    @staticmethod
    def estrella(dia: dict) -> dict | None:
        """La especie más escuchada del día que tenga foto (la de la portada)."""
        conf = dia["confirmadas"]
        if not conf:
            return None
        activa = max(conf, key=lambda x: (x["n"], x["conf_max"]))  # la misma que nombra el relato
        return activa if activa.get("foto") else None

    def imagen(self, dia: dict) -> str | None:
        d = self.destacada(dia)
        p = d[0] if d and d[0].get("foto") else self.estrella(dia)
        return p["foto"]["archivo"] if p else None


def podar_medios(salida: Path) -> int:
    """No publica fotos ni cantos de especies que ya no salen en ninguna página (p. ej. una «muy rara» que se retiró por
    falta de pruebas): data/ las conserva por si vuelve, pero el sitio solo lleva lo que usa."""
    usados = set()
    for p in salida.rglob("*"):
        if p.is_file() and p.suffix in (".html", ".json", ".xml"):
            usados.update(re.findall(r"(?:fotos|sonidos)/[A-Za-z0-9._-]+\.(?:jpe?g|png|webp|mp3)", p.read_text(encoding="utf-8")))
    quitados = 0
    for carpeta in ("fotos", "sonidos"):
        for f in sorted((salida / carpeta).glob("*")) if (salida / carpeta).is_dir() else []:
            if f.is_file() and f"{carpeta}/{f.name}" not in usados:
                f.unlink()
                quitados += 1
    return quitados


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--salida", type=Path, default=RAIZ / "site")
    ap.add_argument("--datos", type=Path, default=RAIZ / "data" / "dias")
    ap.add_argument("--config", type=Path, default=RAIZ / "config.json")
    args = ap.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    locales = json.loads((RAIZ / "nombres_locales.json").read_text(encoding="utf-8"))
    indice_fotos = args.datos.parent / "fotos.json"
    fotos = json.loads(indice_fotos.read_text(encoding="utf-8")) if indice_fotos.is_file() else {}
    indice_sonidos = args.datos.parent / "sonidos.json"
    sonidos = json.loads(indice_sonidos.read_text(encoding="utf-8")) if indice_sonidos.is_file() else {}
    nombres_en = json.loads((RAIZ / "nombres_en.json").read_text(encoding="utf-8"))
    ahora = datetime.now(timezone.utc)
    # dos pasadas: español en / y, después, inglés en /en/ (la primera borra la carpeta completa)
    cfg_en = {**cfg, "lugar": cfg.get("lugar_en", cfg["lugar"])}
    for idioma, salida in (("es", args.salida), ("en", args.salida / "en")):
        IDIOMA[0] = idioma
        est = Estacion(cfg_en if idioma == "en" else cfg, locales, args.datos, fotos, ahora=ahora, sonidos=sonidos,
                       nombres_en=nombres_en)
        Sitio(est, salida, args.datos.parent / "fotos", idioma).generar()
    IDIOMA[0] = "es"
    podar_medios(args.salida)
    print(f"Sitio generado en {args.salida} ({len(est.dias)} días, {len(est.vida)} especies; español e inglés)")


if __name__ == "__main__":
    main()
