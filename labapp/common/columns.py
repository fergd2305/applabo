"""Reconocimiento automático de columnas en los Excel.

Cada laboratorio nombra las columnas a su manera ("Ratón", "mouse_id", "ID"...).
Aquí normalizamos los nombres (minúsculas, sin tildes, sin unidades) y los
comparamos con una lista de sinónimos para proponer automáticamente qué
columna corresponde a cada variable. En la app el usuario siempre puede
corregir la propuesta.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping


def normalize(name: object) -> str:
    """'Longitud colon (cm)' -> 'longitud_colon'; 'Ratón' -> 'raton'."""
    text = str(name).strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)  # quita unidades: (g), [cm]
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def guess_columns(
    columns: Iterable[object],
    synonyms: Mapping[str, Iterable[str]],
) -> dict[str, str | None]:
    """Propone qué columna del Excel corresponde a cada variable.

    Devuelve {variable: nombre_de_columna_original o None}. Cada columna se
    asigna como mucho a una variable. Primero se buscan coincidencias exactas
    y después coincidencias parciales (p. ej. 'peso_g' contiene 'peso').
    """
    original = [str(c) for c in columns]
    norm = {c: normalize(c) for c in original}
    result: dict[str, str | None] = {key: None for key in synonyms}
    used: set[str] = set()

    # 1) coincidencia exacta
    for key, syns in synonyms.items():
        syns_norm = [normalize(s) for s in syns]
        for col in original:
            if col not in used and norm[col] in syns_norm:
                result[key] = col
                used.add(col)
                break

    # 2) coincidencia parcial (la columna empieza por / contiene el sinónimo)
    for key, syns in synonyms.items():
        if result[key] is not None:
            continue
        syns_norm = [normalize(s) for s in syns if len(normalize(s)) >= 3]
        for col in original:
            if col in used:
                continue
            tokens = norm[col].split("_")
            if any(s in tokens or norm[col].startswith(s) for s in syns_norm):
                result[key] = col
                used.add(col)
                break
    return result
