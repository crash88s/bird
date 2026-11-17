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
from datetime import date, datetime, timezone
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
}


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
    return f"{articulo(esp, definido)} {en_frase(esp['nombre'])}"


def sin_tildes(texto: str) -> str:
    """Para buscar sin importar tildes ni mayúsculas: "Colibrí" -> "colibri"."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def nombre_en_frase(nombre: str) -> str:
    return nombre if IDIOMA[0] == "en" else en_frase(nombre)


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
        self.dias = [self._resumir(d) for d in crudos]
        self.dias.sort(key=lambda d: d["fecha"])
        self._vida()

    def _especie(self, cientifico: str, oficial: str) -> dict:
        loc = self.locales.get(cientifico, {})
        foto = self.fotos.get(cientifico)
        # nombre: el de Guatemala si lo hay; si no, el de iNaturalist (español de América); si no, el de BirdNET
        nombre = loc.get("nombre") or (foto or {}).get("nombre_inat") or oficial
        if IDIOMA[0] == "en":  # en inglés: el nombre común de BirdNET; el de aquí, como dato local
            nombre_en = self.nombres_en.get(cientifico, nombre)
            oficial = f"Locally “{loc['nombre']}”" if loc.get("nombre") else nombre_en
            nombre = nombre_en
        return {"cientifico": cientifico, "slug": slug(cientifico), "oficial": oficial,
                "nombre": nombre, "articulo": loc.get("articulo"), "foto": foto,
                "sonido": self.sonidos.get(cientifico)}

    def _resumir(self, dia: dict) -> dict:
        especies = []
        for cientifico, datos in dia["especies"].items():
            dets = sorted(datos["detecciones"])
            if not dets:
                continue
            horas = [0] * 24
            por_lugar: dict[int, int] = {}
            for det in dets:
                horas[min(23, int(det[0] // 3600))] += 1
                if len(det) > 2:
                    por_lugar[det[2]] = por_lugar.get(det[2], 0) + 1
            esp = self._especie(cientifico, datos["nombre_oficial"])
            esp.update({
                "n": len(dets), "primera": dets[0][0], "ultima": dets[-1][0],
                "conf_max": max(d[1] for d in dets), "horas": horas, "mejor": datos.get("mejor"),
                "por_lugar": por_lugar,
                "geo": datos.get("geo"),  # qué tan esperable era ahí esa semana (modelo geográfico de BirdNET)
            })
            esp["confirmada"] = esp["n"] >= 2 or esp["conf_max"] >= self.cfg["confianza_sola"]
            especies.append(esp)
        confirmadas = sorted((x for x in especies if x["confirmada"]), key=lambda x: x["primera"])
        posibles = sorted((x for x in especies if not x["confirmada"]), key=lambda x: x["primera"])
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
            "lugar_final": self._lugar_final(dia),
            "en_curso": en_curso,
            "hasta": fin_ultimo,
            "detecciones": sum(x["n"] for x in confirmadas),
            "por_hora": [sum(x["horas"][h] for x in confirmadas) for h in range(24)],
            "especies_por_hora": [sum(1 for x in confirmadas if x["horas"][h]) for h in range(24)],
        }

    @staticmethod
    def _lugar_final(dia: dict) -> str | None:
        """Nombre del lugar del último bloque del día (dónde estaba la sonda al final)."""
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
        for dia in self.dias:
            nuevas = []
            for esp in dia["confirmadas"]:
                v = self.vida.get(esp["cientifico"])
                if v is None:
                    v = self.vida[esp["cientifico"]] = {
                        **{k: esp[k] for k in ("cientifico", "slug", "oficial", "nombre", "articulo", "foto", "sonido")},
                        "primera_fecha": dia["fecha"], "primera_hora": esp["primera"],
                        "dias": 0, "detecciones": 0, "mejor": None, "mejor_fecha": None,
                    }
                    nuevas.append(esp["cientifico"])
                v["dias"] += 1
                if esp.get("geo") is not None:
                    v["geo"] = min(v.get("geo") or 1.0, esp["geo"])
                v["detecciones"] += esp["n"]
                v["ultima_fecha"] = dia["fecha"]
                v["ultima_hora"] = esp["ultima"]
                m = esp["mejor"]
                if m and (v["mejor"] is None or m["confianza"] > v["mejor"]["confianza"]):
                    v["mejor"], v["mejor_fecha"] = m, dia["fecha"]
            dia["nuevas"] = nuevas
            dia["acumuladas"] = len(self.vida)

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
                         f"As of {hasta}, we haven't confirmed any species yet."), []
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
        return lead, resto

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


def grafica_horas(dia: dict, sol: tuple[float, float] | None = None, horario: tuple[int, int] = (0, 24)) -> str:
    """Columnas: detecciones por hora, con la foto del ave que más cantó en cada hora, sobre el día y la
    noche, y marcando las horas en que la sonda no grababa (para no confundirlas con silencio)."""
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
    partes = [f'<svg class="grafica" viewBox="0 0 {ancho} {alto}" role="img" '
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
    if en_curso and h0 <= ahora_h <= h1 + 1:
        cx = xh(ahora_h)
        partes.append(f'<line class="ahora" x1="{cx:.1f}" x2="{cx:.1f}" y1="{arriba}" y2="{base}"/>'
                      f'<text class="eje ahora-txt" x="{cx + 5:.1f}" y="{arriba + 12}">{t("ahora", "now")}</text>')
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
            partes.append(f'<path class="barra{" pico" if h == pico else ""}" d="{d}"/>')
            # la foto del ave que más cantó en esa hora, sobre su columna
            quien = next((x for _, x in por_hora[h] if x.get("foto")), None)
            cy = top - r_foto - 3
            if quien:
                partes.append(f'<g class="cara"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_foto + 1.5}"/>'
                              f'<image href="/{e(quien["foto"]["archivo"])}" x="{cx - r_foto:.1f}" y="{cy - r_foto:.1f}" '
                              f'width="{2 * r_foto}" height="{2 * r_foto}" preserveAspectRatio="xMidYMid slice" '
                              f'clip-path="url(#redondo)"/></g>')
            if h == pico:
                partes.append(f'<text class="valor" x="{cx:.1f}" y="{(cy - r_foto - 5) if quien else (top - 6):.1f}" '
                              f'text-anchor="middle">{v}</text>')
        sp = dia["especies_por_hora"][h]
        rango = f"{h}:00–{h + 1}:00"
        if v:
            quienes = ", ".join(f'{nombre_en_frase(x["nombre"])} ({n})' for n, x in por_hora[h][:3])
            if len(por_hora[h]) > 3:
                quienes += t(f" y {len(por_hora[h]) - 3} más", f" and {len(por_hora[h]) - 3} more")
            info = f"{rango} · {v} {plural(v, 'detección', 'detecciones', 'detection', 'detections')}: {quienes}"
        elif h in grabadas:
            info = f"{rango} · " + t("sin cantos confirmados", "no confirmed songs")
        elif h >= limite:
            info = f"{rango} · " + t("todavía no", "not yet")
        else:
            info = f"{rango} · " + t("la sonda no estaba grabando", "the probe wasn't recording")
        partes.append(f'<rect class="zona" x="{izq + banda * i:.1f}" y="{arriba}" width="{banda:.1f}" '
                      f'height="{base - arriba}" data-info="{e(info)}"><title>{e(info)}</title></rect>')
        if h % cada == 0:  # la hora va en el borde de su columna: la barra de las 6 ocupa de 6:00 a 7:00
            partes.append(f'<line class="marca" x1="{xh(h):.1f}" x2="{xh(h):.1f}" y1="{base}" y2="{base + 4}"/>'
                          f'<text class="eje" x="{xh(h):.1f}" y="{alto - 7}" text-anchor="middle">{h}:00</text>')
    if (h1 + 1) % cada == 0:
        partes.append(f'<line class="marca" x1="{xh(h1 + 1):.1f}" x2="{xh(h1 + 1):.1f}" y1="{base}" y2="{base + 4}"/>'
                      f'<text class="eje" x="{xh(h1 + 1) - 2:.1f}" y="{alto - 7}" text-anchor="end">{h1 + 1}:00</text>')
    partes.append("</svg>")
    leyenda = []
    if sol:
        leyenda.append(f'<span><i class="ley-sol"></i>{t("amanecer", "sunrise")} {hora(sol[0] * 3600)} · '
                       f'{t("atardecer", "sunset")} {hora(sol[1] * 3600)}</span>')
        leyenda.append(f'<span><i class="ley-noche"></i>{t("noche", "night")}</span>')
    if tramos:
        leyenda.append(f'<span><i class="ley-sin"></i>{t("sin grabar", "not recording")}</span>')
    partes.append(f'<p class="leyenda-graf">{"".join(leyenda)}</p>' if leyenda else "")
    filas = "".join(f"<tr><td>{h}:00–{h + 1}:00</td><td>{datos[h]}</td><td>{dia['especies_por_hora'][h]}</td></tr>"
                    for h in horas)
    tabla = (f'<details class="tabla"><summary>{t("Ver como tabla", "Show as a table")}</summary><table><thead><tr>'
             f'<th>{t("Hora", "Hour")}</th><th>{t("Detecciones", "Detections")}</th><th>{t("Especies", "Species")}</th>'
             f'</tr></thead><tbody>{filas}</tbody></table></details>')
    return "".join(partes) + tabla


def _paso_bonito(maximo: int) -> int:
    for paso in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if maximo / paso <= 4:
            return paso
    return 10000


def tira_horas(horas: list[int]) -> str:
    """Tira de 24 celdas: cuándo cantó la especie (intensidad = detecciones)."""
    maximo = max(horas) or 1
    celdas = []
    for h, v in enumerate(horas):
        op = 0 if not v else 0.25 + 0.75 * (v / maximo)
        celdas.append(f'<rect x="{h * 10}" y="0" width="8" height="10" rx="1.5" class="celda" '
                      f'style="opacity:{op:.2f}"/>' if v else
                      f'<rect x="{h * 10}" y="4" width="8" height="2" class="celda-vacia"/>')
    return (f'<svg class="tira" viewBox="0 0 238 10" aria-hidden="true">{"".join(celdas)}</svg>'
            '<div class="tira-eje" aria-hidden="true"><span>0</span><span>6</span><span>12</span>'
            '<span>18</span><span>24</span></div>')


ICONO_SONAR = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path class="i-play" d="M8 5v14l11-7z"/>'
               '<path class="i-pausa" d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>')


def botones_escuchar(esp: dict, mejor: dict | None, propia: str | None = None) -> str:
    """Botones para oír el canto: lo que grabó la sonda y una grabación de referencia de iNaturalist."""
    propia = propia or t("Escuchar la grabación de hoy", "Play today's recording")
    asi = t("Así suena", "What it sounds like")
    partes = []
    if mejor:
        partes.append(f'<button type="button" class="sonar propia" data-src="{e(mejor["clip"])}" '
                      f'aria-label="{e(propia)}: {e(esp["nombre"])}">{ICONO_SONAR}<span>{e(propia)}</span></button>')
    if esp.get("sonido"):
        partes.append(f'<button type="button" class="sonar referencia" data-src="/{e(esp["sonido"]["archivo"])}" '
                      f'aria-label="{asi}: {e(esp["nombre"])}">{ICONO_SONAR}<span>{asi}</span></button>')
    return f'<div class="escuchar">{"".join(partes)}</div>' if partes else ""


def creditos(esp: dict) -> str:
    """Créditos cortos: autor (enlazado a la observación original en iNaturalist) y licencia."""
    partes = []
    if esp.get("foto"):
        partes.append(credito(esp["foto"]))
    s = esp.get("sonido")
    if s:
        partes.append(f'{t("Canto", "Song")}: <a href="{e(s["fuente"])}" rel="noopener">{e(s["autor"])}</a> '
                      f'({e(s["licencia"])})')
    return f'<p class="credito">{" · ".join(partes)}</p>' if partes else ""


def reproductor(mejor: dict | None, nombre: str, etiqueta: str | None = None,
                hay_referencia: bool = False) -> str:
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
    return (f'<p class="grabacion">{etiqueta} · {hora(mejor["seg"])} · {round(mejor["confianza"] * 100)}% '
            f'{t("de confianza", "confidence")} · <a href="{e(mejor["clip"])}" download>{t("descargar mp3", "download mp3")}</a></p>')


def credito(foto: dict) -> str:
    return f'{t("Foto", "Photo")}: <a href="{e(foto["fuente"])}" rel="noopener">{e(foto["autor"])}</a> ({e(foto["licencia"])})'


def miniatura(esp: dict, clase: str = "ave-foto") -> str:
    foto = esp.get("foto")
    if not foto:
        return f'<span class="{clase} sin-foto" aria-hidden="true">{AVE_SVG}</span>'
    return (f'<img class="{clase}" src="/{e(foto["archivo"])}" alt="{t("Foto", "Photo")}: {e(esp["nombre"])}" loading="lazy" '
            f'width="{foto["ancho"]}" height="{foto["alto"]}">')


RARA = 0.10  # probabilidad del modelo geográfico por debajo de la cual una especie es rara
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


def foto_grande(esp: dict, enlace: str | None = None) -> str:
    """La foto del ave, protagonista de la ficha (sin foto: un quetzal gris)."""
    foto = esp.get("foto")
    if not foto:
        return f'<div class="ave-foto-grande sin-foto" aria-hidden="true">{AVE_SVG}</div>'
    fondo = f' style="background-color:{foto["color"]}"' if foto.get("color") else ""
    img = (f'<img src="/{e(foto["archivo"])}" alt="{t("Foto", "Photo")}: {e(esp["nombre"])}" loading="lazy" '
           f'decoding="async" width="{foto["ancho"]}" height="{foto["alto"]}">')
    if enlace:
        return f'<a class="ave-foto-grande" href="{enlace}"{fondo}>{img}</a>'
    return f'<div class="ave-foto-grande"{fondo}>{img}</div>'


def tarjeta(esp: dict, nueva: bool) -> str:
    sello = f'<span class="sello">{t("Primera vez", "First time")}</span>' if nueva else ""
    oficial = "" if esp["oficial"] == esp["nombre"] else f'{e(esp["oficial"])} · '
    rango = (t(f'de {hora(esp["primera"])} a {hora(esp["ultima"])}', f'from {hora(esp["primera"])} to {hora(esp["ultima"])}')
             if esp["ultima"] - esp["primera"] >= 60 else t(f'a las {hora(esp["primera"])}', f'at {hora(esp["primera"])}'))
    wiki = t("https://es.wikipedia.org/wiki/", "https://en.wikipedia.org/wiki/") + esp["cientifico"].replace(" ", "_")
    return f'''<li class="ave" id="{esp["slug"]}">
  <time class="ave-hora">{hora(esp["primera"])}</time>
  <div class="ave-ficha">
    {foto_grande(esp, u("/especies/") + "#" + esp["slug"])}
    <div class="ave-cuerpo">
      <h3><a href="{u("/especies/")}#{esp["slug"]}">{e(esp["nombre"])}</a>{sello}{rareza(esp)}</h3>
      <p class="ave-sub">{oficial}<i>{e(esp["cientifico"])}</i> · <a href="{wiki}" rel="noopener">Wikipedia</a></p>
      <p class="ave-datos">{miles(esp["n"])} {plural(esp["n"], "detección", "detecciones", "detection", "detections")} · {rango} ·
        {t("confianza máx.", "max. confidence")} {round(esp["conf_max"] * 100)}%</p>
      {tira_horas(esp["horas"])}
      {botones_escuchar(esp, esp["mejor"])}
      {reproductor(esp["mejor"], esp["nombre"], hay_referencia=bool(esp.get("sonido")))}
      {creditos(esp)}
    </div>
  </div>
</li>'''


def cifras(items: list[tuple[str, str]]) -> str:
    return '<dl class="cifras">' + "".join(
        f'<div><dt>{e(k)}</dt><dd>{v}</dd></div>' for k, v in items) + "</dl>"


# --------------------------------------------------------------------------- páginas


class Sitio:
    def __init__(self, est: Estacion, salida: Path, dir_fotos: Path, idioma: str = "es"):
        self.idioma = idioma
        self.est = est
        self.dir_fotos = dir_fotos
        self.cfg = est.cfg
        self.salida = salida

    def escribir(self, ruta: str, contenido: str):
        destino = self.salida / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="utf-8")

    def pagina(self, titulo: str, cuerpo: str, descripcion: str = "", ruta: str = "/", activa: str = "",
               imagen: str | None = None) -> str:
        cfg = self.cfg
        en = IDIOMA[0] == "en"
        base = cfg["sitio_url"].rstrip("/")
        con_mapa = 'class="mapa"' in cuerpo
        extra_head = (f'<link rel="preload" as="image" href="/{e(imagen)}" fetchpriority="high">\n' if imagen else "")
        if con_mapa:
            extra_head += f'<link rel="stylesheet" href="/leaflet.css?v={self.version}">\n'
        extra_js = (f'<script src="/leaflet.js?v={self.version}" defer></script>\n'
                    f'<script src="/mapa.js?v={self.version}" defer></script>\n') if con_mapa else ""
        url = base + u(ruta)
        og_imagen = (f'<meta property="og:image" content="{e(base + "/" + imagen)}">\n'
                     f'<meta name="twitter:card" content="summary_large_image">\n') if imagen else ""
        secciones = [("hoy", "/", t("Hoy", "Today")), ("especies", "/especies/", t("Especies", "Species")),
                     ("archivo", "/archivo/", t("Archivo", "Archive")), ("mapa", "/mapa/", t("Mapa", "Map")),
                     ("sonda", "/sonda/", t("Sonda", "Probe")), ("acerca", "/acerca/", t("Cómo funciona", "How it works"))]
        nav = "".join(f'<a href="{u(href)}"{ACTUAL if clave == activa else ""}>{txt}</a>' for clave, href, txt in secciones)
        nav_pie = "".join(f'<a href="{u(href)}">{txt}</a>' for _, href, txt in secciones) + \
            f'<a href="{u("/feed.xml")}">RSS</a>'
        desc = e(descripcion or t(f"Lo que escucha una estación de aves en {cfg['lugar']}.",
                                  f"What a bird-listening station hears in {cfg['lugar']}."))
        inicio = int(str(cfg.get("desde", "2026"))[:4])
        anios = f"{inicio}" if self.est.ahora.year <= inicio else f"{inicio}–{self.est.ahora.year}"
        titulo_sitio = t(cfg["titulo"], cfg.get("titulo_en", "Bird diary"))
        lugar = self.est.lugar_actual or cfg["lugar"]  # dónde está la sonda (cambia si viaja)
        # el mismo contenido en el otro idioma
        otra = ruta if en else "/en" + ruta
        idioma = (f'<a class="idioma" href="{otra}" hreflang="{"es" if en else "en"}" lang="{"es" if en else "en"}" '
                  f'title="{"Leer en español" if en else "Read in English"}">{ICONO_GLOBO}'
                  f'<span>{"ES" if en else "EN"}</span></a>')
        tema = (f'<div class="tema"><button type="button" class="tema-boton" aria-haspopup="true" aria-expanded="false" '
                f'title="{t("Apariencia", "Appearance")}" aria-label="{t("Apariencia", "Appearance")}">'
                f'{ICONO_TEMA["auto"]}{ICONO_TEMA["claro"]}{ICONO_TEMA["oscuro"]}</button>'
                f'<div class="tema-menu" role="menu" hidden>'
                f'<p class="tema-titulo">{t("Apariencia", "Appearance")}</p>'
                + "".join(f'<button type="button" role="menuitemradio" data-tema="{k}" aria-checked="false">'
                          f'{ICONO_TEMA[k]}<span>{txt}</span></button>'
                          for k, txt in [("auto", t("Automático", "Automatic")), ("claro", t("Claro", "Light")),
                                         ("oscuro", t("Oscuro", "Dark"))])
                + '</div></div>')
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
{og_imagen}<link rel="canonical" href="{e(url)}">
<link rel="alternate" hreflang="es" href="{e(base + ruta)}">
<link rel="alternate" hreflang="en" href="{e(base + "/en" + ruta)}">
<link rel="alternate" hreflang="x-default" href="{e(base + ruta)}">
<link rel="alternate" type="application/rss+xml" title="{e(titulo_sitio)}" href="{u("/feed.xml")}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#f6f1e7">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/estilo.css?v={self.version}">
{extra_head}
</head>
<body>
<header class="cabecera">
  <a class="marca" href="{u("/")}">{AVE_SVG}
    <span><strong>{e(titulo_sitio)}</strong><small>{e(lugar)}</small></span></a>
  <nav class="nav-principal" aria-label="{t("Secciones", "Sections")}">{nav}</nav>
  <div class="ajustes">{idioma}{tema}</div>
</header>
<main>
{cuerpo}
</main>
<footer class="pie">
  <p class="estado" data-inicio="{e(cfg.get("horario", {}).get("inicio", "04:00"))}" data-fin="{e(cfg.get("horario", {}).get("fin", "20:00"))}">
    <span class="punto"></span><a class="estado-texto" href="{u("/sonda/")}">{t("Consultando la sonda…", "Checking the probe…")}</a></p>
  <div class="pie-cols">
    <div class="pie-marca">
      <p class="pie-nombre">{AVE_SVG}<strong>{e(titulo_sitio)}</strong></p>
      <p>{t('Una sonda acústica escucha afuera; <a href="https://birdnet.cornell.edu/">BirdNET</a> (Cornell Lab of '
            'Ornithology y Universidad Tecnológica de Chemnitz) identifica los cantos y este diario se escribe solo. '
            'Las identificaciones automáticas pueden equivocarse.',
            'An acoustic probe listens outdoors; <a href="https://birdnet.cornell.edu/">BirdNET</a> (Cornell Lab of '
            'Ornithology and Chemnitz University of Technology) identifies the songs and this diary writes itself. '
            'Automatic identifications can be wrong.')}</p>
    </div>
    <nav class="pie-nav" aria-label="{t("Secciones", "Sections")}">{nav_pie}</nav>
  </div>
  <div class="pie-legal">
    <p>© {anios} {e(cfg.get("autor", "Selvin Mejía"))}. {t("Todos los derechos reservados.", "All rights reserved.")}</p>
    <p>{t("Fotos y cantos de referencia: sus autores en iNaturalist, con licencias Creative Commons · "
          "Mapa satelital: Esri, Maxar, Earthstar Geographics · Nombres de lugares: © colaboradores de OpenStreetMap",
          "Reference photos and recordings: their authors on iNaturalist, under Creative Commons licenses · "
          "Satellite map: Esri, Maxar, Earthstar Geographics · Place names: © OpenStreetMap contributors")}</p>
  </div>
</footer>
<script src="/app.js?v={self.version}" defer></script>
{extra_js}
</body>
</html>
'''

    # ------------------------------------------------------------------ día

    def cuerpo_dia(self, dia: dict, anterior: dict | None, siguiente: dict | None) -> str:
        lead, resto = self.est.relato(dia)
        conf = dia["confirmadas"]
        primer_dia = dia["fecha"] == self.est.dias[0]["fecha"]
        tarjetas = "\n".join(tarjeta(x, x["cientifico"] in dia["nuevas"] and not primer_dia) for x in conf)
        posibles = ""
        if dia["posibles"]:
            items = "".join(
                f'<li>{foto_grande(x)}<span class="p-txt"><strong>{e(x["nombre"])}</strong>'
                f'<i>{e(x["cientifico"])}</i><small>{rareza(x)} {t("se oyó a las", "heard at")} {hora(x["primera"])}</small>'
                f'</span></li>' for x in dia["posibles"])
            np_ = len(dia["posibles"])
            posibles = (f'<details class="posibles" open><summary><span class="p-titulo">'
                        f'{t("Visitas fugaces", "Fleeting visitors")}</span><span class="p-cuenta">{np_}</span></summary>'
                        f'<p class="nota">' + t("Se oyeron una sola vez, sin la seguridad suficiente para entrar al diario. "
                                                "¿Andaban por ahí? Puede que sí.",
                                                "Heard just once, without enough certainty to make the diary. "
                                                "Were they around? Maybe.")
                        + f'</p><ul class="tarjetas-mini">{items}</ul></details>')
        nav = '<nav class="dias">'
        nav += (f'<a href="{u("/dia/" + anterior["fecha"] + "/")}" rel="prev">← {fecha_corta(anterior["d"])}</a>'
                if anterior else "<span></span>")
        nav += (f'<a href="{u("/dia/" + siguiente["fecha"] + "/")}" rel="next">{fecha_corta(siguiente["d"])} →</a>'
                if siguiente else "<span></span>")
        nav += "</nav>"
        bloque_grafica = ""
        if dia["detecciones"]:
            pico = max(range(24), key=lambda h: dia["por_hora"][h])
            bloque_grafica = (f'<section class="panel"><h2>{t("Actividad por hora", "Activity by hour")}</h2>'
                              f'<p class="nota">' + t(f'Cantos de las especies confirmadas; la foto es el ave que más '
                                                      f'cantó en cada hora. La más movida fue de {pico}:00 a {pico + 1}:00.',
                                                      f'Songs of confirmed species; the photo is the bird heard most in '
                                                      f'each hour. The busiest was {pico}:00 to {pico + 1}:00.')
                              + f'</p>{grafica_horas(dia, self.sol(dia), self.horario_horas())}</section>')
        lista = (f'<section><h2>{t("En orden de aparición", "In order of appearance")}</h2><ol class="aves">{tarjetas}</ol>'
                 f'{posibles}</section>' if conf else posibles)
        if any(x["por_lugar"] for x in conf):
            lista = self.bloque_mapa(t("Dónde se escuchó", "Where it was heard"), fecha=dia["fecha"], alto=300,
                                     selector=False) + lista
        portada = ""
        p = self.estrella(dia)
        if p:
            f_ = p["foto"]
            rango_p = (t(f'de {hora(p["primera"])} a {hora(p["ultima"])}', f'from {hora(p["primera"])} to {hora(p["ultima"])}')
                       if p["ultima"] - p["primera"] >= 60 else t(f'a las {hora(p["primera"])}', f'at {hora(p["primera"])}'))
            titulo_p = (t("La más escuchada hasta ahora", "Most heard so far") if dia["en_curso"]
                        else t("La más escuchada del día", "Most heard of the day"))
            fondo = (f'background-color:{f_["color"]};' if f_.get("color") else "") + (
                f'background-image:url({f_["lqip"]});' if f_.get("lqip") else "")
            portada = (f'<figure class="portada"><div class="portada-marco" style="{fondo}">'
                       f'<img src="/{e(f_["archivo"])}" alt="{t("Foto", "Photo")}: {e(p["nombre"])}" class="aparece" '
                       f'fetchpriority="high" decoding="async" onload="this.classList.add(\'lista\')" '
                       f'width="{f_["ancho"]}" height="{f_["alto"]}"></div>'
                       f'<figcaption><strong>{titulo_p}:</strong> {e(p["nombre"])} {rareza(p)}, <i>{e(p["cientifico"])}</i> · '
                       f'{miles(p["n"])} {plural(p["n"], "detección", "detecciones", "detection", "detections")}, {rango_p}. '
                       f'{credito(p["foto"])}</figcaption></figure>')
        lugares_dia = (" · " + e(enumerar(dia["lugares_nombres"]))) if dia["lugares_nombres"] else ""
        barra = ""
        if dia["fecha"] == self.est.ahora.date().isoformat() or dia is self.est.dias[-1]:
            barra = self.barra_actualizar(dia["en_curso"])
        return f'''<article class="entrada">
  <p class="fecha"><a href="{u("/dia/" + dia["fecha"] + "/")}">{fecha_larga(dia["d"])}</a>{lugares_dia}</p>
  {barra}
  <h1 class="lead">{e(lead)}</h1>
  {"".join(f"<p class='relato'>{e(r)}</p>" for r in resto)}
  {portada}
  {cifras([(t("Especies", "Species"), str(len(conf))), (t("Detecciones", "Detections"), miles(dia["detecciones"])),
           (t("Grabación", "Recorded"), duracion(dia["segundos"])),
           (t("Especies en la estación", "Station species"), f'{dia["acumuladas"]}')])}
  {bloque_grafica}
  {lista}
  {nav}
</article>'''

    def horario_horas(self) -> tuple[int, int]:
        """Horas enteras del horario de grabación, p. ej. (0, 24) o (4, 20)."""
        h = self.cfg["horario"]
        ini, fin = int(h["inicio"][:2]), int(h["fin"][:2]) + (1 if int(h["fin"][3:5]) else 0)
        return (0, 24) if fin <= ini else (ini, fin)

    def sol(self, dia: dict) -> tuple[float, float] | None:
        """Amanecer y atardecer donde estaba la sonda ese día (o en el punto de config.json)."""
        la, lo = dia["lugares"][0] if dia.get("lugares") else (self.cfg["latitud"], self.cfg["longitud"])
        return sol_del_dia(dia["d"], la, lo, self.est.tz)

    # ------------------------------------------------------------------ resto

    def barra_actualizar(self, en_curso: bool = False) -> str:
        """Botón "Escuchar lo de hoy ahora" (ver app.js y /api/actualizar del Worker)."""
        h = self.cfg["horario"]
        medianoche = h["fin"] in ("24:00", "00:00") or h["inicio"] == h["fin"]
        cuando = (t("a medianoche", "at midnight") if medianoche else t("esta noche", "tonight"))
        curso = (t(f'<span class="sello">En curso</span> El diario se completa solo {cuando}. ',
                   f'<span class="sello">In progress</span> The diary completes itself {cuando}. ') if en_curso else "")
        clave = t("Clave del botón", "Button password")
        return (f'<div class="actualizar" data-generado="{self.generado}">'
                f'<p class="act-texto">{curso}<span class="act-hora">{t("Actualizado", "Updated")}: '
                f'{hora(self.est.ahora.hour * 3600 + self.est.ahora.minute * 60)}</span></p>'
                f'<button type="button" class="act-boton">{t("Escuchar lo de hoy ahora", "Listen to today now")}</button>'
                f'<form class="act-clave" hidden><input type="password" autocomplete="current-password" '
                f'placeholder="{clave}" aria-label="{clave}" required>'
                f'<button type="submit">{t("Guardar", "Save")}</button></form>'
                f'<p class="act-mensaje" role="status" aria-live="polite"></p></div>')

    def cuerpo_vacio(self) -> str:
        return f'''<article class="entrada">
  <p class="fecha">{t("Muy pronto", "Coming soon")}</p>
  {self.barra_actualizar()}
  <h1 class="lead">{t("La estación todavía no ha escuchado nada.", "The station hasn't heard anything yet.")}</h1>
  <p class="relato">{t("La sonda graba desde temprano y, cada noche, BirdNET revisa el audio del día. La primera "
                       "entrada de este diario aparece esa noche, o antes si alguien toca «Escuchar lo de hoy ahora».",
                       "The probe records from early morning and, every night, BirdNET reviews the day's audio. The "
                       "first entry of this diary appears that night, or sooner if someone taps “Listen to today now”.")}</p>
  <p class="relato"><a href="{u("/acerca/")}">{t("Cómo funciona", "How it works")} →</a></p>
</article>'''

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
                c = cuenta.setdefault(x["cientifico"], {**x, "n": 0})
                c["n"] += x["n"]
        top = sorted(cuenta.values(), key=lambda x: -x["n"])[:3]
        nuevas = sum(len(d["nuevas"]) for d in ds if d is not primer_dia)
        nd, ne = len(ds), len(cuenta)
        datos = [f'{nd} {plural(nd, "día", "días", "day", "days")}',
                 f'{ne} {plural(ne, "especie", "especies", "species", "species")}']
        if nuevas:
            datos.append(f'<span class="sello">{nuevas} {plural(nuevas, "nueva", "nuevas", "new", "new")}</span>')
        caras = (f'<span class="a-caras">{"".join(miniatura(x, "a-foto") for x in top)}</span>' if top else "")
        nombre = t(MESES[m - 1].capitalize(), MONTHS[m - 1])
        # calendario: lunes primero; cada día escuchado se pinta según cuántas especies tuvo
        por_dia = {d["d"].day: d for d in ds}
        primero = date(anio, m, 1)
        n_dias = ((date(anio + (m == 12), m % 12 + 1, 1)) - primero).days
        celdas = []
        for dia in range(1, n_dias + 1):
            f = date(anio, m, dia)
            estilo = f' style="grid-column-start:{f.weekday() + 1}"' if dia == 1 else ""
            d = por_dia.get(dia)
            if d:
                n = len(d["confirmadas"])
                k = 0 if n == 0 else min(4, 1 + (3 * n) // tope)
                txt = f'{fecha_corta(f)}: {n} {plural(n, "especie", "especies", "species", "species")}'
                k = f"{k} c-hoy" if f == hoy else k
                celdas.append(f'<a class="c{k}" href="{u("/dia/" + d["fecha"] + "/")}" title="{txt}" aria-label="{txt}"{estilo}>{dia}</a>')
            else:
                # antes de que existiera la estación o en el futuro: tenue; un día sin grabar: punteado
                clase = "c-futuro" if f > hoy or f < primer_dia["d"] else "c-vacio"
                celdas.append(f'<span class="{clase}"{estilo}>{dia}</span>')
        iniciales = t("LMMJVSD", "MTWTFSS")
        cabeza = "".join(f'<b aria-hidden="true">{x}</b>' for x in iniciales)
        calendario = (f'<div class="cal-caja"><div class="cal" role="group" aria-label="{nombre} {anio}">{cabeza}{"".join(celdas)}</div>'
                      f'{leyenda}</div>')
        # lista de días
        filas = []
        for d in ds:
            c = d["confirmadas"]
            topd = max(c, key=lambda x: x["n"]) if c else None
            primera = (t(f'más escuchada: {e(en_frase(topd["nombre"]))}', f'most heard: {e(topd["nombre"])}') if topd
                       else t("sin especies confirmadas", "no confirmed species"))
            nn = len(d["nuevas"])
            sello = (f' · <span class="sello">{nn} {plural(nn, "nueva", "nuevas", "new", "new")}</span>'
                     if d["nuevas"] and d is not primer_dia else "")
            mini = (f'<span class="a-caras">{"".join(miniatura(x, "a-foto") for x in sorted(c, key=lambda x: -x["n"])[:4])}</span>'
                    if c else '<span class="a-caras"><span class="a-foto sin-foto"></span></span>')
            dia_sem = t(DIAS_SEMANA[d["d"].weekday()][:3], WEEKDAYS[d["d"].weekday()][:3])
            filas.append(f'<li><a href="{u("/dia/" + d["fecha"] + "/")}"><span class="a-fecha">{dia_sem} {d["d"].day}</span>{mini}'
                         f'<span class="a-n">{len(c)}</span><span class="a-txt">{primera}{sello}</span></a></li>')
        return (f'<details class="mes" id="{anio}-{m:02d}"{" open" if abierto else ""}>'
                f'<summary><span class="mes-nombre">{nombre} <span class="mes-anio">{anio}</span></span>'
                f'<span class="mes-datos">{" · ".join(datos)}</span>{caras}</summary>'
                f'<div class="mes-cuerpo">{calendario}<ul class="archivo">{"".join(filas)}</ul></div></details>')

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
        ordenar = t("Ordenar", "Sort")
        botones = "".join(
            f'<button type="button" data-orden="{k}" aria-pressed="{"true" if k == "recientes" else "false"}">{txt}</button>'
            for k, txt in [("recientes", t("Recientes", "Recent")), ("primeras", t("Primeras", "First heard")),
                           ("mas", t("Más escuchadas", "Most heard")), ("nombre", "A–Z")])
        partes = [f'<h1 class="sr-only">{t("Especies", "Species")}</h1>',
                  '<p class="lead lead-chico">' + t(f'{n} {"especie" if n == 1 else "especies"} de las más de {total} '
                                                    f'que tiene Guatemala.',
                                                    f'{n} of the more than {total} bird species in Guatemala.') + '</p>',
                  f'<div class="medidor" role="img" aria-label="{n} / {total}"><span style="width:{min(100, pct):.2f}%"></span></div>',
                  self.filtros_especies(vida),
                  f'<div class="orden" role="group" aria-label="{ordenar}"><span class="orden-txt">{ordenar}:</span>{botones}</div>',
                  f'<p class="nota orden-nota">{t("La que se escuchó más recientemente va primero.", "Most recently heard first.")}</p>']
        if not vida:
            partes.append(f'<p class="relato">{t("Todavía ninguna.", "None yet.")}</p>')
        raras = sorted((v for v in vida if v.get("geo") is not None and v["geo"] < RARA), key=lambda v: v["geo"])[:6]
        if raras:
            tarjetas_raras = "".join(
                f'<li><a href="#{v["slug"]}">{foto_grande(v)}</a><span class="p-txt"><strong>{e(v["nombre"])}</strong>'
                f'<i>{e(v["cientifico"])}</i><small>{rareza(v)} · {fecha_corta(date.fromisoformat(v["primera_fecha"]))}'
                f'</small></span></li>' for v in raras)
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
  <span class="ave-num" title="{t(f"La {i}.ª especie que escuchó la estación", f"Species no. {i} heard by the station")}"><small>{t("n.º", "no.")}</small>{i}</span>
  <div class="ave-ficha">
    {foto_grande(v)}
    <div class="ave-cuerpo">
    <h3>{e(v["nombre"])}{rareza(v)}</h3>
    <p class="ave-sub">{oficial}<i>{e(v["cientifico"])}</i></p>
    <p class="ave-datos">{ultima}{t("Primera vez", "First heard")}: <a href="{u("/dia/" + v["primera_fecha"] + "/")}#{v["slug"]}">{fecha_corta(d0, True)}</a>, {t("a las", "at")} {hora(v["primera_hora"])} ·
      {v["dias"]} {plural(v["dias"], "día", "días", "day", "days")} · {miles(v["detecciones"])} {plural(v["detecciones"], "detección", "detecciones", "detection", "detections")}</p>
    {botones_escuchar(v, v["mejor"], t("Escuchar la mejor grabación", "Play the best recording"))}
    {reproductor(v["mejor"], v["nombre"], t("Mejor grabación", "Best recording") + ": " + fecha_corta(date.fromisoformat(v["mejor_fecha"]))) if v["mejor"] else ""}
    {creditos(v)}
    {f'<p class="ave-datos"><a href="{u("/mapa/")}?especie={v["slug"]}">{t("Ver dónde se escuchó", "See where it was heard")} →</a></p>' if v["slug"] in self.slugs_mapa else ""}
    </div>
  </div>
</li>''')
        partes.append(f'<ol class="aves">{"".join(items)}</ol>')
        return "".join(partes)

    def filtros_especies(self, vida: list[dict]) -> str:
        """Buscador y filtro por rareza (las insignias son botones); lo maneja app.js."""
        cuenta = {}
        for v in vida:
            n = nivel(v.get("geo"))
            if n:
                cuenta[n[1]] = cuenta.get(n[1], 0) + 1
        chips = [f'<button type="button" class="chip-todas" data-nivel="" aria-pressed="true">{t("Todas", "All")} '
                 f'<span class="chip-n">{len(vida)}</span></button>']
        for tope, clave, r_es, r_en, gemas in reversed(NIVELES):
            if clave in cuenta:
                chips.append(f'<button type="button" class="rareza r-{clave}" data-nivel="{clave}" aria-pressed="false">'
                             f'<span class="gemas" aria-hidden="true">{"◆" * gemas}</span>{t(r_es, r_en)} '
                             f'<span class="chip-n">{cuenta[clave]}</span></button>')
        return (f'<div class="filtros"><label class="buscar"><span class="sr-only">{t("Buscar especie", "Search species")}'
                f'</span><input type="search" placeholder="{t("Buscar especie…", "Search species…")}" autocomplete="off"></label>'
                f'<div class="chips" role="group" aria-label="{t("Filtrar por rareza", "Filter by rarity")}">{"".join(chips)}</div>'
                f'<p class="nota filtro-nota" aria-live="polite"></p></div>')

    def cuerpo_mapa(self) -> str:
        n = len(self.mapa["lugares"])
        km = f'{round(self.mapa["precision_m"] / 1000, 1):g}'
        aviso = ("" if n else '<p class="relato">' + t(
            "Todavía no hay ubicaciones. La sonda las manda cuando Termux:API tiene permiso de ubicación «todo el "
            "tiempo»; aparecen aquí después del siguiente procesamiento.",
            "No locations yet. The probe sends them when Termux:API has “allow all the time” location permission; "
            "they show up here after the next processing run.") + '</p>')
        intro = t(f"Dónde ha escuchado la sonda cada especie. Para no revelar dónde vive la sonda, cada punto es una "
                  f"zona aproximada de unos {km} km, no el lugar exacto.",
                  f"Where the probe has heard each species. To avoid revealing where the probe lives, each point is an "
                  f"approximate area of about {km} km, not the exact spot.")
        return f'''<article class="texto mapa-pagina">
<h1 class="sr-only">{t("Mapa", "Map")}</h1>
<p class="relato">{intro}</p>
{aviso}
{self.bloque_mapa(t("Zonas con aves", "Areas with birds"), alto=480)}
</article>'''

    def cuerpo_sonda(self) -> str:
        cfg = self.cfg
        tarjetas = [
            ("almacenamiento", t("Almacenamiento", "Storage")), ("memoria", t("Memoria", "Memory")), ("cpu", "CPU"),
            ("temperatura", t("Temperatura", "Temperature")), ("bateria", t("Batería", "Battery")),
            ("conexion", t("Conexión", "Connection")), ("ubicacion", t("Ubicación", "Location")),
            ("datos", t("Internet usado hoy", "Internet used today")), ("microfono", t("Micrófono", "Microphone")),
            ("cola", t("Cola de subida", "Upload queue")), ("hoy", t("Audio de hoy", "Audio today")),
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
<h1 class="sr-only">{t("Sonda", "Probe")}</h1>
<p class="relato">{t("La sonda es el Android que escucha afuera. Cada 10 minutos reporta cómo está; esta página se "
                     "actualiza sola cada 30 segundos.",
                     "The probe is the Android phone listening outdoors. It reports its health every 10 minutes; "
                     "this page refreshes itself every 30 seconds.")}</p>
<div class="sonda" data-inicio="{e(cfg["horario"]["inicio"])}" data-fin="{e(cfg["horario"]["fin"])}">
  <section class="sonda-estado">
    <span class="punto"></span>
    <div><p class="s-titulo">{t("Consultando la sonda…", "Checking the probe…")}</p><p class="s-detalle"></p></div>
  </section>
  <div class="sonda-grid">{celdas}</div>
  <p class="nota s-pie"></p>
</div>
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
            paso(1, ICONOS["mic"], t("Escuchar", "Listen"),
                 t(f"La sonda graba {'las 24 horas' if todo_el_dia else f'de {a} a {b}'} y corta el audio en "
                   f"bloques de {bloque_min} minutos.",
                   f"The probe records {'around the clock' if todo_el_dia else f'from {a} to {b}'} and cuts the "
                   f"audio into {bloque_min}-minute blocks.")),
            paso(2, ICONOS["nube"], t("Guardar", "Store"),
                 t("Cada bloque sube a Cloudflare con la hora y el lugar donde se grabó. Sin internet, espera en la sonda.",
                   "Each block is uploaded to Cloudflare with the time and place it was recorded. Offline, it waits "
                   "on the probe.")),
            paso(3, ICONOS["onda"], t("Identificar", "Identify"),
                 t("Cada noche, o al pedirlo, BirdNET revisa el audio en ventanas de tres segundos.",
                   "Every night, or on request, BirdNET reviews the audio in three-second windows.")),
            paso(4, ICONOS["libro"], t("Publicar", "Publish"),
                 t("Se escribe el diario con fotos, cantos, gráficas y el mapa, y se publica aquí.",
                   "The diary is written with photos, songs, charts and the map, and published here.")),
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
                                     f'<a href="{u("/sonda/")}">Sonda</a>',
                                     f'Reports memory, battery, temperature and signal every 10 minutes on the '
                                     f'<a href="{u("/sonda/")}">Probe</a> page')),
            (t("Mantenimiento", "Maintenance"), t("Se actualiza sola: revisa ajustes y versiones nuevas cada 15 minutos",
                                                  "Updates itself: checks settings and new versions every 15 minutes")),
        ])
        criterios = "".join([
            criterio("3 s", t("BirdNET escucha el audio en ventanas de tres segundos y da, para cada una, la especie "
                              "más probable y qué tan seguro está.",
                              "BirdNET listens in three-second windows and gives, for each one, the most likely "
                              "species and how confident it is.")),
            criterio(ICONOS["mapa"], t("Solo considera las especies que su modelo geográfico espera en el lugar donde "
                                       "estaba la sonda, en esa semana del año.",
                                       "It only considers the species its geographic model expects where the probe "
                                       "was, in that week of the year.")),
            criterio(f"{minima}%", t(f"Una especie entra al diario con dos detecciones de {minima}% de confianza o "
                                     f"más, o con una sola de {sola}% o más. Las demás quedan como «Visitas fugaces».",
                                     f"A species enters the diary with two detections at {minima}% confidence or "
                                     f"more, or a single one at {sola}% or more. The rest show up as “Fleeting visitors”.")),
            criterio("6 s", t("Del mejor canto de cada especie se guarda un clip de seis segundos con su "
                              "espectrograma: es lo que suena en «Escuchar la grabación de hoy».",
                              "From each species' best song, a six-second clip is kept with its spectrogram: it's "
                              "what plays in “Play today's recording”.")),
        ])
        privacidad = "".join([
            garantia(ICONOS["papelera"], t("El audio no se guarda", "Audio isn't kept"),
                     t("La grabación completa se borra apenas se procesa. Solo quedan clips de seis segundos con cantos.",
                       "The full recording is deleted as soon as it's processed. Only six-second song clips remain.")),
            garantia(ICONOS["voz"], t("Las voces se descartan", "Voices are discarded"),
                     t("BirdNET también reconoce voces humanas: un clip donde se oiga a una persona nunca se publica.",
                       "BirdNET also recognizes human voices: a clip where a person can be heard is never published.")),
            garantia(ICONOS["pin"], t(f"Zonas de ~{km:g} km", f"~{km:g} km areas"),
                     t("El mapa público agrupa los lugares en cuadros aproximados; el punto exacto no se publica.",
                       "The public map groups places into approximate squares; the exact spot is never published.")),
            garantia(ICONOS["candado"], t("Acceso con llave", "Locked access"),
                     t("Solo la sonda puede subir audio, y solo con clave se puede pedir un procesamiento.",
                       "Only the probe can upload audio, and a processing run can only be requested with a password.")),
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
            ('<a href="https://www.esri.com/">Esri</a>',
             t('imágenes satelitales del mapa (Esri, Maxar, Earthstar Geographics), dibujado con '
               '<a href="https://leafletjs.com/">Leaflet</a>.',
               'satellite imagery for the map (Esri, Maxar, Earthstar Geographics), drawn with '
               '<a href="https://leafletjs.com/">Leaflet</a>.')),
            ('<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
             t("nombres de los lugares donde escuchó la sonda (Nominatim), © sus colaboradores (ODbL).",
               "names of the places where the probe listened (Nominatim), © its contributors (ODbL).")),
            (t("Cloudflare y GitHub", "Cloudflare and GitHub"),
             t("Workers y R2 guardan el audio y sirven el sitio; GitHub Actions lo procesa.",
               "Workers and R2 store the audio and serve the site; GitHub Actions processes it.")),
        ])
        autor = e(cfg.get("autor", "Selvin Mejía"))
        return f'''<article class="acerca">
<header class="acerca-cabeza">
  <h1 class="titulo-grande">{t("Un micrófono afuera, una red neuronal y un diario que se escribe solo",
                                "A microphone outdoors, a neural network and a diary that writes itself")}</h1>
  <p class="relato">{t("Una sonda acústica escucha todos los días, en casa o de viaje. Cada canto que reconoce "
                       "queda registrado con su hora, su lugar y, cuando se puede, la foto del ave.",
                       "An acoustic probe listens every day, at home or on the road. Every song it recognizes is "
                       "logged with its time, its place and, when possible, a photo of the bird.")}</p>
</header>
{cifras([(t("Horas de escucha al día", "Listening hours per day"), str(horas)),
         (t("Especies que reconoce BirdNET", "Species BirdNET knows"), t("6.522", "6,522")),
         (t("Días en el diario", "Days in the diary"), miles(n_dias)),
         (t("Especies registradas", "Species recorded"), miles(n_esp))])}

<section>
  <h2>{t("El recorrido de un canto", "The journey of a song")}</h2>
  <ol class="flujo">{flujo}</ol>
</section>

<section class="dos-columnas">
  <div>
    <h2>{t("La sonda", "The probe")}</h2>
    <p>{t("No hace falta ninguna computadora encendida: un teléfono Android conectado a la corriente graba, sube el "
          "audio y se vigila a sí mismo. Puede viajar; si cambia de lugar, cada detección conserva dónde se escuchó.",
          "No computer needs to be on: an Android phone plugged into power records, uploads the audio and monitors "
          "itself. It can travel; if it moves, each detection keeps the place where it was heard.")}</p>
  </div>
  <dl class="ficha">{ficha}</dl>
</section>

<section>
  <h2>{t("Cómo decide qué ave es", "How it decides which bird it is")}</h2>
  <div class="criterios">{criterios}</div>
  <p class="nota-pie">{t("Cada ave lleva además su rareza, según qué tan probable es encontrarla en ese lugar y esa semana del "
                         "año (modelo geográfico de BirdNET, entrenado con millones de avistamientos de eBird):",
                         "Each bird also carries its rarity, from how likely it is to be found in that place and week of "
                         "the year (BirdNET's geographic model, trained on millions of eBird sightings):")}</p>
  {leyenda_rareza()}
  <p class="nota-pie">{t("Los nombres usan el nombre local cuando lo hay (cenzontle, zanate, cristofué…); si no, el "
                         "de iNaturalist en español o el de BirdNET. El nombre científico siempre acompaña.",
                         "Names are BirdNET's English common names; local Guatemalan names (cenzontle, zanate, "
                         "cristofué…) are noted when there is one. The scientific name is always shown.")}</p>
</section>

<section>
  <h2>{t("Privacidad", "Privacy")}</h2>
  <div class="garantias">{privacidad}</div>
</section>

<section>
  <h2>{t("Créditos", "Credits")}</h2>
  <ul class="creditos-lista">{creditos}</ul>
</section>

<aside class="advertencia">
  {t("<strong>Una advertencia honesta.</strong> Es una identificación automática hecha con el micrófono de un "
     "teléfono: puede confundir especies o perder cantos lejanos. Úsalo como curiosidad y punto de partida, no como "
     "registro científico.",
     "<strong>An honest warning.</strong> This is automatic identification with a phone's microphone: it can confuse "
     "species or miss distant songs. Use it as a curiosity and a starting point, not as a scientific record.")}
</aside>

<p class="firma">{t("Un proyecto de", "A project by")} <strong>{autor}</strong> · {lugar}</p>
</article>'''

    # ------------------------------------------------------------------ todo

    def generar(self):
        IDIOMA[0] = self.idioma
        es = self.idioma == "es"
        est = self.est
        titulo_sitio = t(self.cfg["titulo"], self.cfg.get("titulo_en", "Bird diary"))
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
        ]))

    def generar_paginas(self, titulo_sitio: str):
        est = self.est
        es = self.idioma == "es"
        dias = est.dias
        for i, dia in enumerate(dias):
            ant = dias[i - 1] if i else None
            sig = dias[i + 1] if i + 1 < len(dias) else None
            lead, _ = est.relato(dia)
            titulo = f'{fecha_corta(dia["d"], True).capitalize()} · {titulo_sitio}'
            self.escribir(f'dia/{dia["fecha"]}/index.html',
                          self.pagina(titulo, self.cuerpo_dia(dia, ant, sig), lead, f'/dia/{dia["fecha"]}/',
                                      imagen=self.imagen(dia)))
        if dias:
            ult = dias[-1]
            lead, _ = est.relato(ult)
            inicio = self.pagina(f'{titulo_sitio} · {self.cfg["lugar"]}',
                                 self.cuerpo_dia(ult, dias[-2] if len(dias) > 1 else None, None), lead, "/", "hoy",
                                 imagen=self.imagen(ult))
        else:
            inicio = self.pagina(f'{titulo_sitio} · {self.cfg["lugar"]}', self.cuerpo_vacio(), "", "/", "hoy")
        self.escribir("index.html", inicio)
        nv = len(est.vida)
        self.escribir("archivo/index.html", self.pagina(f'{t("Archivo", "Archive")} · {titulo_sitio}',
                                                        self.cuerpo_archivo(), ruta="/archivo/", activa="archivo"))
        # cada año tiene su página (la del año en curso también, para que los enlaces no se rompan al cambiar de año)
        for anio in sorted({d["d"].year for d in dias}):
            self.escribir(f"archivo/{anio}/index.html", self.pagina(
                f'{t("Archivo", "Archive")} {anio} · {titulo_sitio}', self.cuerpo_archivo(anio),
                ruta=f"/archivo/{anio}/", activa="archivo"))
        self.escribir("especies/index.html", self.pagina(
            f'{t("Especies", "Species")} · {titulo_sitio}', self.cuerpo_especies(),
            t(f"{nv} especies escuchadas por la estación.", f"{nv} species heard by the station."), "/especies/", "especies"))
        self.escribir("acerca/index.html", self.pagina(f'{t("Cómo funciona", "How it works")} · {titulo_sitio}',
                                                       self.cuerpo_acerca(), ruta="/acerca/", activa="acerca"))
        self.escribir("mapa/index.html", self.pagina(
            f'{t("Mapa", "Map")} · {titulo_sitio}', self.cuerpo_mapa(),
            t("Dónde ha escuchado la sonda cada especie.", "Where the probe has heard each species."), "/mapa/", "mapa"))
        self.escribir("sonda/index.html", self.pagina(
            f'{t("Sonda", "Probe")} · {titulo_sitio}', self.cuerpo_sonda(),
            t("Salud de la sonda acústica: memoria, CPU, almacenamiento, temperatura, Wi-Fi y micrófono.",
              "Health of the acoustic probe: memory, CPU, storage, temperature, Wi-Fi and microphone."),
            "/sonda/", "sonda"))
        self.escribir("404.html", self.pagina(
            f'{t("No encontrado", "Not found")} · {titulo_sitio}',
            f'<h1 class="titulo">{t("Aquí no canta nadie.", "Nobody sings here.")}</h1><p class="relato">'
            f'{t("Esa página no existe.", "That page does not exist.")} <a href="{u("/")}">'
            f'{t("Volver al diario", "Back to the diary")} →</a></p>'))
        self.escribir("feed.xml", self.feed())
        if not es:
            return
        ultimo = dias[-1] if dias else None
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
                                                          "especies": {}, "por_dia": {}})
                    e_ = z["especies"].setdefault(esp["slug"], {
                        "slug": esp["slug"], "nombre": esp["nombre"], "cientifico": esp["cientifico"],
                        "foto": ("/" + esp["foto"]["archivo"]) if esp.get("foto") else None, "n": 0, "dias": 0})
                    e_["n"] += n
                    if esp.get("geo") is not None:  # rareza: la más baja de los días en que se oyó ahí
                        e_["geo"] = min(e_.get("geo") or 1.0, esp["geo"])
                        _, clave, r_es, r_en, gemas = nivel(e_["geo"])
                        e_["rareza"] = [clave, t(r_es, r_en), gemas]
                    e_["dias"] += 1
                    e_["ultima"] = dia["fecha"]
                    z["por_dia"].setdefault(dia["fecha"], []).append(esp["slug"])
        lugares = []
        for z in zonas.values():
            z["especies"] = sorted(z["especies"].values(), key=lambda x: -x["n"])
            z["dias"] = sorted(z["por_dia"])
            lugares.append(z)
        especies = sorted({(x["slug"], x["nombre"]) for z in lugares for x in z["especies"]}, key=lambda t: t[1])
        return {"precision_m": metros, "centro": [self.cfg["latitud"], self.cfg["longitud"]],
                "lugares": lugares, "especies": [{"slug": a, "nombre": b} for a, b in especies]}

    def bloque_mapa(self, titulo: str, fecha: str = "", alto: int = 420, selector: bool = True) -> str:
        opciones = f'<option value="">{t("Todas las especies", "All species")}</option>' + "".join(
            f'<option value="{e(x["slug"])}">{e(x["nombre"])}</option>' for x in self.mapa["especies"])
        filtro = (f'<label class="mapa-filtro">{t("Especie", "Species")} <select>{opciones}</select></label>' if selector else "")
        return (f'<section class="mapa" data-fecha="{e(fecha)}" data-datos="{u("/datos/mapa.json")}">'
                f'<div class="mapa-cabeza"><h2>{e(titulo)}</h2>{filtro}</div>'
                f'<div class="mapa-lienzo" style="height:{alto}px"></div>'
                f'<p class="nota mapa-resumen"></p></section>')

    @staticmethod
    def estrella(dia: dict) -> dict | None:
        """La especie más escuchada del día que tenga foto (la de la portada)."""
        conf = dia["confirmadas"]
        if not conf:
            return None
        activa = max(conf, key=lambda x: (x["n"], x["conf_max"]))  # la misma que nombra el relato
        return activa if activa.get("foto") else None

    def imagen(self, dia: dict) -> str | None:
        p = self.estrella(dia)
        return p["foto"]["archivo"] if p else None

    def feed(self) -> str:
        cfg = self.cfg
        base = cfg["sitio_url"].rstrip("/")
        items = []
        # solo días terminados: un lector de RSS no vuelve a leer una entrada que ya bajó
        for d in [x for x in reversed(self.est.dias) if not x["en_curso"]][:30]:
            lead, resto = self.est.relato(d)
            fecha = datetime(d["d"].year, d["d"].month, d["d"].day, 21, 0, tzinfo=self.est.tz)
            n = len(d["confirmadas"])
            enlace = base + u(f'/dia/{d["fecha"]}/')
            items.append(f'''<item><title>{e(fecha_corta(d["d"], True).capitalize())}: {n} {plural(n, "especie", "especies", "species", "species")}</title>
<link>{enlace}</link><guid>{enlace}</guid>
<pubDate>{format_datetime(fecha)}</pubDate><description>{e(" ".join([lead] + resto))}</description></item>''')
        return f'''<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{e(t(cfg["titulo"], cfg.get("titulo_en", "Bird diary")))} · {e(cfg["lugar"])}</title><link>{base}{u("/")}</link>
<atom:link href="{base}{u("/feed.xml")}" rel="self" type="application/rss+xml"/>
<description>{e(t(f"Lo que escucha una estación de aves en {cfg['lugar']}.", f"What a bird-listening station hears in {cfg['lugar']}."))}</description><language>{t("es", "en")}</language>
<lastBuildDate>{format_datetime(self.est.ahora)}</lastBuildDate>
{"".join(items)}
</channel></rss>
'''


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
    print(f"Sitio generado en {args.salida} ({len(est.dias)} días, {len(est.vida)} especies; español e inglés)")


if __name__ == "__main__":
    main()
