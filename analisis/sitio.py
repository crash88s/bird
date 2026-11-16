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


AVE_SVG = ('<svg viewBox="0 0 32 32" aria-hidden="true" fill="currentColor"><circle cx="20" cy="11" r="5"/>'
           '<path d="M24.4 9.6 30.5 11.2 24.6 12.9Z"/><path d="M5.5 21.5C7.5 14.5 13.5 11.2 19.6 13c3.4 1 4.6 '
           '4.8 2.6 8-2.8 4.4-10.2 5.6-16.7.5Z"/><path d="M7.2 20.4 1 25.6l8.4-2.2Z"/><path d="M14.6 25.4 13.8 30M18 '
           '25l.7 5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" fill="none"/>'
           '<circle cx="21.3" cy="10" r="1.05" fill="var(--papel)"/></svg>')


# --------------------------------------------------------------------------- texto


def slug(cientifico: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", cientifico.lower()).strip("-")


def fecha_larga(d: date) -> str:
    return f"{DIAS_SEMANA[d.weekday()].capitalize()} {d.day} de {MESES[d.month - 1]} de {d.year}"


def fecha_corta(d: date, anio: bool = False) -> str:
    return f"{d.day} de {MESES[d.month - 1]}" + (f" de {d.year}" if anio else "")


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
    return f"{articulo(esp, definido)} {en_frase(esp['nombre'])}"


def enumerar(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


# --------------------------------------------------------------------------- datos


def zona_publica(lat: float, lon: float, metros: float) -> tuple[float, float]:
    """Centro del cuadro de ~`metros` que contiene el punto: el mapa público nunca muestra el punto exacto."""
    paso_lat = metros / 111_320
    paso_lon = metros / (111_320 * max(0.2, math.cos(math.radians(lat))))
    return (round((math.floor(lat / paso_lat) + 0.5) * paso_lat, 4),
            round((math.floor(lon / paso_lon) + 0.5) * paso_lon, 4))


class Estacion:
    def __init__(self, cfg: dict, locales: dict, dir_dias: Path, fotos: dict | None = None,
                 ahora: datetime | None = None, sonidos: dict | None = None):
        self.cfg = cfg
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
            "en_curso": en_curso,
            "hasta": fin_ultimo,
            "detecciones": sum(x["n"] for x in confirmadas),
            "por_hora": [sum(x["horas"][h] for x in confirmadas) for h in range(24)],
            "especies_por_hora": [sum(1 for x in confirmadas if x["horas"][h]) for h in range(24)],
        }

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
        conf = dia["confirmadas"]
        n = len(conf)
        if dia["en_curso"]:
            return self._relato_en_curso(dia)
        if dia["segundos"] < 60:
            return "Hoy la estación casi no grabó.", []
        if n == 0:
            extra = [] if not dia["posibles"] else [
                "Hubo algunos cantos, pero ninguno con suficiente claridad para estar seguros."]
            return "Hoy no pudimos confirmar ninguna especie.", extra
        primera = conf[0]
        if n == 1:
            lead = (f"Hoy cantó una sola especie: {con_articulo(primera)}. "
                    f"La escuchamos por primera vez a las {hora(primera['primera'])}.")
        else:
            lead = (f"Hoy cantaron {n} especies. La primera fue {con_articulo(primera)} "
                    f"a las {hora(primera['primera'])}.")
        resto = []
        if n >= 2:
            activa = max(conf, key=lambda x: x["n"])
            if activa is primera:
                resto.append(f"También fue la más activa, con {miles(activa['n'])} detecciones.")
            else:
                resto.append(f"La más activa fue {con_articulo(activa, True)}, con {miles(activa['n'])} detecciones.")
        es_primer_dia = self.dias and dia["fecha"] == self.dias[0]["fecha"]
        if es_primer_dia:
            resto.append("Es el primer día de la estación: todo lo que se oyó hoy es nuevo.")
        elif dia["nuevas"]:
            nuevas = [x for x in conf if x["cientifico"] in dia["nuevas"]]
            nombres = [con_articulo(x) for x in nuevas[:3]]
            if len(nuevas) > 3:
                nombres.append(f"{len(nuevas) - 3} más")
            resto.append(f"Por primera vez escuchamos {enumerar(nombres)}.")
        if n >= 2:
            ultima = max(conf, key=lambda x: x["ultima"])
            if ultima is not primera:
                resto.append(f"La última en cantar fue {con_articulo(ultima)}, a las {hora(ultima['ultima'])}.")
        return lead, resto

    def _relato_en_curso(self, dia: dict) -> tuple[str, list[str]]:
        conf = dia["confirmadas"]
        n = len(conf)
        hasta = hora(dia["hasta"])
        if dia["segundos"] < 60:
            return "Hoy la estación apenas está empezando a grabar.", []
        if n == 0:
            return f"Hasta las {hasta} todavía no hemos confirmado ninguna especie.", []
        primera = conf[0]
        if n == 1:
            lead = f"Hasta las {hasta} cantó una sola especie: {con_articulo(primera)}, a las {hora(primera['primera'])}."
        else:
            lead = (f"Hasta las {hasta} cantaron {n} especies. La primera fue {con_articulo(primera)} "
                    f"a las {hora(primera['primera'])}.")
        resto = []
        if n >= 2:
            activa = max(conf, key=lambda x: x["n"])
            resto.append(f"Por ahora, la más activa es {con_articulo(activa, True)}, con {miles(activa['n'])} detecciones.")
        es_primer_dia = self.dias and dia["fecha"] == self.dias[0]["fecha"]
        if dia["nuevas"] and not es_primer_dia:
            nuevas = [x for x in conf if x["cientifico"] in dia["nuevas"]]
            nombres = [con_articulo(x) for x in nuevas[:3]] + ([f"{len(nuevas) - 3} más"] if len(nuevas) > 3 else [])
            resto.append(f"Por primera vez escuchamos {enumerar(nombres)}.")
        return lead, resto


# --------------------------------------------------------------------------- piezas HTML


def grafica_horas(dia: dict) -> str:
    """Columnas: detecciones por hora. Un solo color; etiqueta solo en la hora pico."""
    datos = dia["por_hora"]
    con_algo = [h for h in range(24) if datos[h]] + dia["horas_grabadas"]
    h0 = min([4] + con_algo)
    h1 = max([20] + con_algo)
    horas = list(range(h0, h1 + 1))
    maximo = max([datos[h] for h in horas] + [1])
    paso = _paso_bonito(maximo)
    tope = paso * math.ceil(maximo / paso)
    ancho, alto, izq, abajo, arriba = 640, 200, 34, 24, 18
    banda = (ancho - izq) / len(horas)
    barra = min(24, banda - 2)
    y = lambda v: arriba + (alto - arriba - abajo) * (1 - v / tope)
    partes = [f'<svg class="grafica" viewBox="0 0 {ancho} {alto}" role="img" '
              f'aria-label="Detecciones por hora">']
    for v in range(0, tope + 1, paso):
        partes.append(f'<line class="rejilla" x1="{izq}" x2="{ancho}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                      f'<text class="eje" x="{izq - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{v}</text>')
    pico = max(horas, key=lambda h: datos[h])
    for i, h in enumerate(horas):
        v = datos[h]
        cx = izq + banda * i + banda / 2
        if v:
            top, base = y(v), y(0)
            r = min(4, (base - top))
            x0, x1 = cx - barra / 2, cx + barra / 2
            d = (f"M{x0:.1f},{base:.1f} V{top + r:.1f} Q{x0:.1f},{top:.1f} {x0 + r:.1f},{top:.1f} "
                 f"H{x1 - r:.1f} Q{x1:.1f},{top:.1f} {x1:.1f},{top + r:.1f} V{base:.1f} Z")
            partes.append(f'<path class="barra" d="{d}"/>')
            if h == pico:
                partes.append(f'<text class="valor" x="{cx:.1f}" y="{top - 5:.1f}" text-anchor="middle">{v}</text>')
        sp = dia["especies_por_hora"][h]
        info = f"{h}:00–{h + 1}:00 · {v} detecciones" + (f" · {sp} especies" if v else "")
        partes.append(f'<rect class="zona" x="{izq + banda * i:.1f}" y="{arriba}" width="{banda:.1f}" '
                      f'height="{alto - arriba - abajo}" data-info="{e(info)}"><title>{e(info)}</title></rect>')
        if h % 2 == 0:
            partes.append(f'<text class="eje" x="{cx:.1f}" y="{alto - 6}" text-anchor="middle">{h}</text>')
    partes.append("</svg>")
    filas = "".join(f"<tr><td>{h}:00–{h + 1}:00</td><td>{datos[h]}</td><td>{dia['especies_por_hora'][h]}</td></tr>"
                    for h in horas)
    tabla = (f'<details class="tabla"><summary>Ver como tabla</summary><table><thead><tr><th>Hora</th>'
             f'<th>Detecciones</th><th>Especies</th></tr></thead><tbody>{filas}</tbody></table></details>')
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


def botones_escuchar(esp: dict, mejor: dict | None, propia: str = "Escuchar la grabación de hoy") -> str:
    """Botones para oír el canto: lo que grabó la sonda y una grabación de referencia de iNaturalist."""
    partes = []
    if mejor:
        partes.append(f'<button type="button" class="sonar propia" data-src="{e(mejor["clip"])}" '
                      f'aria-label="{e(propia)}: {e(esp["nombre"])}">{ICONO_SONAR}<span>{e(propia)}</span></button>')
    if esp.get("sonido"):
        partes.append(f'<button type="button" class="sonar referencia" data-src="/{e(esp["sonido"]["archivo"])}" '
                      f'aria-label="Así suena: {e(esp["nombre"])}">{ICONO_SONAR}<span>Así suena</span></button>')
    return f'<div class="escuchar">{"".join(partes)}</div>' if partes else ""


def creditos(esp: dict) -> str:
    partes = []
    if esp.get("foto"):
        partes.append(credito(esp["foto"]))
    s = esp.get("sonido")
    if s:
        lugar = f', {e(s["lugar"])}' if s.get("lugar") else ""
        partes.append(f'Canto de referencia: <a href="{e(s["fuente"])}" rel="noopener">{e(s["autor"])}</a>{lugar} · '
                      f'{e(s["licencia"])} · iNaturalist')
    return f'<p class="credito">{"<br>".join(partes)}</p>' if partes else ""


def reproductor(mejor: dict | None, nombre: str, etiqueta: str = "Mejor grabación del día",
                hay_referencia: bool = False) -> str:
    if not mejor:
        if hay_referencia:
            return ('<p class="sin-clip">Hoy no quedó una grabación propia que se pueda compartir (había voces '
                    'cerca o el canto era débil). Toca «Así suena» para oír cómo canta.</p>')
        return '<p class="sin-clip">Sin clip (había voces cerca o el canto era muy débil).</p>'
    return (f'<figure class="espectro" data-src="{e(mejor["clip"])}">'
            f'<div class="lienzo"><img src="{e(mejor["espectro"])}" alt="Espectrograma del canto: {e(nombre)}" '
            f'loading="lazy" width="900" height="220"><span class="cabezal"></span>'
            f'<button class="play" type="button" aria-label="Escuchar: {e(nombre)}">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true"><path class="i-play" d="M8 5v14l11-7z"/>'
            f'<path class="i-pausa" d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg></button></div>'
            f'<figcaption>{etiqueta} · {hora(mejor["seg"])} · {round(mejor["confianza"] * 100)}% de confianza'
            f' · <a href="{e(mejor["clip"])}" download>mp3</a></figcaption></figure>')


def credito(foto: dict) -> str:
    return (f'Foto: <a href="{e(foto["fuente"])}" rel="noopener">{e(foto["autor"])}</a> · '
            f'{e(foto["licencia"])} · iNaturalist')


def miniatura(esp: dict, clase: str = "ave-foto") -> str:
    foto = esp.get("foto")
    if not foto:
        return f'<span class="{clase} sin-foto" aria-hidden="true">{AVE_SVG}</span>'
    return (f'<img class="{clase}" src="/{e(foto["archivo"])}" alt="Foto: {e(esp["nombre"])}" loading="lazy" '
            f'width="{foto["ancho"]}" height="{foto["alto"]}">')


def tarjeta(esp: dict, nueva: bool) -> str:
    sello = '<span class="sello">Primera vez</span>' if nueva else ""
    oficial = "" if esp["oficial"] == esp["nombre"] else f'{e(esp["oficial"])} · '
    rango = (f'de {hora(esp["primera"])} a {hora(esp["ultima"])}' if esp["ultima"] - esp["primera"] >= 60
             else f'a las {hora(esp["primera"])}')
    wiki = "https://es.wikipedia.org/wiki/" + esp["cientifico"].replace(" ", "_")
    return f'''<li class="ave" id="{esp["slug"]}">
  <time class="ave-hora">{hora(esp["primera"])}</time>
  <div class="ave-cuerpo">
    <div class="ave-cabeza">
      {miniatura(esp)}
      <div>
        <h3><a href="/especies/#{esp["slug"]}">{e(esp["nombre"])}</a>{sello}</h3>
        <p class="ave-sub">{oficial}<i>{e(esp["cientifico"])}</i> · <a href="{wiki}" rel="noopener">Wikipedia</a></p>
      </div>
    </div>
    {botones_escuchar(esp, esp["mejor"])}
    {reproductor(esp["mejor"], esp["nombre"], hay_referencia=bool(esp.get("sonido")))}
    <p class="ave-datos">{miles(esp["n"])} {"detección" if esp["n"] == 1 else "detecciones"} · {rango} ·
      confianza máx. {round(esp["conf_max"] * 100)}%</p>
    {tira_horas(esp["horas"])}
    {creditos(esp)}
  </div>
</li>'''


def cifras(items: list[tuple[str, str]]) -> str:
    return '<dl class="cifras">' + "".join(
        f'<div><dt>{e(k)}</dt><dd>{v}</dd></div>' for k, v in items) + "</dl>"


# --------------------------------------------------------------------------- páginas


class Sitio:
    def __init__(self, est: Estacion, salida: Path, dir_fotos: Path):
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
        con_mapa = 'class="mapa"' in cuerpo
        extra_head = (f'<link rel="preload" as="image" href="/{e(imagen)}" fetchpriority="high">\n' if imagen else "")
        if con_mapa:
            extra_head += f'<link rel="stylesheet" href="/leaflet.css?v={self.version}">\n'
        extra_js = (f'<script src="/leaflet.js?v={self.version}" defer></script>\n'
                    f'<script src="/mapa.js?v={self.version}" defer></script>\n') if con_mapa else ""
        url = cfg["sitio_url"].rstrip("/") + ruta
        og_imagen = (f'<meta property="og:image" content="{e(cfg["sitio_url"].rstrip("/") + "/" + imagen)}">\n'
                     f'<meta name="twitter:card" content="summary_large_image">\n') if imagen else ""
        nav = "".join(
            f'<a href="{href}"{ACTUAL if clave == activa else ""}>{txt}</a>'
            for clave, href, txt in [("hoy", "/", "Hoy"), ("archivo", "/archivo/", "Archivo"),
                                     ("especies", "/especies/", "Especies"), ("mapa", "/mapa/", "Mapa"),
                                     ("sonda", "/sonda/", "Sonda"),
                                     ("acerca", "/acerca/", "Cómo funciona")])
        desc = e(descripcion or f"Lo que escucha una estación de aves en {cfg['lugar']}.")
        nav_pie = "".join(f'<a href="{href}">{txt}</a>' for href, txt in [
            ("/", "Hoy"), ("/archivo/", "Archivo"), ("/especies/", "Especies"), ("/mapa/", "Mapa"),
            ("/sonda/", "Sonda"), ("/acerca/", "Cómo funciona"), ("/feed.xml", "RSS")])
        inicio = int(str(cfg.get("desde", "2026"))[:4])
        anios = f"{inicio}" if self.est.ahora.year <= inicio else f"{inicio}–{self.est.ahora.year}"
        return f'''<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<meta name="description" content="{desc}">
<meta property="og:type" content="website">
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{e(url)}">
<meta property="og:locale" content="es_GT">
{og_imagen}<link rel="canonical" href="{e(url)}">
<link rel="alternate" type="application/rss+xml" title="{e(cfg["titulo"])}" href="/feed.xml">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#f6f1e7" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#141812" media="(prefers-color-scheme: dark)">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/estilo.css?v={self.version}">
{extra_head}
</head>
<body>
<header class="cabecera">
  <a class="marca" href="/">{AVE_SVG}
    <span><strong>{e(cfg["titulo"])}</strong><small>{e(cfg["lugar"])}</small></span></a>
  <nav>{nav}</nav>
</header>
<main>
{cuerpo}
</main>
<footer class="pie">
  <p class="estado" data-inicio="{e(cfg.get("horario", {}).get("inicio", "04:00"))}" data-fin="{e(cfg.get("horario", {}).get("fin", "20:00"))}">
    <span class="punto"></span><a class="estado-texto" href="/sonda/">Consultando la sonda…</a></p>
  <div class="pie-cols">
    <div class="pie-marca">
      <p class="pie-nombre">{AVE_SVG}<strong>{e(cfg["titulo"])}</strong></p>
      <p>Una sonda acústica escucha afuera; <a href="https://birdnet.cornell.edu/">BirdNET</a> (Cornell Lab of
        Ornithology y Universidad Tecnológica de Chemnitz) identifica los cantos y este diario se escribe solo.
        Las identificaciones automáticas pueden equivocarse.</p>
    </div>
    <nav class="pie-nav" aria-label="Secciones">{nav_pie}</nav>
  </div>
  <div class="pie-legal">
    <p>© {anios} {e(cfg.get("autor", "Selvin Mejía"))}. Todos los derechos reservados.</p>
    <p>Fotos y cantos de referencia: sus autores en iNaturalist, con licencias Creative Commons ·
      Mapa: © colaboradores de OpenStreetMap</p>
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
                f'<li><time>{hora(x["primera"])}</time> {e(x["nombre"])} <i>{e(x["cientifico"])}</i> · '
                f'{round(x["conf_max"] * 100)}%</li>' for x in dia["posibles"])
            posibles = (f'<details class="posibles"><summary>Quizá también: {len(dia["posibles"])} '
                        f'{"especie" if len(dia["posibles"]) == 1 else "especies"} con una sola detección dudosa'
                        f'</summary><ul>{items}</ul></details>')
        nav = '<nav class="dias">'
        nav += (f'<a href="/dia/{anterior["fecha"]}/" rel="prev">← {fecha_corta(anterior["d"])}</a>'
                if anterior else "<span></span>")
        nav += (f'<a href="/dia/{siguiente["fecha"]}/" rel="next">{fecha_corta(siguiente["d"])} →</a>'
                if siguiente else "<span></span>")
        nav += "</nav>"
        bloque_grafica = ""
        if dia["detecciones"]:
            pico = max(range(24), key=lambda h: dia["por_hora"][h])
            bloque_grafica = (f'<section class="panel"><h2>Actividad por hora</h2>'
                              f'<p class="nota">Detecciones de las especies confirmadas. La hora más movida fue '
                              f'de {pico}:00 a {pico + 1}:00.</p>{grafica_horas(dia)}</section>')
        lista = (f'<section><h2>En orden de aparición</h2><ol class="aves">{tarjetas}</ol>{posibles}</section>'
                 if conf else posibles)
        if any(x["por_lugar"] for x in conf):
            lista = self.bloque_mapa("Dónde se escuchó", fecha=dia["fecha"], alto=300, selector=False) + lista
        portada = ""
        if conf and conf[0].get("foto"):
            p = conf[0]
            f_ = p["foto"]
            fondo = (f'background-color:{f_["color"]};' if f_.get("color") else "") + (
                f'background-image:url({f_["lqip"]});' if f_.get("lqip") else "")
            portada = (f'<figure class="portada"><div class="portada-marco" style="{fondo}">'
                       f'<img src="/{e(f_["archivo"])}" alt="Foto: {e(p["nombre"])}" class="aparece" '
                       f'fetchpriority="high" decoding="async" onload="this.classList.add(\'lista\')" '
                       f'width="{f_["ancho"]}" height="{f_["alto"]}"></div>'
                       f'<figcaption><strong>La primera del día:</strong> {e(p["nombre"])}, <i>{e(p["cientifico"])}</i>, '
                       f'a las {hora(p["primera"])}. {credito(p["foto"])}</figcaption></figure>')
        barra = ""
        if dia["fecha"] == self.est.ahora.date().isoformat() or dia is self.est.dias[-1]:
            barra = self.barra_actualizar(dia["en_curso"])
        return f'''<article class="entrada">
  <p class="fecha"><a href="/dia/{dia["fecha"]}/">{fecha_larga(dia["d"])}</a></p>
  {barra}
  <h1 class="lead">{e(lead)}</h1>
  {"".join(f"<p class='relato'>{e(r)}</p>" for r in resto)}
  {portada}
  {cifras([("Especies", str(len(conf))), ("Detecciones", miles(dia["detecciones"])),
           ("Grabación", duracion(dia["segundos"])),
           ("Especies en la estación", f'{dia["acumuladas"]}')])}
  {bloque_grafica}
  {lista}
  {nav}
</article>'''

    # ------------------------------------------------------------------ resto

    def barra_actualizar(self, en_curso: bool = False) -> str:
        """Botón "Escuchar lo de hoy ahora" (ver app.js y /api/actualizar del Worker)."""
        curso = ('<span class="sello">En curso</span> El diario se completa solo esta noche. ' if en_curso else "")
        return (f'<div class="actualizar" data-generado="{self.generado}">'
                f'<p class="act-texto">{curso}<span class="act-hora">Actualizado: '
                f'{hora(self.est.ahora.hour * 3600 + self.est.ahora.minute * 60)}</span></p>'
                f'<button type="button" class="act-boton">Escuchar lo de hoy ahora</button>'
                f'<form class="act-clave" hidden><input type="password" autocomplete="current-password" '
                f'placeholder="Clave del botón" aria-label="Clave del botón" required>'
                f'<button type="submit">Guardar</button></form>'
                f'<p class="act-mensaje" role="status" aria-live="polite"></p></div>')

    def cuerpo_vacio(self) -> str:
        return f'''<article class="entrada">
  <p class="fecha">Muy pronto</p>
  {self.barra_actualizar()}
  <h1 class="lead">La estación todavía no ha escuchado nada.</h1>
  <p class="relato">La sonda graba desde temprano y, cada noche, BirdNET revisa el audio del día.
  La primera entrada de este diario aparece esa noche, o antes si alguien toca «Escuchar lo de hoy ahora».</p>
  <p class="relato"><a href="/acerca/">Cómo funciona →</a></p>
</article>'''

    def cuerpo_archivo(self) -> str:
        if not self.est.dias:
            return '<h1 class="titulo">Archivo</h1><p class="relato">Todavía no hay días en el diario.</p>'
        meses: dict[tuple[int, int], list[dict]] = {}
        for d in reversed(self.est.dias):
            meses.setdefault((d["d"].year, d["d"].month), []).append(d)
        partes = ['<h1 class="titulo">Archivo</h1>',
                  f'<p class="relato">{len(self.est.dias)} días escuchados desde el '
                  f'{fecha_corta(self.est.dias[0]["d"], True)}.</p>']
        for (a, m), dias in meses.items():
            filas = []
            for d in dias:
                c = d["confirmadas"]
                primera = (f'primera: {e(en_frase(c[0]["nombre"]))} a las {hora(c[0]["primera"])}' if c else "sin especies confirmadas")
                nuevas = f' · <span class="sello">{len(d["nuevas"])} {"nueva" if len(d["nuevas"]) == 1 else "nuevas"}</span>' if d["nuevas"] and d is not self.est.dias[0] else ""
                mini = miniatura(c[0], "a-foto") if c else '<span class="a-foto sin-foto"></span>'
                filas.append(f'<li><a href="/dia/{d["fecha"]}/"><span class="a-fecha">{DIAS_SEMANA[d["d"].weekday()][:3]} {d["d"].day}</span>{mini}'
                             f'<span class="a-n">{len(c)}</span><span class="a-txt">{primera}{nuevas}</span></a></li>')
            partes.append(f'<section><h2>{MESES[m - 1].capitalize()} {a}</h2><ul class="archivo">{"".join(filas)}</ul></section>')
        return "".join(partes)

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
        partes = [f'<h1 class="titulo">Especies</h1>',
                  f'<p class="lead lead-chico">{n} {"especie" if n == 1 else "especies"} de las más de {total} '
                  f'que tiene Guatemala.</p>',
                  f'<div class="medidor" role="img" aria-label="{n} de {total}"><span style="width:{min(100, pct):.2f}%"></span></div>',
                  '<div class="orden" role="group" aria-label="Ordenar">'
                  '<span class="orden-txt">Ordenar:</span>'
                  '<button type="button" data-orden="recientes" aria-pressed="true">Recientes</button>'
                  '<button type="button" data-orden="primeras" aria-pressed="false">Primeras</button>'
                  '<button type="button" data-orden="mas" aria-pressed="false">Más escuchadas</button>'
                  '<button type="button" data-orden="nombre" aria-pressed="false">A–Z</button></div>',
                  '<p class="nota orden-nota">La que se escuchó más recientemente va primero.</p>']
        if not vida:
            partes.append('<p class="relato">Todavía ninguna.</p>')
        items = []
        for v in vida:
            i = descubrimiento[v["cientifico"]]
            d0 = date.fromisoformat(v["primera_fecha"])
            oficial = "" if v["oficial"] == v["nombre"] else f'{e(v["oficial"])} · '
            ultima = (f'Última vez: <a href="/dia/{v["ultima_fecha"]}/#{v["slug"]}">{cuando(v["ultima_fecha"])}</a>, '
                      f'a las {hora(v["ultima_hora"])} · ')
            items.append(f'''<li class="ave ave-vida" id="{v["slug"]}" data-ultima="{v["ultima_fecha"]}T{int(v["ultima_hora"]):05d}"
    data-primera="{v["primera_fecha"]}T{int(v["primera_hora"]):05d}" data-n="{v["detecciones"]}" data-nombre="{e(v["nombre"])}">
  <span class="ave-num" title="La {i}.ª especie que escuchó la estación"><small>n.º</small>{i}</span>
  <div class="ave-cuerpo">
    <div class="ave-cabeza">
      {miniatura(v)}
      <div>
        <h3>{e(v["nombre"])}</h3>
        <p class="ave-sub">{oficial}<i>{e(v["cientifico"])}</i></p>
      </div>
    </div>
    <p class="ave-datos">{ultima}Primera vez: <a href="/dia/{v["primera_fecha"]}/#{v["slug"]}">{fecha_corta(d0, True)}</a>, a las {hora(v["primera_hora"])} ·
      {v["dias"]} {"día" if v["dias"] == 1 else "días"} · {miles(v["detecciones"])} {"detección" if v["detecciones"] == 1 else "detecciones"}</p>
    {botones_escuchar(v, v["mejor"], "Escuchar la mejor grabación")}
    {reproductor(v["mejor"], v["nombre"], "Mejor grabación: " + fecha_corta(date.fromisoformat(v["mejor_fecha"]))) if v["mejor"] else ""}
    {creditos(v)}
    {f'<p class="ave-datos"><a href="/mapa/?especie={v["slug"]}">Ver dónde se escuchó →</a></p>' if v["slug"] in self.slugs_mapa else ""}
  </div>
</li>''')
        partes.append(f'<ol class="aves">{"".join(items)}</ol>')
        return "".join(partes)

    def cuerpo_mapa(self) -> str:
        n = len(self.mapa["lugares"])
        aviso = ("" if n else '<p class="relato">Todavía no hay ubicaciones. La sonda las manda cuando Termux:API tiene '
                 'permiso de ubicación «todo el tiempo»; aparecen aquí después del siguiente procesamiento.</p>')
        return f'''<article class="texto mapa-pagina">
<h1 class="titulo">Mapa</h1>
<p class="relato">Dónde ha escuchado la sonda cada especie. Para no revelar dónde vive la sonda, cada punto es una
  zona aproximada de unos {round(self.mapa["precision_m"] / 1000, 1):g} km, no el lugar exacto.</p>
{aviso}
{self.bloque_mapa("Zonas con aves", alto=480)}
</article>'''

    def cuerpo_sonda(self) -> str:
        cfg = self.cfg
        tarjetas = [
            ("almacenamiento", "Almacenamiento"), ("memoria", "Memoria"), ("cpu", "CPU"),
            ("temperatura", "Temperatura"), ("bateria", "Batería"), ("conexion", "Conexión"),
            ("ubicacion", "Ubicación"), ("datos", "Datos de hoy"), ("microfono", "Micrófono"),
            ("cola", "Cola de subida"), ("hoy", "Audio de hoy"), ("estabilidad", "Estabilidad"),
        ]
        celdas = "".join(
            f'<div class="tarjeta" data-k="{k}"><p class="t-nombre">{e(nombre)}</p><p class="t-valor">—</p>'
            f'<div class="t-medidor" hidden><span></span></div>'
            + ('<div class="t-escala" hidden><span class="z-ok"></span><span class="z-tibia"></span>'
               '<span class="z-caliente"></span><i></i></div><div class="t-escala-eje" hidden>'
               '<span>15°</span><span>35°</span><span>42°</span><span>55°</span></div>' if k == "temperatura" else "")
            + ('<div class="t-senal" hidden><span></span><span></span><span></span><span></span></div>'
               '<div class="t-senal-eje" hidden><span>débil</span><span>aceptable</span><span>buena</span>'
               '<span>excelente</span></div>' if k == "conexion" else "")
            + ('<div class="t-horas" hidden></div><div class="t-horas-eje" hidden></div>' if k == "hoy" else "")
            + '<p class="t-detalle"></p></div>'
            for k, nombre in tarjetas)
        return f'''<article class="texto sonda-pagina">
<h1 class="titulo">Sonda</h1>
<p class="relato">La sonda es el Android que escucha afuera. Cada 10 minutos reporta cómo está; esta página se
  actualiza sola cada 30 segundos.</p>
<div class="sonda" data-inicio="{e(cfg["horario"]["inicio"])}" data-fin="{e(cfg["horario"]["fin"])}">
  <section class="sonda-estado">
    <span class="punto"></span>
    <div><p class="s-titulo">Consultando la sonda…</p><p class="s-detalle"></p></div>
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
        minima, sola = round(cfg["confianza_minima"] * 100), round(cfg["confianza_sola"] * 100)
        n_dias, n_esp = len(self.est.dias), len(self.est.vida)

        def paso(n: int, icono: str, titulo: str, texto: str) -> str:
            return (f'<li class="flujo-paso"><span class="flujo-icono">{icono}</span>'
                    f'<span class="flujo-n">{n:02d}</span><h3>{titulo}</h3><p>{texto}</p></li>')

        def garantia(icono: str, titulo: str, texto: str) -> str:
            return f'<div class="garantia"><span class="g-icono">{icono}</span><h3>{titulo}</h3><p>{texto}</p></div>'

        def criterio(cifra: str, texto: str) -> str:
            return f'<div class="criterio"><span class="c-cifra">{cifra}</span><p>{texto}</p></div>'

        flujo = "".join([
            paso(1, ICONOS["mic"], "Escuchar",
                 f"La sonda graba de {hhmm(ini)} a {hhmm(fin)} y corta el audio en bloques de {bloque_min} minutos."),
            paso(2, ICONOS["nube"], "Guardar",
                 "Cada bloque sube a Cloudflare con la hora y el lugar donde se grabó. Sin internet, espera en la sonda."),
            paso(3, ICONOS["onda"], "Identificar",
                 "Cada noche, o al pedirlo, BirdNET revisa el audio en ventanas de tres segundos."),
            paso(4, ICONOS["libro"], "Publicar",
                 "Se escribe el diario con fotos, cantos, gráficas y el mapa, y se publica aquí."),
        ])
        ficha = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in [
            ("Equipo", "Teléfono Android con IP Webcam (micrófono) y Termux (grabación y envío)"),
            ("Audio", f'44.1 kHz mono, guardado en Opus a {e(str(tel.get("bitrate", "96k")).rstrip("kK"))} kbps; '
                      '64 kbps con datos móviles'),
            ("Horario", f"De {hhmm(ini)} a {hhmm(fin)}, todos los días, en bloques de {bloque_min} minutos"),
            ("Conexión", f"Wi-Fi o datos móviles; sin señal guarda hasta {cola_gb} GB y los sube después"),
            ("Ubicación", "GPS en cada bloque de audio, para el filtro geográfico y el mapa"),
            ("Salud", 'Reporta memoria, batería, temperatura y señal cada 10 minutos en <a href="/sonda/">Sonda</a>'),
            ("Mantenimiento", "Se actualiza sola: revisa ajustes y versiones nuevas cada 15 minutos"),
        ])
        criterios = "".join([
            criterio("3 s", "BirdNET escucha el audio en ventanas de tres segundos y da, para cada una, la especie más "
                            "probable y qué tan seguro está."),
            criterio(ICONOS["mapa"], "Solo considera las especies que su modelo geográfico espera en el lugar donde "
                                     "estaba la sonda, en esa semana del año."),
            criterio(f"{minima}%", f"Una especie entra al diario con dos detecciones de {minima}% de confianza o más, "
                                   f"o con una sola de {sola}% o más. Las demás quedan en «Quizá también»."),
            criterio("6 s", "Del mejor canto de cada especie se guarda un clip de seis segundos con su espectrograma: "
                            "es lo que suena en «Escuchar la grabación de hoy»."),
        ])
        privacidad = "".join([
            garantia(ICONOS["papelera"], "El audio no se guarda",
                     "La grabación completa se borra apenas se procesa. Solo quedan clips de seis segundos con cantos."),
            garantia(ICONOS["voz"], "Las voces se descartan",
                     "BirdNET también reconoce voces humanas: un clip donde se oiga a una persona nunca se publica."),
            garantia(ICONOS["pin"], f"Zonas de ~{km:g} km",
                     "El mapa público agrupa los lugares en cuadros aproximados; el punto exacto no se publica."),
            garantia(ICONOS["candado"], "Acceso con llave",
                     "Solo la sonda puede subir audio, y solo con clave se puede pedir un procesamiento."),
        ])
        creditos = "".join(f"<li><strong>{a}</strong> · {b}</li>" for a, b in [
            ('<a href="https://birdnet.cornell.edu/">BirdNET</a>',
             "modelo de identificación v2.4 del Centro K. Lisa Yang de Bioacústica del Cornell Lab of Ornithology "
             "y la Universidad Tecnológica de Chemnitz."),
            ('<a href="https://www.inaturalist.org/">iNaturalist</a>',
             "fotos y cantos de referencia compartidos por su comunidad con licencias Creative Commons; cada uno "
             "lleva su autor y enlace al original."),
            ('<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
             'datos del mapa, © sus colaboradores (ODbL), dibujado con <a href="https://leafletjs.com/">Leaflet</a>.'),
            ("Cloudflare y GitHub", "Workers y R2 guardan el audio y sirven el sitio; GitHub Actions lo procesa."),
        ])
        autor = e(cfg.get("autor", "Selvin Mejía"))
        return f'''<article class="acerca">
<header class="acerca-cabeza">
  <p class="antetitulo">Cómo funciona</p>
  <h1 class="titulo-grande">Un micrófono afuera, una red neuronal y un diario que se escribe solo</h1>
  <p class="relato">Una sonda acústica escucha todos los días en {e(cfg["lugar"])}. Cada canto que reconoce queda
    registrado con su hora, su lugar y, cuando se puede, la foto del ave.</p>
</header>
{cifras([("Horas de escucha al día", str(horas)), ("Especies que reconoce BirdNET", "6.522"),
         ("Días en el diario", miles(n_dias)), ("Especies registradas", miles(n_esp))])}

<section>
  <h2>El recorrido de un canto</h2>
  <ol class="flujo">{flujo}</ol>
</section>

<section class="dos-columnas">
  <div>
    <h2>La sonda</h2>
    <p>No hace falta ninguna computadora encendida: un teléfono Android conectado a la corriente graba, sube el
      audio y se vigila a sí mismo. Puede viajar; si cambia de lugar, cada detección conserva dónde se escuchó.</p>
  </div>
  <dl class="ficha">{ficha}</dl>
</section>

<section>
  <h2>Cómo decide qué ave es</h2>
  <div class="criterios">{criterios}</div>
  <p class="nota-pie">Los nombres usan el nombre local cuando lo hay (cenzontle, zanate, cristofué…); si no, el de
    iNaturalist en español o el de BirdNET. El nombre científico siempre acompaña.</p>
</section>

<section>
  <h2>Privacidad</h2>
  <div class="garantias">{privacidad}</div>
</section>

<section>
  <h2>Créditos</h2>
  <ul class="creditos-lista">{creditos}</ul>
</section>

<aside class="advertencia">
  <strong>Una advertencia honesta.</strong> Es una identificación automática hecha con el micrófono de un teléfono:
  puede confundir especies o perder cantos lejanos. Úsalo como curiosidad y punto de partida, no como registro científico.
</aside>

<p class="firma">Un proyecto de <strong>{autor}</strong> · {e(cfg["lugar"])}</p>
</article>'''

    # ------------------------------------------------------------------ todo

    def generar(self):
        est = self.est
        if self.salida.exists():
            for hijo in self.salida.iterdir():
                if hijo.name == "clips":
                    continue  # clips locales de prueba
                shutil.rmtree(hijo) if hijo.is_dir() else hijo.unlink()
        self.salida.mkdir(parents=True, exist_ok=True)
        estaticos = Path(__file__).resolve().parent / "estatico"
        self.version = str(int(max(p.stat().st_mtime for p in estaticos.iterdir())))
        self.generado = self.est.ahora.isoformat(timespec="seconds")
        for p in estaticos.iterdir():
            if p.is_file():
                shutil.copyfile(p, self.salida / p.name)
        self.mapa = self.datos_mapa()
        self.slugs_mapa = {x["slug"] for x in self.mapa["especies"]}
        self.escribir("datos/mapa.json", json.dumps(self.mapa, ensure_ascii=False))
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

        dias = est.dias
        for i, dia in enumerate(dias):
            ant = dias[i - 1] if i else None
            sig = dias[i + 1] if i + 1 < len(dias) else None
            lead, _ = est.relato(dia)
            titulo = f'{fecha_corta(dia["d"], True).capitalize()} · {self.cfg["titulo"]}'
            self.escribir(f'dia/{dia["fecha"]}/index.html',
                          self.pagina(titulo, self.cuerpo_dia(dia, ant, sig), lead, f'/dia/{dia["fecha"]}/',
                                      imagen=self.imagen(dia)))
        if dias:
            ult = dias[-1]
            lead, _ = est.relato(ult)
            inicio = self.pagina(f'{self.cfg["titulo"]} · {self.cfg["lugar"]}',
                                 self.cuerpo_dia(ult, dias[-2] if len(dias) > 1 else None, None), lead, "/", "hoy",
                                 imagen=self.imagen(ult))
        else:
            inicio = self.pagina(f'{self.cfg["titulo"]} · {self.cfg["lugar"]}', self.cuerpo_vacio(), "", "/", "hoy")
        self.escribir("index.html", inicio)
        self.escribir("archivo/index.html", self.pagina(f'Archivo · {self.cfg["titulo"]}', self.cuerpo_archivo(),
                                                        ruta="/archivo/", activa="archivo"))
        self.escribir("especies/index.html", self.pagina(f'Especies · {self.cfg["titulo"]}', self.cuerpo_especies(),
                                                         f"{len(est.vida)} especies escuchadas en {self.cfg['lugar']}.",
                                                         "/especies/", "especies"))
        self.escribir("acerca/index.html", self.pagina(f'Cómo funciona · {self.cfg["titulo"]}', self.cuerpo_acerca(),
                                                       ruta="/acerca/", activa="acerca"))
        self.escribir("mapa/index.html", self.pagina(f'Mapa · {self.cfg["titulo"]}', self.cuerpo_mapa(),
                                                     "Dónde ha escuchado la sonda cada especie.", "/mapa/", "mapa"))
        self.escribir("sonda/index.html", self.pagina(f'Sonda · {self.cfg["titulo"]}', self.cuerpo_sonda(),
                                                      "Salud de la sonda acústica: memoria, CPU, almacenamiento, "
                                                      "temperatura, Wi-Fi y micrófono.", "/sonda/", "sonda"))
        self.escribir("404.html", self.pagina(f'No encontrado · {self.cfg["titulo"]}',
                                              '<h1 class="titulo">Aquí no canta nadie.</h1><p class="relato">'
                                              'Esa página no existe. <a href="/">Volver al diario →</a></p>'))
        self.escribir("feed.xml", self.feed())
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
        opciones = '<option value="">Todas las especies</option>' + "".join(
            f'<option value="{e(x["slug"])}">{e(x["nombre"])}</option>' for x in self.mapa["especies"])
        filtro = (f'<label class="mapa-filtro">Especie <select>{opciones}</select></label>' if selector else "")
        return (f'<section class="mapa" data-fecha="{e(fecha)}"><div class="mapa-cabeza"><h2>{e(titulo)}</h2>{filtro}</div>'
                f'<div class="mapa-lienzo" style="height:{alto}px"></div>'
                f'<p class="nota mapa-resumen"></p></section>')

    @staticmethod
    def imagen(dia: dict) -> str | None:
        conf = dia["confirmadas"]
        return conf[0]["foto"]["archivo"] if conf and conf[0].get("foto") else None

    def feed(self) -> str:
        cfg = self.cfg
        base = cfg["sitio_url"].rstrip("/")
        items = []
        # solo días terminados: un lector de RSS no vuelve a leer una entrada que ya bajó
        for d in [x for x in reversed(self.est.dias) if not x["en_curso"]][:30]:
            lead, resto = self.est.relato(d)
            fecha = datetime(d["d"].year, d["d"].month, d["d"].day, 21, 0, tzinfo=self.est.tz)
            n = len(d["confirmadas"])
            items.append(f'''<item><title>{e(fecha_corta(d["d"], True).capitalize())}: {n} {"especie" if n == 1 else "especies"}</title>
<link>{base}/dia/{d["fecha"]}/</link><guid>{base}/dia/{d["fecha"]}/</guid>
<pubDate>{format_datetime(fecha)}</pubDate><description>{e(" ".join([lead] + resto))}</description></item>''')
        return f'''<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{e(cfg["titulo"])} · {e(cfg["lugar"])}</title><link>{base}/</link>
<atom:link href="{base}/feed.xml" rel="self" type="application/rss+xml"/>
<description>Lo que escucha una estación de aves en {e(cfg["lugar"])}.</description><language>es</language>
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
    est = Estacion(cfg, locales, args.datos, fotos, sonidos=sonidos)
    Sitio(est, args.salida, args.datos.parent / "fotos").generar()
    print(f"Sitio generado en {args.salida} ({len(est.dias)} días, {len(est.vida)} especies)")


if __name__ == "__main__":
    main()
