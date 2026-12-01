"""Genera examples/dss_ejemplo_bloques.xlsx: formato del laboratorio con DATOS INVENTADOS.

Imita la estructura de las hojas de seguimiento de DSS (una hoja por tratamiento, un bloque de
columnas por día, celdas combinadas, leyenda de colores para ratones muertos, fórmulas, notas y
tablas de medias debajo) para probar el lector de la app sin usar datos reales.
Uso:  python scripts/generar_ejemplo_bloques.py
"""

from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L

OUT = Path(__file__).resolve().parents[1] / "examples" / "dss_ejemplo_bloques.xlsx"
DEAD = PatternFill("solid", fgColor="FF7F7F7F")
SACRIFICED = PatternFill("solid", fgColor="FF9BC2E6")
HEAD = PatternFill("solid", fgColor="FFFFC000")


def weight_score(loss):
    return 0 if loss < 1 else 1 if loss < 5 else 2 if loss < 10 else 3 if loss < 20 else 4


def write_sheet(ws, rng, *, severity, empty_day=None, blank_score_day=None, dead=(), seed_shift=0):
    days = list(range(1, 9))
    # columnas: C nº ratón; Día 1 = D..H (Peso, Heces, Sangre, Pérdida, DAI); resto 6 columnas
    starts, col = {}, 4
    for d in days:
        starts[d] = col
        col += 5 if d == 1 else 6
    long_col = col
    ws.cell(4, starts[5], "Ultimo día DSS")
    ws.merge_cells(start_row=4, start_column=starts[5], end_row=4, end_column=starts[5] + 5)
    ws.cell(4, starts[6], "Agua normal por la mañana")
    for d in days:
        if d <= 2:  # rótulo desplazado y sin combinar (como en el Excel original)
            ws.cell(5, starts[d] + 2, f"Día {d}")
        else:
            ws.cell(5, starts[d], f"Día {d}" + ("\t\t" if d == 5 else ""))
            ws.merge_cells(start_row=5, start_column=starts[d], end_row=5, end_column=starts[d] + 5)
        heads = ["Peso", "Heces", "Sangre ", "Pérdida de peso", "DAI"] if d == 1 else \
            [" Peso " if d == 2 else "Peso", "Heces", "Sangre ", "Pérdida de peso", "Valoración pérdida de peso", "DAI"]
        for i, h in enumerate(heads):
            c = ws.cell(6, starts[d] + i, h)
            c.font = Font(bold=True)
            c.fill = HEAD
    ws.cell(6, long_col, "Longitud").font = Font(bold=True)

    row = 7
    for geno, effect in (("BAMBI-WT", 1.0), ("BAMBI-KO", 1.3)):
        ws.cell(row, 2, geno)
        ws.merge_cells(start_row=row, start_column=2, end_row=row + 7, end_column=2)
        ws.cell(row, 2).alignment = Alignment(vertical="center", textRotation=90)
        for n in range(1, 9):
            r = row + n - 1
            ws.cell(r, 3, n)
            if n == 8:  # hueco vacío: ratón no incluido
                continue
            w0 = round(rng.normal(25, 2), 1)
            loss_max = max(0, rng.normal(severity * effect, 3))
            dead_from = dict(dead).get((geno, n))
            last_alive = None
            for d in days:
                c0 = starts[d]
                if d == 1:
                    ws.cell(r, c0, w0)
                    ws.cell(r, c0 + 1, int(rng.random() < 0.2))
                    ws.cell(r, c0 + 2, 0)
                    ws.cell(r, c0 + 4, f"=({L(c0 + 1)}{r}+{L(c0 + 2)}{r}+{L(c0 + 3)}{r})/3")
                    continue
                ws.cell(r, c0 + 3, f"=(({L(4)}{r}-{L(c0)}{r})/{L(4)}{r})*100")
                ws.cell(r, c0 + 5, f"=({L(c0 + 1)}{r}+{L(c0 + 2)}{r}+{L(c0 + 4)}{r})/3")
                if d == empty_day:
                    continue
                if dead_from and d >= dead_from:  # muerto: se copian los valores y se colorea
                    for k, v in enumerate(last_alive):
                        if v is not None:
                            ws.cell(r, c0 + k, v)
                    for k in range(6):
                        ws.cell(r, c0 + k).fill = DEAD
                    continue
                frac = 0 if d < 4 else min(1, (d - 3) / 5)
                w = round(w0 * (1 - loss_max / 100 * frac) + rng.normal(0, 0.2), 1)
                heces = int(np.clip(round(4 * frac + rng.normal(0, 0.7)), 0, 4))
                sangre = int(np.clip(round(3.5 * frac * effect + rng.normal(0, 0.8) - 0.5), 0, 4))
                score = None if d == blank_score_day else weight_score((w0 - w) / w0 * 100)
                vals = [w, heces, sangre, None, score]
                for k, v in enumerate(vals):
                    if v is not None:
                        ws.cell(r, c0 + k, v)
                last_alive = vals
            if not dead_from:
                ws.cell(r, long_col, round(rng.normal(7.5 - severity * effect / 8, 0.4), 1))
        row += 8

    # Notas y tablas que la app debe IGNORAR
    ws.cell(row + 1, 8, "Bebido")
    ws.cell(row + 1, 9, "DSS")
    ws.cell(row + 1, 10, "40 mL")
    ws.cell(row + 2, 9, "VOR")
    ws.cell(row + 2, 10, "30 mL")
    ws.cell(row + 2, starts[6], "Muertos").fill = DEAD
    ws.cell(row + 3, starts[6], "Sacrificados").fill = SACRIFICED
    ws.cell(row + 2, starts[8], "DIA 1")
    ws.cell(row + 3, starts[8] - 1, "WT")
    ws.cell(row + 3, starts[8], "=AVERAGE(H7:H14)")
    ws.cell(row + 4, starts[8] - 1, "KO")
    ws.cell(row + 4, starts[8], "=AVERAGE(H15:H22)")


def main(seed: int = 7) -> Path:
    rng = np.random.default_rng(seed)
    wb = Workbook()
    ws = wb.active
    ws.title = "Control"
    write_sheet(ws, rng, severity=18, empty_day=4, dead=[(("BAMBI-KO", 3), 6), (("BAMBI-KO", 4), 7)])
    write_sheet(wb.create_sheet("Tratamiento X"), rng, severity=10, empty_day=4, blank_score_day=3)
    info = wb.create_sheet("LEEME")
    info["A1"] = "DATOS INVENTADOS (simulados) para probar la app. Mismo formato que las hojas del laboratorio."
    OUT.parent.mkdir(exist_ok=True)
    wb.save(OUT)
    return OUT


if __name__ == "__main__":
    print(f"Creado: {main()}")
