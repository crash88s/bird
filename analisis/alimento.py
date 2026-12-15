#!/usr/bin/env python3
"""Qué come cada especie (data/alimento.json), para la sección «Qué come» de su ficha, y otros datos de su vida:
dónde busca la comida, si es nocturna y cuánto pesa.

Fuente: EltonTraits 1.0 (Wilman y colaboradores, 2014, Ecology 95:2027; dominio público, CC0). Para cada una de las
~10 000 aves del mundo da el porcentaje de su dieta en diez categorías: invertebrados, vertebrados de sangre caliente,
reptiles y anfibios, peces, otros vertebrados, carroña, frutas, néctar, semillas y otras partes de plantas; también
en qué parte del paisaje busca la comida (bajo el agua, sobre el agua, suelo, sotobosque, media altura, copa, aire),
si es nocturna y su peso promedio en gramos.

Se corre a mano solo si cambia la tabla (no cambia: es una publicación cerrada). Guarda todas las especies, así que
las que la estación escuche en el futuro ya están; los nombres que BirdNET usa y que EltonTraits tenía con otro
nombre científico (cambios de taxonomía) van en SINONIMOS, y sitio.py los busca ahí.

Uso:  curl -o /tmp/BirdFuncDat.txt https://esapubs.org/archive/ecol/E095/178/BirdFuncDat.txt
      python analisis/alimento.py /tmp/BirdFuncDat.txt
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "data" / "alimento.json"
COLUMNAS = ["Diet-Inv", "Diet-Vend", "Diet-Vect", "Diet-Vfish", "Diet-Vunk", "Diet-Scav", "Diet-Fruit", "Diet-Nect",
            "Diet-Seed", "Diet-PlantO",
            "ForStrat-watbelowsurf", "ForStrat-wataroundsurf", "ForStrat-ground", "ForStrat-understory",
            "ForStrat-midhigh", "ForStrat-canopy", "ForStrat-aerial", "Nocturnal"]
# nombre de BirdNET (eBird/Clements actual) → nombre en EltonTraits (taxonomía de BirdLife de 2010)
SINONIMOS = {
    "Cantorchilus modestus": "Thryothorus modestus",
    "Spinus psaltria": "Carduelis psaltria",
    "Setophaga petechia": "Dendroica petechia",
    "Setophaga coronata": "Dendroica coronata",
    "Setophaga dominica": "Dendroica dominica",
    "Setophaga magnolia": "Dendroica magnolia",
    "Setophaga townsendi": "Dendroica townsendi",
    "Hydroprogne caspia": "Sterna caspia",
    "Geothlypis tolmiei": "Oporornis tolmiei",
    "Saltator grandis": "Saltator coerulescens",
    "Oreothlypis superciliosa": "Parula superciliosa",
    "Parkesia motacilla": "Seiurus motacilla",
    "Parkesia noveboracensis": "Seiurus noveboracensis",
    "Buteo plagiatus": "Buteo nitidus",
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        sys.exit(__doc__)
    dietas = {}
    with open(argv[0], encoding="latin-1", newline="") as f:
        for fila in csv.DictReader(f, delimiter="\t"):
            nombre = (fila.get("Scientific") or "").strip()
            try:
                valores = [int(float(fila[c] or 0)) for c in COLUMNAS]
                peso = round(float(fila.get("BodyMass-Value") or 0), 1)
            except (KeyError, ValueError):
                continue
            if nombre and sum(valores[:10]) > 0:
                dietas[nombre] = valores + [int(peso) if peso >= 100 else peso]
    if len(dietas) < 9000:
        sys.exit(f"La tabla parece incompleta ({len(dietas)} especies); no se guardó nada.")
    datos = {"_fuente": "EltonTraits 1.0 (Wilman et al. 2014, Ecology 95:2027), CC0",
             "_columnas": ["inv", "vend", "vect", "vfish", "vunk", "scav", "fruit", "nect", "seed", "planto",
                           "agua_bajo", "agua_sobre", "suelo", "sotobosque", "media", "copa", "aire", "nocturna", "peso_g"],
             "_sinonimos": SINONIMOS, **dict(sorted(dietas.items()))}
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace('],"', '],\n"') + "\n",
                      encoding="utf-8")
    print(f"{len(dietas)} especies en {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
