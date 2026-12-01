"""Exportación de resultados: tablas a Excel y todo junto en un ZIP."""

from __future__ import annotations

import io
import re
import zipfile

import pandas as pd


def safe_name(text: str, max_len: int = 60) -> str:
    """Nombre de fichero seguro en Windows/Mac."""
    text = re.sub(r"[^\w\-]+", "_", str(text), flags=re.UNICODE).strip("_")
    return text[:max_len] or "sin_nombre"


def tables_to_excel(tables: dict[str, pd.DataFrame]) -> bytes:
    """Un Excel con una hoja por tabla (nombres de hoja de máx. 31 caracteres)."""
    buf = io.BytesIO()
    used: set[str] = set()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, table in tables.items():
            sheet = re.sub(r"[\[\]\*\?/\\:]", "_", name)[:31] or "hoja"
            base, k = sheet, 2
            while sheet in used:
                suffix = f"_{k}"
                sheet = base[: 31 - len(suffix)] + suffix
                k += 1
            used.add(sheet)
            table.to_excel(writer, sheet_name=sheet, index=False)
            ws = writer.sheets[sheet]
            for col_cells in ws.columns:  # ancho de columna aproximado
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col_cells)
                ws.column_dimensions[col_cells[0].column_letter].width = min(max(10, width + 2), 60)
    return buf.getvalue()


def build_zip(files: dict[str, bytes]) -> bytes:
    """{ruta_dentro_del_zip: contenido} -> bytes de un ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()
