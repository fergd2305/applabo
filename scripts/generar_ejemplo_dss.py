"""Genera examples/dss_ejemplo.xlsx con DATOS INVENTADOS (simulados).

Sirve para probar la app y como plantilla del formato. No contiene datos reales.
Uso:  python scripts/generar_ejemplo_dss.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "examples" / "dss_ejemplo.xlsx"


def main(seed: int = 2026) -> Path:
    rng = np.random.default_rng(seed)
    days = list(range(0, 10))
    # (genotipo, tratamiento, n, pérdida máx. %, DAI máx., colon cm, histo) -> efectos INVENTADOS
    design = [
        ("WT", "Agua", 5, 0.0, 0.2, 8.6, 1),
        ("WT", "DSS 2.5%", 8, 13.0, 2.6, 6.4, 6),
        ("BAMBI-KO", "Agua", 5, 0.0, 0.2, 8.5, 1),
        ("BAMBI-KO", "DSS 2.5%", 8, 18.0, 3.2, 5.7, 8),
    ]
    time_rows, end_rows = [], []
    k = 1
    for geno, trt, n, loss, dai_max, colon, histo in design:
        for _ in range(n):
            mouse = f"EJ-{k:02d}"
            k += 1
            w0 = rng.normal(22, 1.5)
            mouse_loss = max(0, rng.normal(loss, 3)) if loss else 0
            last_day = days[-1]
            # Un ratón KO-DSS "llega a punto final humanitario" el día 8 (para ver datos ausentes)
            if geno == "BAMBI-KO" and trt.startswith("DSS") and k == 21:
                last_day = 7
            for d in days:
                if d > last_day:
                    break
                frac = 0 if d < 4 else min(1, (d - 3) / 5)  # la pérdida empieza ~día 4
                w = w0 * (1 - mouse_loss / 100 * frac) + rng.normal(0, 0.25)
                dai = np.clip(dai_max * frac + rng.normal(0, 0.3), 0, 4) if trt.startswith("DSS") else \
                    np.clip(rng.normal(0.1, 0.15), 0, 4)
                time_rows.append({"Ratón": mouse, "Genotipo": geno, "Tratamiento": trt, "Día": d,
                                  "Peso (g)": round(w, 2), "DAI": round(float(dai), 2)})
            if last_day == days[-1]:
                end_rows.append({"Ratón": mouse, "Genotipo": geno, "Tratamiento": trt,
                                 "Longitud colon (cm)": round(rng.normal(colon, 0.45), 1),
                                 "Score histológico": int(np.clip(round(rng.normal(histo, 1.5)), 0, 12)),
                                 "Peso bazo (mg)": round(rng.normal(80 if trt == "Agua" else 120, 12), 0)})
    info = pd.DataFrame({"LEEME": [
        "DATOS INVENTADOS (simulados) solo para probar la app. No son resultados reales.",
        "Hoja 'seguimiento': una fila por ratón y día (Ratón, Genotipo, Tratamiento, Día, Peso, DAI opcional).",
        "Hoja 'puntos_finales': una fila por ratón (longitud de colon, score histológico y otras medidas).",
        "Puedes añadir más columnas numéricas en 'puntos_finales' (p. ej. MPO, citoquinas): la app las detecta.",
    ]})
    OUT.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        pd.DataFrame(time_rows).to_excel(xw, sheet_name="seguimiento", index=False)
        pd.DataFrame(end_rows).to_excel(xw, sheet_name="puntos_finales", index=False)
        info.to_excel(xw, sheet_name="LEEME", index=False)
    return OUT


if __name__ == "__main__":
    print(f"Creado: {main()}")
