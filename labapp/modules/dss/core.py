"""Lectura y preparación de los datos de colitis por DSS.

Formato esperado (ver examples/dss_ejemplo.xlsx):

Hoja de SEGUIMIENTO (una fila por ratón y día):
    raton | genotipo | tratamiento | dia | peso | dai (opcional)

Hoja de PUNTOS FINALES (una fila por ratón, opcional):
    raton | genotipo | tratamiento | longitud_colon | score_histologico | ...

Los nombres de columna no tienen que ser exactamente esos: la app los reconoce
(p. ej. "Ratón", "Mouse ID", "Peso (g)", "Día") y además puedes elegirlos a mano.
Si no hay hoja de puntos finales, se buscan esas columnas en la hoja de seguimiento.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from labapp.common.columns import guess_columns, normalize
from labapp.common.stats import describe

# Variables estándar -> sinónimos que reconocemos en el Excel
TIME_SYNONYMS = {
    "raton": ["raton", "ratón", "mouse", "mouse_id", "id_raton", "animal", "id", "ID animal", "sujeto"],
    "genotipo": ["genotipo", "genotype", "geno", "cepa", "strain"],
    "tratamiento": ["tratamiento", "grupo", "group", "treatment", "condicion", "condición"],
    "dia": ["dia", "día", "day", "dias", "días", "d", "tiempo"],
    "peso": ["peso", "weight", "body_weight", "bw", "peso_corporal"],
    "dai": ["dai", "disease_activity_index", "indice_actividad", "score_dai"],
    "heces": ["heces", "consistencia_heces", "stool", "stool_consistency", "diarrea"],
    "sangre": ["sangre", "sangrado", "blood", "rectal_bleeding"],
    "valoracion": ["valoracion_perdida_de_peso", "valoracion", "score_peso", "weight_loss_score"],
}
END_SYNONYMS = {
    "raton": TIME_SYNONYMS["raton"],
    "genotipo": TIME_SYNONYMS["genotipo"],
    "tratamiento": TIME_SYNONYMS["tratamiento"],
    "longitud_colon": ["longitud_colon", "colon_length", "longitud", "colon", "long_colon"],
    "score_histologico": ["score_histologico", "histologia", "histology", "histo", "histological_score",
                          "score_histo", "puntuacion_histologica"],
}

REQUIRED_TIME = ["raton", "genotipo", "dia", "peso"]
ID_COLUMNS = ["raton", "genotipo", "tratamiento", "grupo"]
GROUP_SEP = " · "

LABELS = {
    "peso_pct": "Peso (% del día 0)",
    "peso": "Peso (g)",
    "dai": "DAI",
    "heces": "Heces (consistencia, 0-4)",
    "sangre": "Sangre en heces (0-4)",
    "valoracion": "Valoración pérdida de peso (0-4)",
    "longitud_colon": "Longitud de colon (cm)",
    "score_histologico": "Score histológico",
}


def label(var: str) -> str:
    return LABELS.get(var, var.replace("_", " ").capitalize())


def read_workbook(file) -> dict[str, pd.DataFrame]:
    """Lee todas las hojas de un Excel. Descarta filas y columnas totalmente vacías."""
    sheets = pd.read_excel(file, sheet_name=None)
    clean = {}
    for name, df in sheets.items():
        df = df.dropna(how="all").dropna(axis=1, how="all")
        df = df.loc[:, [not str(c).startswith("Unnamed") for c in df.columns]]
        if not df.empty:
            clean[str(name)] = df
    return clean


def guess_sheets(sheets: dict[str, pd.DataFrame]) -> tuple[str | None, str | None]:
    """Adivina qué hoja es el seguimiento (tiene día y peso) y cuál los puntos finales."""
    time_sheet = end_sheet = None
    for name, df in sheets.items():
        g = guess_columns(df.columns, TIME_SYNONYMS)
        if time_sheet is None and g["dia"] and g["peso"]:
            time_sheet = name
    for name, df in sheets.items():
        if name == time_sheet:
            continue
        g = guess_columns(df.columns, END_SYNONYMS)
        if g["raton"] and (g["longitud_colon"] or g["score_histologico"]):
            end_sheet = name
            break
    if time_sheet is None and sheets:
        time_sheet = next(iter(sheets))
    return time_sheet, end_sheet


@dataclass
class PreparedData:
    time: pd.DataFrame                    # seguimiento estandarizado (+ peso_pct)
    endpoints: pd.DataFrame               # un registro por ratón
    endpoint_vars: list[str]              # variables numéricas de punto final disponibles
    groups: list[str]                     # etiquetas de grupo en orden
    has_treatment: bool
    has_dai: bool
    messages: list[str] = field(default_factory=list)  # avisos para el usuario
    dss_last_day: float | None = None                   # último día de DSS (para sombrear)
    score_vars: list[str] = field(default_factory=list)  # variables diarias de puntuación disponibles


def _clean_text(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip()


def standardize_time(df: pd.DataFrame, mapping: dict[str, str | None]) -> tuple[pd.DataFrame, list[str]]:
    """Renombra columnas al formato estándar y limpia tipos."""
    msgs: list[str] = []
    missing = [k for k in REQUIRED_TIME if not mapping.get(k)]
    if missing:
        raise ValueError(f"Faltan columnas obligatorias en el seguimiento: {', '.join(missing)}")
    cols = {mapping[k]: k for k in TIME_SYNONYMS if mapping.get(k)}
    out = df[list(cols)].rename(columns=cols).copy()
    out["raton"] = _clean_text(out["raton"].astype(str))
    out["genotipo"] = _clean_text(out["genotipo"])
    if "tratamiento" in out:
        out["tratamiento"] = _clean_text(out["tratamiento"])
    for c in ["dia", "peso", "dai", "heces", "sangre", "valoracion"]:
        if c in out:
            before = out[c].notna().sum()
            out[c] = pd.to_numeric(out[c], errors="coerce")
            lost = before - out[c].notna().sum()
            if lost:
                msgs.append(f"{lost} valor(es) no numéricos en '{mapping[c]}' se han ignorado.")
    n0 = len(out)
    out = out.dropna(subset=["raton", "genotipo", "dia"])
    if len(out) < n0:
        msgs.append(f"{n0 - len(out)} fila(s) sin ratón, genotipo o día se han descartado.")

    dup = out.duplicated(["raton", "dia"], keep=False)
    if dup.any():
        bad = sorted(out.loc[dup, "raton"].unique())
        msgs.append(f"Hay ratones con el mismo día repetido ({', '.join(map(str, bad[:10]))}): se usa la media.")
        num = [c for c in ["peso", "dai", "heces", "sangre", "valoracion"] if c in out]
        keys = ["raton", "dia"]
        first = out.drop(columns=num).drop_duplicates(keys)
        out = first.merge(out.groupby(keys, as_index=False)[num].mean(), on=keys)

    inconsistent = out.groupby("raton")["genotipo"].nunique()
    if (inconsistent > 1).any():
        msgs.append("Algunos ratones tienen más de un genotipo en distintas filas: "
                    f"{', '.join(inconsistent[inconsistent > 1].index[:10])}. Revisa el Excel.")
    return out.sort_values(["raton", "dia"]).reset_index(drop=True), msgs


def add_group(df: pd.DataFrame, use_treatment: bool) -> pd.DataFrame:
    df = df.copy()
    if use_treatment and "tratamiento" in df:
        df["grupo"] = df["genotipo"].fillna("?") + GROUP_SEP + df["tratamiento"].fillna("?")
    else:
        df["grupo"] = df["genotipo"]
    df["grupo"] = df["grupo"].astype(str)
    return df


def percent_weight(df: pd.DataFrame, baseline_day: float = 0, fallback_first_day: bool = False
                   ) -> tuple[pd.DataFrame, list[str]]:
    """Añade 'peso_pct' = peso / peso del día basal × 100 para cada ratón."""
    msgs: list[str] = []
    base = df[df["dia"] == baseline_day].set_index("raton")["peso"].dropna()
    no_base = sorted(set(df["raton"]) - set(base.index))
    if no_base:
        if fallback_first_day:
            first = (df.dropna(subset=["peso"]).sort_values("dia").groupby("raton").first())
            extra = first.loc[first.index.isin(no_base), "peso"]
            base = pd.concat([base, extra])
            msgs.append(f"{len(extra)} ratón(es) sin peso el día {baseline_day:g}: se usa su primer día con peso "
                        f"como basal ({', '.join(map(str, extra.index[:10]))}).")
        else:
            msgs.append(f"{len(no_base)} ratón(es) sin peso el día {baseline_day:g} quedan fuera del % de peso: "
                        f"{', '.join(map(str, no_base[:10]))}.")
    out = df.copy()
    out["peso_pct"] = out["peso"] / out["raton"].map(base) * 100
    return out, msgs


def standardize_endpoints(
    end_df: pd.DataFrame | None,
    mapping: dict[str, str | None] | None,
    time_df: pd.DataFrame,
    time_raw: pd.DataFrame,
    time_mapping: dict[str, str | None],
) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Construye la tabla de puntos finales (1 fila por ratón) y la lista de variables numéricas."""
    msgs: list[str] = []
    info = time_df.drop_duplicates("raton").set_index("raton")[
        [c for c in ["genotipo", "tratamiento"] if c in time_df]]

    if end_df is not None and mapping and mapping.get("raton"):
        rename = {mapping[k]: k for k in END_SYNONYMS if mapping.get(k)}
        out = end_df.rename(columns=rename).copy()
        out["raton"] = _clean_text(out["raton"].astype(str))
        out = out.dropna(subset=["raton"])
        # genotipo/tratamiento: los del seguimiento mandan si faltan aquí
        for c in info.columns:
            if c not in out:
                out[c] = out["raton"].map(info[c])
            else:
                out[c] = _clean_text(out[c]).fillna(out["raton"].map(info[c]).astype("string"))
        unknown = sorted(set(out["raton"]) - set(info.index))
        if unknown:
            msgs.append(f"{len(unknown)} ratón(es) de puntos finales no están en el seguimiento: "
                        f"{', '.join(map(str, unknown[:10]))}.")
        skip = {normalize(c) for c in ["raton", "genotipo", "tratamiento", "grupo", "dia", "peso", "dai",
                                       "hoja", "numero"]}
    else:
        # Sin hoja de puntos finales: busca columnas extra en la hoja de seguimiento
        used = {v for v in time_mapping.values() if v}
        extra = [c for c in time_raw.columns if c not in used]
        if not extra:
            return pd.DataFrame(columns=["raton", *info.columns]), [], msgs
        id_col = time_mapping["raton"]
        tmp = time_raw[[id_col, *extra]].copy()
        tmp[id_col] = _clean_text(tmp[id_col].astype(str))
        out = tmp.groupby(id_col).agg(lambda s: s.dropna().iloc[-1] if s.notna().any() else np.nan)
        out = out.reset_index().rename(columns={id_col: "raton"})
        g = guess_columns(out.columns, END_SYNONYMS)
        out = out.rename(columns={v: k for k, v in g.items() if v and k not in ("raton",)})
        for c in info.columns:
            out[c] = out["raton"].map(info[c])
        skip = {normalize(c) for c in ["raton", "genotipo", "tratamiento", "grupo"]}
        msgs.append("No hay hoja de puntos finales: se han tomado las columnas extra de la hoja de seguimiento.")

    out, numeric_vars = numeric_endpoints(out, skip)
    return out, numeric_vars, msgs


def numeric_endpoints(out: pd.DataFrame, skip: set[str] | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Convierte a número las columnas de puntos finales y devuelve las utilizables (>= 2 valores)."""
    skip = skip or {normalize(c) for c in ["raton", "genotipo", "tratamiento", "grupo", "hoja", "numero"]}
    out = out.copy()
    numeric_vars = []
    for c in out.columns:
        if normalize(c) in skip or c in ID_COLUMNS:
            continue
        conv = pd.to_numeric(out[c], errors="coerce")
        if conv.notna().sum() >= 2:
            out[c] = conv
            numeric_vars.append(c)
    preferred = [v for v in ["longitud_colon", "score_histologico"] if v in numeric_vars]
    numeric_vars = preferred + [v for v in numeric_vars if v not in preferred]
    return out.reset_index(drop=True), numeric_vars


def prepare(
    sheets: dict[str, pd.DataFrame],
    time_sheet: str,
    time_mapping: dict[str, str | None],
    end_sheet: str | None = None,
    end_mapping: dict[str, str | None] | None = None,
    use_treatment: bool = True,
    baseline_day: float = 0,
    fallback_first_day: bool = False,
) -> PreparedData:
    """Formato de tabla (una fila por ratón y día)."""
    raw = sheets[time_sheet]
    time, msgs = standardize_time(raw, time_mapping)
    end_df = sheets.get(end_sheet) if end_sheet else None
    endpoints, end_vars, m3 = standardize_endpoints(end_df, end_mapping, time, raw, time_mapping)
    return finalize(time, endpoints, end_vars, msgs + m3, use_treatment, baseline_day, fallback_first_day)


def prepare_blocks(
    block_data,
    use_dead_values: bool = False,
    exclude_days: list[tuple[str, float]] | None = None,
    use_treatment: bool = True,
    baseline_day: float | None = None,
    fallback_first_day: bool = False,
    impute_weight_score: bool = True,
) -> PreparedData:
    """Formato de bloques por día (ver blocks.py)."""
    from labapp.modules.dss.blocks import to_long

    time = to_long(block_data, use_dead_values, exclude_days)
    time["genotipo"] = time["genotipo"].astype("string")
    if "tratamiento" in time:
        time["tratamiento"] = time["tratamiento"].astype("string")
    if baseline_day is None:
        baseline_day = float(time["dia"].min())
    endpoints, end_vars = numeric_endpoints(block_data.endpoints)
    for c in ("genotipo", "tratamiento"):
        if c in endpoints:
            endpoints[c] = endpoints[c].astype("string")
    data = finalize(time, endpoints, end_vars, [], use_treatment, baseline_day, fallback_first_day,
                    impute_weight_score)
    data.dss_last_day = block_data.dss_last_day
    return data


def compute_dai(time: pd.DataFrame, impute_weight_score: bool = True) -> tuple[pd.DataFrame, list[str]]:
    """DAI = (heces + sangre + valoración de pérdida de peso) / 3, cada componente de 0 a 4.

    Si falta la valoración de pérdida de peso, se calcula con la escala estándar a partir del
    % de peso (o se cuenta como 0, que es lo que hace una fórmula de Excel con la celda vacía).
    Si no hay heces/sangre, se usa el DAI que venga escrito en el Excel.
    """
    from labapp.modules.dss.blocks import weight_loss_score

    msgs: list[str] = []
    out = time.copy()
    if "dai_excel" in out and "dai" not in out:
        out["dai"] = out["dai_excel"]
    if not {"heces", "sangre"} <= set(out.columns) or out[["heces", "sangre"]].isna().all().all():
        return out, msgs
    given = out["valoracion"] if "valoracion" in out else pd.Series(np.nan, index=out.index)
    loss = 100 - out["peso_pct"]
    computed = loss.map(weight_loss_score)
    missing = given.isna() & out["peso_pct"].notna()
    if impute_weight_score:
        val = given.fillna(computed)
        if missing.any():
            msgs.append(f"Valoración de pérdida de peso vacía en {int(missing.sum())} registro(s): "
                        "calculada con la escala estándar.")
    else:
        val = given.fillna(0)
    out["valoracion_usada"] = val
    dai = (out["heces"] + out["sangre"] + val) / 3
    out["dai"] = dai.where(out["heces"].notna() & out["sangre"].notna())
    return out, msgs


def finalize(
    time: pd.DataFrame,
    endpoints: pd.DataFrame,
    end_vars: list[str],
    msgs: list[str],
    use_treatment: bool,
    baseline_day: float,
    fallback_first_day: bool,
    impute_weight_score: bool = True,
) -> PreparedData:
    has_treatment = "tratamiento" in time and use_treatment and time["tratamiento"].nunique() > 1
    time = add_group(time, has_treatment)
    time, m2 = percent_weight(time, baseline_day, fallback_first_day)
    time, m3 = compute_dai(time, impute_weight_score)
    msgs = msgs + m2 + m3
    if not endpoints.empty:
        endpoints = add_group(endpoints.assign(genotipo=endpoints["genotipo"].astype("string")), has_treatment)
    groups = list(pd.unique(time["grupo"]))
    scores = [v for v in ("dai", "heces", "sangre", "valoracion_usada") if v in time and time[v].notna().any()]
    return PreparedData(time, endpoints, end_vars, groups, has_treatment,
                        "dai" in time and time["dai"].notna().any(), msgs, score_vars=scores)


def exclude(data: PreparedData, mice: list[str]) -> PreparedData:
    """Quita ratones de todos los análisis."""
    if not mice:
        return data
    time = data.time[~data.time["raton"].isin(mice)]
    ends = data.endpoints[~data.endpoints["raton"].isin(mice)] if not data.endpoints.empty else data.endpoints
    return PreparedData(time, ends, data.endpoint_vars, list(pd.unique(time["grupo"])), data.has_treatment,
                        data.has_dai, data.messages, data.dss_last_day, data.score_vars)


def is_table_format(sheets: dict[str, pd.DataFrame]) -> bool:
    """True si alguna hoja tiene cabecera en la primera fila con columnas de día y peso."""
    for df in sheets.values():
        g = guess_columns(df.columns, TIME_SYNONYMS)
        if g["dia"] and g["peso"] and g["raton"]:
            return True
    return False


def default_group_order(groups: list[str]) -> list[str]:
    """Pone primero los WT / controles, como se suele presentar."""
    def key(g: str):
        geno, _, trt = g.partition(GROUP_SEP)
        tokens = normalize(geno).split("_")
        is_wt = bool({"wt", "wildtype", "silvestre", "control", "ctrl"} & set(tokens)) or "wt" in normalize(geno)
        is_ctrl_trt = _is_control_treatment(trt) if trt else False
        return (0 if is_wt else 1, 0 if is_ctrl_trt else 1)  # orden estable: respeta el orden del Excel
    return sorted(groups, key=key)


def _is_control_treatment(name: str) -> bool:
    n = normalize(name)
    return any(t in n for t in ["agua", "water", "h2o", "vehiculo", "vehicle", "control", "ctrl", "naive",
                                "sin_dss", "basal"])


def meaningful_pairs(groups: list[str]) -> list[tuple[str, str]]:
    """Comparaciones con sentido biológico.

    Con genotipo · tratamiento, solo los pares que difieren en UN factor
    (mismo genotipo con distinto tratamiento, o mismo tratamiento con distinto
    genotipo). Así se evitan comparaciones cruzadas (WT·Agua vs KO·DSS) y la
    corrección por comparaciones múltiples es menos severa.
    """
    import itertools

    pairs = list(itertools.combinations(groups, 2))
    if not all(GROUP_SEP in g for g in groups):
        return pairs
    out = []
    for a, b in pairs:
        ga, ta = a.split(GROUP_SEP, 1)
        gb, tb = b.split(GROUP_SEP, 1)
        if (ga == gb) != (ta == tb):
            out.append((a, b))
    return out


def highlight_pair(groups: list[str]) -> tuple[str, str] | None:
    """Par principal para marcar asteriscos en las curvas: genotipos distintos con el tratamiento de colitis."""
    if len(groups) < 2:
        return None
    if all(GROUP_SEP in g for g in groups):
        for a, b in meaningful_pairs(groups):
            ga, ta = a.split(GROUP_SEP, 1)
            gb, tb = b.split(GROUP_SEP, 1)
            if ta == tb and ga != gb and not _is_control_treatment(ta):
                return a, b
    return groups[0], groups[1]


def curve_summary(time: pd.DataFrame, value: str, groups: list[str]) -> pd.DataFrame:
    d = time[time["grupo"].isin(groups)].dropna(subset=[value])
    s = describe(d, value, ["grupo", "dia"])
    s["grupo"] = pd.Categorical(s["grupo"], categories=groups, ordered=True)
    return s.sort_values(["grupo", "dia"]).reset_index(drop=True)
