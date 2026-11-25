#!/usr/bin/env python3
"""Lo que la ficha de cada especie cuenta además de lo que oyó la estación (data/info.json):

  - una descripción corta (el primer párrafo de Wikipedia en español y en inglés, con su crédito: CC BY-SA 4.0),
  - en qué países del mundo hay registros (GBIF: millones de observaciones de museos, eBird, iNaturalist…),
  - datos curiosos: su familia y su orden, su estado de conservación (UICN, vía iNaturalist) y cuántas veces la
    han observado en iNaturalist.

Lo llama fotos.py al final de cada corrida (también se puede correr solo). Busca solo las especies que todavía no
tienen ficha y renueva las de más de 90 días, unas cuantas por corrida; si una fuente no responde, se intenta la
siguiente vez y el sitio simplemente no muestra esa parte.

Uso:  python analisis/info.py                  (todas las del diario que falten)
      python analisis/info.py "Dives dives"     (esas especies, aunque ya estén)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DIAS = RAIZ / "data" / "dias"
INDICE = RAIZ / "data" / "info.json"
FOTOS = RAIZ / "data" / "fotos.json"
INAT = os.environ.get("INAT_API", "https://api.inaturalist.org/v1")
GBIF = os.environ.get("GBIF_API", "https://api.gbif.org/v1")
WIKI = os.environ.get("WIKI_API", "https://{idioma}.wikipedia.org/api/rest_v1")
AGENTE = "estacion-aves/1.0 (Diario de Aves; https://aves.selvinmejia.com)"
POR_CORRIDA = 40      # especies por corrida (la primera vez son muchas; después, solo las nuevas)
RENOVAR_DIAS = 90     # cada cuánto se vuelven a pedir (los conteos de GBIF e iNaturalist crecen)
MAX_TEXTO = 480       # la descripción: hasta aquí, cortada en un punto
# Estados de la Lista Roja de la UICN, como los nombra la propia UICN
UICN = {"LC": ("Preocupación menor", "Least Concern"), "NT": ("Casi amenazada", "Near Threatened"),
        "VU": ("Vulnerable", "Vulnerable"), "EN": ("En peligro", "Endangered"),
        "CR": ("En peligro crítico", "Critically Endangered"), "EW": ("Extinta en estado silvestre", "Extinct in the Wild"),
        "EX": ("Extinta", "Extinct"), "DD": ("Datos insuficientes", "Data Deficient")}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def pedir(url: str, intentos: int = 3):
    """JSON de una API; None si no existe (404). Otros errores, tras reintentar, se propagan."""
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read(5 * 1024 * 1024))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == intentos - 1:
                raise
        except Exception:
            if i == intentos - 1:
                raise
        time.sleep(2 + 3 * i)
    return None


def parentesis(texto: str) -> str:
    """Wikipedia a veces deja paréntesis sin cerrar al resumir ("tordo cantor (en México y Costa Rica, cacique
    piquinegro (en Nicaragua, mirlo melódico…"): esos se quitan hasta la coma siguiente; los que cierran se quedan."""
    salida, i = "", 0
    while i < len(texto):
        c = texto[i]
        if c == "(":
            cierre, otro = texto.find(")", i + 1), texto.find("(", i + 1)
            if cierre == -1 or (otro != -1 and otro < cierre):
                coma = texto.find(",", i)
                fin = min(x for x in (coma, otro, len(texto)) if x != -1)
                salida = salida.rstrip()
                i = fin
                continue
        salida += c
        i += 1
    return re.sub(r"\s+([,.;:])", r"\1", salida)


def recortar(texto: str, maximo: int = MAX_TEXTO) -> str:
    """El primer párrafo, sin pasar de `maximo` caracteres y terminando en un punto."""
    texto = parentesis(re.sub(r"\s+", " ", (texto or "").split("\n")[0]).strip())
    if texto.endswith(("...", "…")):  # resúmenes ya cortados (iNaturalist): hasta la última oración completa
        fin = texto.rstrip(".…").rfind(". ")
        texto = texto[:fin + 1] if fin > 80 else texto
    if len(texto) <= maximo:
        return texto
    corte = texto[:maximo]
    fin = max(corte.rfind(". "), corte.rfind(".”"), corte.rfind(".)"))
    return corte[:fin + 1] if fin > 120 else corte.rsplit(" ", 1)[0] + "…"


def sin_html(texto: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", texto or ""))


def wikipedia(idioma: str, titulos: list[str]) -> dict | None:
    """El resumen del artículo (el primero de `titulos` que exista y no sea una página de desambiguación)."""
    base = WIKI.format(idioma=idioma)
    for titulo in dict.fromkeys(x for x in titulos if x):
        time.sleep(0.4)
        d = pedir(f"{base}/page/summary/{urllib.parse.quote(titulo.replace(' ', '_'))}")
        if d and d.get("type") == "standard" and d.get("extract"):
            return {"texto": recortar(d["extract"]), "titulo": d.get("title") or titulo,
                    "url": ((d.get("content_urls") or {}).get("desktop") or {}).get("page")
                    or f"https://{idioma}.wikipedia.org/wiki/{urllib.parse.quote(titulo.replace(' ', '_'))}"}
    return None


def gbif(cientifico: str, alternos: list[str]) -> dict | None:
    """Registros por país (código ISO de dos letras) de la especie en GBIF (primero con el nombre actual)."""
    for nombre in dict.fromkeys(alternos + [cientifico]):
        time.sleep(0.3)
        m = pedir(f"{GBIF}/species/match?" + urllib.parse.urlencode({"name": nombre, "kingdom": "Animalia", "class": "Aves"}))
        if not m or not m.get("usageKey") or m.get("matchType") == "NONE" or m.get("rank") not in ("SPECIES", "SUBSPECIES"):
            continue
        clave = m.get("acceptedUsageKey") or m["usageKey"]
        time.sleep(0.3)
        f = pedir(f"{GBIF}/occurrence/search?" + urllib.parse.urlencode(
            {"taxonKey": clave, "facet": "country", "facetLimit": 300, "limit": 0}))
        if not f:
            continue
        conteos = (f.get("facets") or [{}])[0].get("counts") or []
        paises = {c["name"]: c["count"] for c in conteos if re.fullmatch(r"[A-Z]{2}", c.get("name") or "")}
        return {"clave": clave, "total": f.get("count") or 0, "paises": paises}
    return None


def inaturalist(taxon_id: int) -> dict | None:
    """Familia, orden, estado de conservación (UICN) y observaciones, en español y en inglés."""
    salida = {}
    for idioma in ("es", "en"):
        time.sleep(1.1)  # iNaturalist pide ~1 consulta por segundo
        d = pedir(f"{INAT}/taxa/{taxon_id}?locale={idioma}")
        t = ((d or {}).get("results") or [None])[0]
        if not t:
            return None
        for rango in ("family", "order"):
            a = next((x for x in t.get("ancestors") or [] if x.get("rank") == rango), None)
            if a:
                g = salida.setdefault("familia" if rango == "family" else "orden", {"nombre": a["name"]})
                g[f"comun_{idioma}"] = a.get("preferred_common_name")
        salida["observaciones"] = t.get("observations_count")
        salida["nombre"] = t.get("name")  # el nombre actual (puede no ser el de BirdNET si la especie se dividió)
        if idioma == "es" and t.get("wikipedia_summary"):
            salida["resumen_es"] = recortar(sin_html(t["wikipedia_summary"]))
        estados = [t.get("conservation_status")] + [x for x in t.get("conservation_statuses") or []]
        uicn = next((x for x in estados if x and (x.get("authority") or "").lower().startswith("iucn")
                     and not x.get("place") and (x.get("status") or "").upper() in UICN), None)
        if uicn:
            salida["uicn"] = uicn["status"].upper()
    return salida


def especies_del_diario() -> list[str]:
    vistas = []
    for p in sorted(DIAS.glob("*.json")):
        for c in json.loads(p.read_text(encoding="utf-8")).get("especies", {}):
            if c not in vistas:
                vistas.append(c)
    return vistas


def actualizar(especies: list[str] | None = None, forzar: bool = False, limite: int = POR_CORRIDA) -> int:
    indice = json.loads(INDICE.read_text(encoding="utf-8")) if INDICE.is_file() else {}
    fotos = json.loads(FOTOS.read_text(encoding="utf-8")) if FOTOS.is_file() else {}
    hechas = 0
    for cientifico in especies or especies_del_diario():
        actual = indice.get(cientifico) or {}
        edad = (date.today() - date.fromisoformat(actual["actualizado"])).days if actual.get("actualizado") else None
        if not forzar and edad is not None and edad < RENOVAR_DIAS:
            continue
        if hechas >= limite:
            break
        hechas += 1
        foto = fotos.get(cientifico) or {}
        tid = foto.get("taxon_id")
        nuevo = {"actualizado": date.today().isoformat()}
        try:
            inat = inaturalist(tid) if tid else None
            if inat:
                nuevo.update({k: v for k, v in inat.items() if k not in ("resumen_es", "nombre")})
            # el taxón actual de iNaturalist puede tener otro nombre (especies divididas o renombradas)
            # y ese va primero: si BirdNET usa el nombre de antes de una división, el de iNaturalist (que fotos.py ya
            # eligió por las observaciones cerca de la estación) es la especie que de verdad vive aquí
            alternos = [inat["nombre"]] if inat and inat.get("nombre") and inat["nombre"] != cientifico else []
            wes = wikipedia("es", alternos + [cientifico])
            if not wes and inat and inat.get("resumen_es"):
                wes = {"texto": inat["resumen_es"], "titulo": cientifico,
                       "url": f"https://es.wikipedia.org/wiki/{cientifico.replace(' ', '_')}"}
            wen = wikipedia("en", alternos + [cientifico])
            nuevo["wiki"] = {k: v for k, v in (("es", wes), ("en", wen)) if v}
            g = gbif(cientifico, alternos)
            if g:
                nuevo["gbif"] = g
        except Exception as e:  # sin internet o una API caída: se queda lo que había y se intenta la próxima vez
            log(f"  ! no pude completar la ficha de {cientifico}: {e}")
            continue
        # lo que no se consiguió esta vez, pero sí antes, se conserva
        for k, v in actual.items():
            nuevo.setdefault(k, v)
        indice[cientifico] = nuevo
        partes = [x for x in ("wiki" if nuevo.get("wiki") else "", "gbif" if nuevo.get("gbif") else "",
                              "familia" if nuevo.get("familia") else "") if x]
        log(f"  ficha: {cientifico} ({', '.join(partes) or 'sin datos'})")
    INDICE.write_text(json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    log(f"Fichas actualizadas: {hechas} · total: {len(indice)}")
    return hechas


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("especies", nargs="*", help="nombres científicos (por defecto: las del diario que falten)")
    args = ap.parse_args(argv)
    actualizar(args.especies or None, forzar=bool(args.especies), limite=10_000 if args.especies else POR_CORRIDA)


if __name__ == "__main__":
    main()
