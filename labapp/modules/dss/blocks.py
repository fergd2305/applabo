"""Lectura de Excel de DSS en formato "bloques por día" (el formato habitual del laboratorio).

Estructura que se reconoce (las posiciones exactas pueden variar entre experimentos):

    fila de notas      ...            "Ultimo día DSS"   "Agua normal por la mañana"
    fila de días       |  Día 1  |  Día 2  |  ...  |  Día 8  |
    fila de variables  | Peso | Heces | Sangre | Pérdida de peso | Valoración pérdida de peso | DAI | ... | Longitud
    datos              BAMBI-WT (celdas combinadas) | nº ratón | valores...
                       BAMBI-KO                     | nº ratón | valores...

- Cada HOJA es un tratamiento (Control, Neo-Met...). Las hojas sin este formato se ignoran.
- Cada bloque de días empieza en una columna "Peso". El número de día se toma del rótulo
  "Día N" que haya encima del bloque (aunque esté en una celda combinada o desplazado).
- Las columnas que quedan a la derecha del último bloque ("Longitud", etc.) son puntos finales.
- Las celdas coloreadas con el color de una leyenda "Muertos" / "Sacrificados" se marcan con
  ese estado: por defecto sus valores NO se usan (suelen ser copias del último día vivo).
- Las filas sin número de ratón/genotipo (tablas de medias, volúmenes bebidos...) se ignoran.
- Se leen los valores; las fórmulas del Excel (pérdida de peso, DAI) se recalculan en la app.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from labapp.common.columns import guess_columns, normalize

# Variables que se repiten en cada día. El orden importa (se comprueba de arriba abajo).
DAY_VARS: list[tuple[str, callable]] = [
    ("valoracion", lambda n: n.startswith("valoracion") or n.startswith("score_peso")
     or ("puntuacion" in n and "peso" in n)),
    ("perdida", lambda n: n.startswith("perdida") or n.startswith("weight_loss") or n.startswith("loss")),
    ("peso", lambda n: n.startswith("peso") or n in {"weight", "body_weight", "bw"}),
    ("heces", lambda n: n.startswith("heces") or "consistencia" in n or n.startswith("stool") or "diarrea" in n),
    ("sangre", lambda n: n.startswith("sangr") or n.startswith("blood") or "hemorr" in n),
    ("dai", lambda n: n == "dai" or n.startswith("dai_")),
]

LEGEND_WORDS = {
    "muerto": "muerto", "muertos": "muerto", "muerta": "muerto", "muertas": "muerto", "dead": "muerto",
    "fallecido": "muerto", "fallecidos": "muerto",
    "sacrificado": "sacrificado", "sacrificados": "sacrificado", "sacrificada": "sacrificado",
    "eutanasiado": "sacrificado", "eutanasiados": "sacrificado", "sacrificed": "sacrificado",
    "excluido": "excluido", "excluidos": "excluido", "excluded": "excluido",
}

DAI_SCALE_TEXT = "0: < 1 %, 1: 1–5 %, 2: 5–10 %, 3: 10–20 %, 4: > 20 % de pérdida de peso"


def weight_loss_score(loss_pct: float) -> float:
    """Escala estándar de pérdida de peso del DAI (Cooper et al., 1993)."""
    if loss_pct is None or not np.isfinite(loss_pct):
        return np.nan
    if loss_pct < 1:
        return 0
    if loss_pct < 5:
        return 1
    if loss_pct < 10:
        return 2
    if loss_pct < 20:
        return 3
    return 4


def _plain(text: object) -> str:
    t = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(c for c in t if not unicodedata.combining(c)).strip()


DAY_RE = re.compile(r"^(?:dia|day|d)[\s_.:]*(-?\d+(?:[.,]\d+)?)\b")


def parse_day(text: object) -> float | None:
    """'Día 5\\t' -> 5 ; 'DIA -1' -> -1 ; 'D3' -> 3 ; 'Day 0' -> 0."""
    if text is None or isinstance(text, (int, float)):
        return None
    m = DAY_RE.match(_plain(text))
    return float(m.group(1).replace(",", ".")) if m else None


def _day_var(header: object) -> str | None:
    if header is None:
        return None
    n = normalize(header)
    if not n:
        return None
    for name, rule in DAY_VARS:
        if rule(n):
            return name
    return None


def _num(v):
    if v is None or isinstance(v, bool):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", ".").strip())
    except ValueError:
        return np.nan


def _color_key(cell) -> tuple | None:
    f = cell.fill
    if f is None or f.fill_type != "solid":
        return None
    c = f.fgColor
    if c is None:
        return None
    if c.type == "rgb":
        return None if c.rgb in (None, "00000000") else ("rgb", str(c.rgb)[-6:].upper())
    if c.type == "theme":
        return ("theme", c.theme, round(float(c.tint or 0), 2))
    if c.type == "indexed":
        return ("idx", c.indexed)
    return None


@dataclass
class SheetReport:
    hoja: str
    leida: bool
    motivo: str = ""
    genotipos: str = ""
    ratones: int = 0
    dias: str = ""
    variables: str = ""
    puntos_finales: str = ""
    huecos_vacios: int = 0


@dataclass
class BlockData:
    time: pd.DataFrame                       # una fila por ratón y día (con columna 'estado')
    endpoints: pd.DataFrame                  # una fila por ratón
    reports: list[SheetReport]
    legend: dict[tuple, str] = field(default_factory=dict)
    dss_last_day: float | None = None
    suspicious_days: list[tuple[str, float]] = field(default_factory=list)  # (hoja, día) copiados
    messages: list[str] = field(default_factory=list)
    scale_agreement: tuple[int, int] = (0, 0)  # (coincidencias, total) de la escala estándar

    @property
    def ok(self) -> bool:
        return not self.time.empty


class _Grid:
    """Valores de la hoja con las celdas combinadas 'rellenadas' con su valor superior izquierdo."""

    def __init__(self, ws):
        self.ws = ws
        self.max_row = ws.max_row
        self.max_col = ws.max_column
        self.values: dict[tuple[int, int], object] = {}
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None and not (isinstance(c.value, str) and not c.value.strip()):
                    self.values[(c.row, c.column)] = c.value
        for rng in ws.merged_cells.ranges:
            v = ws.cell(rng.min_row, rng.min_col).value
            if v is None:
                continue
            for r in range(rng.min_row, rng.max_row + 1):
                for col in range(rng.min_col, rng.max_col + 1):
                    self.values[(r, col)] = v

    def get(self, r, c):
        return self.values.get((r, c))

    def row(self, r):
        return {c: v for (rr, c), v in self.values.items() if rr == r}


def _find_legend(ws) -> dict[tuple, str]:
    legend = {}
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str):
                word = LEGEND_WORDS.get(normalize(c.value))
                key = _color_key(c)
                if word and key:
                    legend[key] = word
    return legend


def _parse_sheet(ws, legend: dict[tuple, str]) -> tuple[list[dict], list[dict], SheetReport, float | None]:
    name = ws.title
    g = _Grid(ws)
    rep = SheetReport(hoja=name, leida=False)

    # 1) Fila de variables: la primera con >= 2 columnas "Peso"
    sub_row, peso_cols = None, []
    for r in range(1, min(g.max_row, 60) + 1):
        cols = sorted(c for c, v in g.row(r).items() if isinstance(v, str) and _day_var(v) == "peso")
        if len(cols) >= 2:
            sub_row, peso_cols = r, cols
            break
    if sub_row is None:
        rep.motivo = "No se encontró una fila con varias columnas 'Peso' (no es una hoja de datos por días)."
        return [], [], rep, None

    # 2) Fila de días: la fila de encima con más rótulos "Día N"
    day_row, best = None, 0
    for r in range(max(1, sub_row - 4), sub_row):
        n = sum(parse_day(v) is not None for v in g.row(r).values())
        if n > best:
            day_row, best = r, n

    # 3) Bloques: cada uno empieza en una columna Peso
    blocks = []
    for i, start in enumerate(peso_cols):
        if i + 1 < len(peso_cols):
            end = peso_cols[i + 1] - 1
        else:  # último bloque: hasta la última columna con una variable diaria reconocida
            end = start
            while end + 1 <= g.max_col and _day_var(g.get(sub_row, end + 1)) not in (None, "peso"):
                end += 1
        cols = {}
        for c in range(start, end + 1):
            var = _day_var(g.get(sub_row, c))
            if var and var not in cols:
                cols[var] = c
        day = None
        if day_row:
            for c in range(start, end + 1):
                day = parse_day(g.get(day_row, c))
                if day is not None:
                    break
        blocks.append({"start": start, "end": end, "cols": cols, "day": day})

    # Días sin rótulo: se infieren a partir del anterior
    inferred = []
    for i, b in enumerate(blocks):
        if b["day"] is None:
            b["day"] = (blocks[i - 1]["day"] + 1) if i and blocks[i - 1]["day"] is not None else float(i + 1)
            inferred.append(b["day"])
    days = [b["day"] for b in blocks]
    if len(set(days)) != len(days):
        rep.motivo = f"Días repetidos en los rótulos ({days}); revisa la fila de 'Día N'."
        return [], [], rep, None

    # Nota "último día de DSS"
    dss_last = None
    for r in range(1, (day_row or sub_row)):
        for c, v in g.row(r).items():
            t = normalize(v) if isinstance(v, str) else ""
            if "dss" in t and ("ultimo" in t or "fin" in t or "last" in t):
                for b in blocks:
                    if b["start"] <= c <= b["end"]:
                        dss_last = b["day"]

    # 4) Columnas de identificación (a la izquierda del primer Peso) y puntos finales (a la derecha)
    data_rows = range(sub_row + 1, g.max_row + 1)
    id_cols = range(1, peso_cols[0])
    mouse_col = geno_col = None
    headers = {c: g.get(sub_row, c) or (g.get(day_row, c) if day_row else None) for c in id_cols}
    guessed = guess_columns([str(h) for h in headers.values() if h is not None],
                            {"raton": ["raton", "mouse", "id", "animal", "n", "numero", "no"],
                             "genotipo": ["genotipo", "genotype", "cepa", "grupo"]})
    for c, h in headers.items():
        if h is not None and str(h) == guessed["raton"]:
            mouse_col = c
        if h is not None and str(h) == guessed["genotipo"]:
            geno_col = c
    for c in id_cols:  # heurística: números -> ratón; textos -> genotipo
        vals = [g.get(r, c) for r in data_rows if g.get(r, c) is not None]
        vals = [v for v in vals if not (isinstance(v, str) and _day_var(v))]
        if not vals:
            continue
        numeric = sum(isinstance(v, (int, float)) for v in vals) / len(vals)
        if mouse_col is None and numeric >= 0.8 and c != geno_col:
            mouse_col = c
        elif geno_col is None and numeric < 0.5 and c != mouse_col:
            geno_col = c
    if mouse_col is None and geno_col is None:
        rep.motivo = "No se encontraron las columnas de genotipo y número de ratón a la izquierda de los datos."
        return [], [], rep, None

    last_block_end = blocks[-1]["end"]
    end_cols = {}
    for c in range(last_block_end + 1, g.max_col + 1):
        h = g.get(sub_row, c)
        if isinstance(h, str) and h.strip() and _day_var(h) is None:
            end_cols[c] = h.strip()

    # 5) Filas de ratones
    times, ends = [], []
    empty_slots = 0
    genotypes = []
    last_geno = None
    for r in data_rows:
        mouse = g.get(r, mouse_col) if mouse_col else None
        geno = g.get(r, geno_col) if geno_col else None
        if mouse is None and (mouse_col is not None or geno is None):
            last_geno = None if geno is None and mouse is None else last_geno
            continue
        if geno is None:  # genotipo escrito solo en la primera fila del grupo
            geno = last_geno
        last_geno = geno
        weights = [_num(g.get(r, b["cols"]["peso"])) for b in blocks if "peso" in b["cols"]]
        endpoint_vals = {h: _num(g.get(r, c)) for c, h in end_cols.items()}
        if not any(np.isfinite(w) for w in weights) and not any(np.isfinite(v) for v in endpoint_vals.values()):
            empty_slots += 1
            continue
        geno = str(geno).strip() if geno is not None else "?"
        mouse_txt = str(int(mouse)) if isinstance(mouse, float) and mouse.is_integer() else str(mouse)
        mid = f"{name} / {geno} / {mouse_txt}"
        if geno not in genotypes:
            genotypes.append(geno)
        for b in blocks:
            rec = {"raton": mid, "hoja": name, "genotipo": geno, "numero": mouse_txt, "dia": b["day"]}
            estado = "vivo"
            for c in range(b["start"], b["end"] + 1):
                key = _color_key(ws.cell(r, c))
                if key in legend:
                    estado = legend[key]
                    break
            rec["estado"] = estado
            for var, c in b["cols"].items():
                rec[var] = _num(g.get(r, c))
            # Un día cuenta como medido si hay datos escritos (no solo resultados de fórmulas
            # como "Pérdida de peso" o "DAI", que dan 100 % o 0 en días vacíos).
            inputs = [v for v in ("peso", "heces", "sangre") if v in b["cols"]] or ["dai"]
            if any(np.isfinite(rec.get(v, np.nan)) for v in inputs):
                times.append(rec)
        ends.append({"raton": mid, "hoja": name, "genotipo": geno, "numero": mouse_txt, **endpoint_vals})

    if not times:
        rep.motivo = "La hoja tiene el formato, pero no hay ratones con datos."
        return [], [], rep, dss_last
    vars_found = sorted({v for b in blocks for v in b["cols"]}, key=[n for n, _ in DAY_VARS].index)
    rep.leida = True
    rep.genotipos = ", ".join(genotypes)
    rep.ratones = len(ends)
    data_days = sorted({t["dia"] for t in times if np.isfinite(t.get("peso", np.nan))})
    rep.dias = ", ".join(f"{d:g}" for d in data_days)
    empty_days = [d for d in days if d not in data_days]
    if empty_days:
        rep.dias += f"  (sin datos de peso: {', '.join(f'{d:g}' for d in empty_days)})"
    if inferred:
        rep.motivo = f"Días sin rótulo, numerados por orden: {', '.join(f'{d:g}' for d in inferred)}."
    rep.variables = ", ".join(vars_found)
    rep.puntos_finales = ", ".join(end_cols.values()) or "–"
    rep.huecos_vacios = empty_slots
    return times, ends, rep, dss_last


def read_blocks(source) -> BlockData:
    """Lee un Excel en formato de bloques por día. `source` = ruta o bytes."""
    import openpyxl

    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    wb = openpyxl.load_workbook(source, data_only=True)
    legend: dict[tuple, str] = {}
    for ws in wb.worksheets:
        legend.update(_find_legend(ws))

    all_t, all_e, reports, dss_days = [], [], [], []
    for ws in wb.worksheets:
        t, e, rep, dss = _parse_sheet(ws, legend)
        all_t += t
        all_e += e
        reports.append(rep)
        if dss is not None:
            dss_days.append(dss)

    time = pd.DataFrame(all_t)
    endpoints = pd.DataFrame(all_e)
    data = BlockData(time, endpoints, reports, legend,
                     dss_last_day=max(set(dss_days), key=dss_days.count) if dss_days else None)
    if time.empty:
        return data

    sheets_ok = [r.hoja for r in reports if r.leida]
    if len(sheets_ok) > 1:  # varias hojas = varios tratamientos
        time["tratamiento"] = time["hoja"]
        endpoints["tratamiento"] = endpoints["hoja"]

    # Renombra puntos finales conocidos (Longitud -> longitud_colon...)
    from labapp.modules.dss.core import END_SYNONYMS

    extra = [c for c in endpoints.columns if c not in {"raton", "hoja", "genotipo", "numero", "tratamiento"}]
    gmap = guess_columns(extra, {k: v for k, v in END_SYNONYMS.items()
                                 if k in ("longitud_colon", "score_histologico")})
    endpoints = endpoints.rename(columns={v: k for k, v in gmap.items() if v})
    data.endpoints = endpoints

    _checks(data)
    return data


def _checks(data: BlockData) -> None:
    """Avisos de calidad: días copiados, valores repetidos sin marcar, concordancia de la escala."""
    t = data.time
    marked = t[t["estado"] != "vivo"]
    if not marked.empty:
        for (raton, estado), d in marked.groupby(["raton", "estado"]):
            data.messages.append(f"{raton}: marcado como **{estado}** desde el día {d['dia'].min():g} "
                                 f"(celdas coloreadas según la leyenda).")

    alive = t[t["estado"] == "vivo"]
    comp = [c for c in ("peso", "heces", "sangre") if c in alive]
    for hoja, d in alive.groupby("hoja"):
        days = sorted(d.loc[d["peso"].notna(), "dia"].unique())
        wide = {c: d.pivot_table(index="raton", columns="dia", values=c, aggfunc="first") for c in comp}
        for prev, cur in zip(days, days[1:]):
            both = wide["peso"][[prev, cur]].dropna()
            if len(both) < 3:
                continue
            same = all((wide[c].reindex(both.index)[prev] == wide[c].reindex(both.index)[cur]).all() for c in comp
                       if prev in wide[c] and cur in wide[c])
            if same:
                data.suspicious_days.append((hoja, cur))
                data.messages.append(f"Hoja **{hoja}**: el día {cur:g} es idéntico al día {prev:g} en todos los "
                                     f"ratones (¿copiado?). Se excluye por defecto; puedes cambiarlo en *Excluir*.")

    # Mismo peso los >= 3 últimos días sin estar marcado (patrón de ratón muerto con valores copiados)
    copied = set(data.suspicious_days)
    for raton, d in alive.dropna(subset=["peso"]).sort_values("dia").groupby("raton"):
        d = d[[(h, x) not in copied for h, x in zip(d["hoja"], d["dia"])]]
        w = d["peso"].to_numpy()
        run = 1
        while run < len(w) and w[-1 - run] == w[-1]:
            run += 1
        if run >= 3:
            data.messages.append(f"{raton}: el mismo peso ({w[-1]:g} g) los últimos {run} días medidos "
                                 f"(desde el día {d['dia'].iloc[-run]:g}). ¿Ratón muerto sin marcar? "
                                 "Puedes excluirlo en *Excluir*.")

    # Concordancia de la escala estándar con las valoraciones del Excel
    if {"peso", "valoracion"} <= set(t.columns):
        base = t.sort_values("dia").dropna(subset=["peso"]).groupby("raton")["peso"].first()
        d = alive.dropna(subset=["peso", "valoracion"])
        loss = (1 - d["peso"] / d["raton"].map(base)) * 100
        calc = loss.map(weight_loss_score)
        data.scale_agreement = (int((calc == d["valoracion"]).sum()), int(len(d)))


def to_long(data: BlockData, use_dead_values: bool = False,
            exclude_days: list[tuple[str, float]] | None = None) -> pd.DataFrame:
    """Tabla larga lista para el análisis, aplicando las decisiones del usuario."""
    t = data.time.copy()
    meas = [c for c in ("peso", "heces", "sangre", "valoracion", "perdida", "dai") if c in t]
    if not use_dead_values:
        t.loc[t["estado"] != "vivo", meas] = np.nan
    for hoja, dia in exclude_days or []:
        t.loc[(t["hoja"] == hoja) & (t["dia"] == dia), meas] = np.nan
    t = t.dropna(subset=[c for c in ("peso", "heces", "sangre", "dai") if c in t], how="all")
    return t.rename(columns={"dai": "dai_excel"})
