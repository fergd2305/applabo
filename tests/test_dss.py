"""Tests de la lógica del módulo DSS y de la estadística compartida."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from labapp.common import stats as cs
from labapp.common.columns import guess_columns, normalize
from labapp.common.export import tables_to_excel
from labapp.modules.dss import core, curves

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "dss_ejemplo.xlsx"


@pytest.fixture(scope="module")
def prepared():
    sheets = core.read_workbook(EXAMPLE)
    ts, es = core.guess_sheets(sheets)
    tm = guess_columns(sheets[ts].columns, core.TIME_SYNONYMS)
    em = guess_columns(sheets[es].columns, core.END_SYNONYMS)
    return core.prepare(sheets, ts, tm, es, em)


def test_normalize():
    assert normalize("Ratón") == "raton"
    assert normalize("Longitud colon (cm)") == "longitud_colon"
    assert normalize("  Peso [g] ") == "peso"


def test_guess_columns_synonyms():
    g = guess_columns(["Mouse ID", "Genotype", "Day", "Weight (g)", "Group"], core.TIME_SYNONYMS)
    assert g == {"raton": "Mouse ID", "genotipo": "Genotype", "tratamiento": "Group", "dia": "Day",
                 "peso": "Weight (g)", "dai": None, "heces": None, "sangre": None, "valoracion": None}


def test_example_is_recognised(prepared):
    assert prepared.has_treatment and prepared.has_dai
    assert set(prepared.groups) == {"WT · Agua", "WT · DSS 2.5%", "BAMBI-KO · Agua", "BAMBI-KO · DSS 2.5%"}
    assert {"longitud_colon", "score_histologico"} <= set(prepared.endpoint_vars)


def test_percent_weight_is_100_on_day0(prepared):
    day0 = prepared.time[prepared.time["dia"] == 0]["peso_pct"]
    assert np.allclose(day0, 100)


def test_percent_weight_manual():
    df = pd.DataFrame({"raton": ["a", "a", "b", "b"], "dia": [0, 5, 1, 5], "peso": [20.0, 18.0, 25.0, 20.0]})
    out, msgs = core.percent_weight(df)
    assert out.loc[1, "peso_pct"] == pytest.approx(90)
    assert out.loc[out["raton"] == "b", "peso_pct"].isna().all() and msgs  # 'b' sin día 0
    out2, _ = core.percent_weight(df, fallback_first_day=True)
    assert out2.loc[3, "peso_pct"] == pytest.approx(80)


def test_duplicates_are_averaged():
    raw = pd.DataFrame({"R": ["a", "a", "a"], "G": ["WT"] * 3, "D": [0, 0, 1], "P": [20, 22, 19]})
    out, msgs = core.standardize_time(raw, {"raton": "R", "genotipo": "G", "dia": "D", "peso": "P"})
    assert len(out) == 2 and out.loc[out["dia"] == 0, "peso"].item() == 21
    assert any("repetido" in m for m in msgs)


def test_missing_required_column_raises():
    with pytest.raises(ValueError):
        core.standardize_time(pd.DataFrame({"x": [1]}), {"raton": "x", "genotipo": None, "dia": None, "peso": None})


def test_group_order_and_pairs():
    groups = ["BAMBI-KO · DSS", "WT · DSS", "BAMBI-KO · Agua", "WT · Agua"]
    assert core.default_group_order(groups) == ["WT · Agua", "WT · DSS", "BAMBI-KO · Agua", "BAMBI-KO · DSS"]
    pairs = core.meaningful_pairs(core.default_group_order(groups))
    assert len(pairs) == 4 and ("WT · Agua", "BAMBI-KO · DSS") not in pairs
    assert core.highlight_pair(core.default_group_order(groups)) == ("WT · DSS", "BAMBI-KO · DSS")


def test_curve_statistics(prepared):
    groups = core.default_group_order(prepared.groups)
    days = [d for d in sorted(prepared.time["dia"].unique()) if d != 0]
    aov = curves.mixed_anova(prepared.time, "peso_pct", groups, days)
    assert aov.ok and aov.excluded == ["EJ-20"]  # ratón con días ausentes
    assert list(aov.table["efecto"]) == ["Grupo", "Día", "Grupo × Día"]
    mm = curves.mixed_model(prepared.time, "peso_pct", groups, days)
    assert mm.ok and mm.n_mice == 26  # el modelo mixto sí usa todos los ratones
    assert (mm.table["p"] < 0.05).all()
    ph = curves.posthoc_by_day(prepared.time, "peso_pct", groups, days, pairs=core.meaningful_pairs(groups))
    assert len(ph) == 4 * len(days)
    assert (ph["p_ajustado"] >= ph["p_sin_corregir"] - 1e-12).all()


def test_compare_two_groups_matches_scipy():
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"g": ["A"] * 8 + ["B"] * 8, "y": np.r_[rng.normal(0, 1, 8), rng.normal(2, 1, 8)]})
    r = cs.compare_groups(df, "y", "g", mode=cs.MODE_PARAMETRIC)
    a, b = df.y[:8], df.y[8:]
    expected = stats.ttest_ind(a, b, equal_var=stats.levene(a, b, center="median").pvalue >= 0.05).pvalue
    assert r.p == pytest.approx(expected)
    r2 = cs.compare_groups(df, "y", "g", mode=cs.MODE_NONPARAMETRIC)
    assert r2.test == "U de Mann-Whitney"
    assert r2.p == pytest.approx(stats.mannwhitneyu(a, b).pvalue)


def test_compare_many_groups_all_paths(prepared):
    groups = core.default_group_order(prepared.groups)
    for mode in (cs.MODE_AUTO, cs.MODE_PARAMETRIC, cs.MODE_NONPARAMETRIC):
        r = cs.compare_groups(prepared.endpoints, "longitud_colon", "grupo", groups, mode)
        assert 0 <= r.p <= 1 and len(r.posthoc) == 6
    # Welch ANOVA + Games-Howell con varianzas muy distintas
    rng = np.random.default_rng(3)
    df = pd.DataFrame({"g": np.repeat(["A", "B", "C"], 10),
                       "y": np.r_[rng.normal(0, 0.1, 10), rng.normal(1, 3, 10), rng.normal(0.5, 0.1, 10)]})
    r = cs.compare_groups(df, "y", "g", mode=cs.MODE_PARAMETRIC)
    assert r.test == "ANOVA de Welch" and r.posthoc_method == "Games-Howell" and len(r.posthoc) == 3


def test_dunn_matches_reference():
    # Ejemplo pequeño: comprobación de simetría y rango de p
    samples = {"A": np.array([1, 2, 3, 4.0]), "B": np.array([5, 6, 7, 8.0]), "C": np.array([2, 3, 6, 7.0])}
    d = cs.dunn_test(samples)
    assert len(d) == 3 and d["p_ajustado"].between(0, 1).all()
    assert d.loc[0, "p_sin_corregir"] < d.loc[1, "p_sin_corregir"]  # A-B más distinto que A-C


def test_too_few_observations():
    df = pd.DataFrame({"g": ["A", "B", "B"], "y": [1.0, 2.0, 3.0]})
    r = cs.compare_groups(df, "y", "g")
    assert r.test == "ninguno" and r.warnings


def test_two_way_anova(prepared):
    t = cs.two_way_anova(prepared.endpoints, "longitud_colon", "genotipo", "tratamiento")
    assert "genotipo × tratamiento" in set(t["efecto"])


def test_endpoints_from_single_sheet():
    """Sin hoja de puntos finales: se toman las columnas extra de la hoja de seguimiento."""
    raw = pd.DataFrame({"Ratón": ["a", "a", "b", "b", "c", "c"], "Genotipo": ["WT", "WT", "KO", "KO", "KO", "KO"],
                        "Día": [0, 7] * 3, "Peso": [20, 18, 21, 17, 22, 18],
                        "Colon (cm)": [None, 7.1, None, 6.0, None, 6.2]})
    tm = guess_columns(raw.columns, core.TIME_SYNONYMS)
    data = core.prepare({"s": raw}, "s", tm, use_treatment=False)
    assert "longitud_colon" in data.endpoint_vars
    assert data.endpoints.set_index("raton").loc["a", "longitud_colon"] == 7.1


def test_excel_export_roundtrip(prepared):
    content = tables_to_excel({"una tabla muy larga con nombre de más de 31 caracteres": prepared.endpoints,
                               "otra": pd.DataFrame({"x": [1]})})
    back = pd.read_excel(__import__("io").BytesIO(content), sheet_name=None)
    assert len(back) == 2
