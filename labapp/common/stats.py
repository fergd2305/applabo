"""Estadística compartida: descriptivos y comparación de grupos.

La función principal es `compare_groups`, que compara una variable numérica
(p. ej. longitud de colon) entre 2 o más grupos y elige el test adecuado:

    2 grupos   paramétrico     -> t de Student (o t de Welch si varianzas distintas)
               no paramétrico  -> U de Mann-Whitney
    >2 grupos  paramétrico     -> ANOVA de una vía + Tukey
                                  (ANOVA de Welch + Games-Howell si varianzas distintas)
               no paramétrico  -> Kruskal-Wallis + Dunn (corrección de Holm)

En modo "auto" se decide con Shapiro-Wilk (normalidad en cada grupo) y
Brown-Forsythe/Levene (igualdad de varianzas), con alfa = 0.05.
"""

from __future__ import annotations

import itertools
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

ALPHA = 0.05

MODE_AUTO = "auto"
MODE_PARAMETRIC = "parametrico"
MODE_NONPARAMETRIC = "no_parametrico"


def p_to_stars(p: float) -> str:
    """Convierte un p-valor en asteriscos (criterio GraphPad)."""
    if p is None or not np.isfinite(p):
        return ""
    if p < 0.0001:
        return "****"
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


def format_p(p: float) -> str:
    if p is None or not np.isfinite(p):
        return "–"
    return "< 0.0001" if p < 0.0001 else f"{p:.4f}"


def describe(df: pd.DataFrame, value: str, by: str | list[str]) -> pd.DataFrame:
    """Tabla de descriptivos por grupo: n, media, DE, SEM, mediana, cuartiles."""
    g = df.groupby(by, observed=True, sort=False)[value]
    out = pd.DataFrame(
        {
            "n": g.count(),
            "media": g.mean(),
            "DE": g.std(ddof=1),
            "SEM": g.sem(ddof=1),
            "mediana": g.median(),
            "Q1": g.quantile(0.25),
            "Q3": g.quantile(0.75),
            "min": g.min(),
            "max": g.max(),
        }
    )
    return out.reset_index()


@dataclass
class GroupComparison:
    """Resultado de comparar una variable entre grupos."""

    variable: str
    test: str                       # nombre del test global
    parametric: bool
    reason: str                     # por qué se eligió ese test
    statistic: float = np.nan
    p: float = np.nan
    descriptives: pd.DataFrame = field(default_factory=pd.DataFrame)
    assumptions: pd.DataFrame = field(default_factory=pd.DataFrame)
    posthoc: pd.DataFrame = field(default_factory=pd.DataFrame)  # columnas: grupo_A, grupo_B, p_ajustado, sig
    posthoc_method: str = ""
    warnings: list[str] = field(default_factory=list)

    def summary_table(self) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "variable": [self.variable],
                "test": [self.test],
                "estadístico": [self.statistic],
                "p": [self.p],
                "significación": [p_to_stars(self.p)],
                "post-hoc": [self.posthoc_method or "–"],
                "motivo de la elección": [self.reason],
            }
        )


def check_assumptions(samples: dict[str, np.ndarray]) -> tuple[pd.DataFrame, bool, bool, list[str]]:
    """Shapiro-Wilk por grupo + Brown-Forsythe (Levene centrado en la mediana)."""
    notes: list[str] = []
    rows = []
    all_normal = True
    for name, x in samples.items():
        if len(x) >= 3 and np.ptp(x) > 0:
            w, p = stats.shapiro(x)
            normal = p >= ALPHA
        else:
            w, p, normal = np.nan, np.nan, True
            notes.append(f"Grupo '{name}': n={len(x)} o sin variabilidad; no se puede evaluar la normalidad.")
        all_normal &= bool(normal)
        rows.append({"prueba": "Shapiro-Wilk (normalidad)", "grupo": name, "estadístico": w, "p": p,
                     "cumple": "sí" if normal else "no"})
    groups = [x for x in samples.values() if len(x) >= 2]
    equal_var = True
    if len(groups) >= 2 and all(np.ptp(x) > 0 for x in groups):
        stat, p = stats.levene(*groups, center="median")
        equal_var = p >= ALPHA
        rows.append({"prueba": "Brown-Forsythe (igualdad de varianzas)", "grupo": "todos", "estadístico": stat,
                     "p": p, "cumple": "sí" if equal_var else "no"})
    if any(len(x) < 8 for x in samples.values()):
        notes.append("Con n pequeños (< 8 por grupo) las pruebas de normalidad tienen poca potencia: "
                     "valora también el tipo de variable y lo que se suele publicar en tu campo.")
    return pd.DataFrame(rows), all_normal, equal_var, notes


def dunn_test(samples: dict[str, np.ndarray], padjust: str = "holm") -> pd.DataFrame:
    """Test de Dunn (post-hoc de Kruskal-Wallis) con corrección de empates."""
    names = list(samples)
    values = np.concatenate([samples[n] for n in names])
    labels = np.concatenate([[n] * len(samples[n]) for n in names])
    ranks = stats.rankdata(values)
    n_total = len(values)
    _, tie_counts = np.unique(values, return_counts=True)
    tie_term = np.sum(tie_counts**3 - tie_counts) / (12 * (n_total - 1))
    mean_rank = {n: ranks[labels == n].mean() for n in names}
    rows = []
    for a, b in itertools.combinations(names, 2):
        na, nb = len(samples[a]), len(samples[b])
        se = np.sqrt((n_total * (n_total + 1) / 12 - tie_term) * (1 / na + 1 / nb))
        z = (mean_rank[a] - mean_rank[b]) / se
        rows.append({"grupo_A": a, "grupo_B": b, "estadístico": z, "p_sin_corregir": 2 * stats.norm.sf(abs(z))})
    out = pd.DataFrame(rows)
    out["p_ajustado"] = multipletests(out["p_sin_corregir"], method=padjust)[1]
    return out


def compare_groups(
    df: pd.DataFrame,
    value: str,
    group: str,
    order: list[str] | None = None,
    mode: str = MODE_AUTO,
) -> GroupComparison:
    """Compara `value` entre los niveles de `group` eligiendo el test adecuado."""
    data = df[[group, value]].dropna()
    order = [g for g in (order or list(pd.unique(data[group]))) if g in set(data[group])]
    samples = {g: data.loc[data[group] == g, value].to_numpy(dtype=float) for g in order}
    samples = {g: x for g, x in samples.items() if len(x) > 0}
    desc = describe(data, value, group).set_index(group).reindex(list(samples)).reset_index()

    if len(samples) < 2:
        return GroupComparison(value, "ninguno", False, "Se necesitan al menos 2 grupos con datos.",
                               descriptives=desc, warnings=["Menos de 2 grupos con datos."])
    small = [g for g, x in samples.items() if len(x) < 2]
    if small:
        return GroupComparison(value, "ninguno", False, "Algún grupo tiene menos de 2 observaciones.",
                               descriptives=desc,
                               warnings=[f"Grupos con n < 2: {', '.join(small)}. Quítalos para comparar."])

    assumptions, all_normal, equal_var, notes = check_assumptions(samples)

    if mode == MODE_PARAMETRIC:
        parametric, reason = True, "Elegido manualmente: paramétrico."
    elif mode == MODE_NONPARAMETRIC:
        parametric, reason = False, "Elegido manualmente: no paramétrico."
    else:
        parametric = all_normal
        reason = ("Automático: todos los grupos son compatibles con normalidad (Shapiro-Wilk p ≥ 0.05)."
                  if all_normal else
                  "Automático: algún grupo no es compatible con normalidad (Shapiro-Wilk p < 0.05).")
    if parametric:
        reason += (" Varianzas homogéneas (Brown-Forsythe p ≥ 0.05)." if equal_var
                   else " Varianzas distintas (Brown-Forsythe p < 0.05): se usa la corrección de Welch.")

    res = GroupComparison(value, "", parametric, reason, descriptives=desc, assumptions=assumptions,
                          warnings=notes)
    names = list(samples)
    xs = list(samples.values())

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if len(samples) == 2:
            a, b = names
            if parametric:
                t = stats.ttest_ind(xs[0], xs[1], equal_var=equal_var)
                res.test = "t de Student (no pareada)" if equal_var else "t de Welch (no pareada)"
                res.statistic, res.p = float(t.statistic), float(t.pvalue)
            else:
                u = stats.mannwhitneyu(xs[0], xs[1], alternative="two-sided")
                res.test = "U de Mann-Whitney"
                res.statistic, res.p = float(u.statistic), float(u.pvalue)
            res.posthoc = pd.DataFrame([{"grupo_A": a, "grupo_B": b, "estadístico": res.statistic,
                                         "p_sin_corregir": res.p, "p_ajustado": res.p}])
            res.posthoc_method = "– (solo 2 grupos)"
        else:
            if parametric and equal_var:
                f = stats.f_oneway(*xs)
                res.test = "ANOVA de una vía"
                res.statistic, res.p = float(f.statistic), float(f.pvalue)
                tk = stats.tukey_hsd(*xs)
                rows = [{"grupo_A": names[i], "grupo_B": names[j], "estadístico": tk.statistic[i, j],
                         "p_sin_corregir": np.nan, "p_ajustado": tk.pvalue[i, j]}
                        for i, j in itertools.combinations(range(len(names)), 2)]
                res.posthoc = pd.DataFrame(rows)
                res.posthoc_method = "Tukey"
            elif parametric:
                import pingouin as pg

                long = pd.DataFrame({"g": np.concatenate([[n] * len(x) for n, x in samples.items()]),
                                     "y": np.concatenate(xs)})
                w = pg.welch_anova(long, dv="y", between="g")
                res.test = "ANOVA de Welch"
                res.statistic = float(w["F"].iloc[0])
                res.p = float(_first_col(w, ["p_unc", "p-unc"]).iloc[0])
                gh = pg.pairwise_gameshowell(long, dv="y", between="g")
                res.posthoc = pd.DataFrame({"grupo_A": gh["A"], "grupo_B": gh["B"], "estadístico": gh["T"],
                                            "p_sin_corregir": np.nan,
                                            "p_ajustado": _first_col(gh, ["pval", "p_val", "p-val", "p_unc"])})
                res.posthoc_method = "Games-Howell"
            else:
                k = stats.kruskal(*xs)
                res.test = "Kruskal-Wallis"
                res.statistic, res.p = float(k.statistic), float(k.pvalue)
                res.posthoc = dunn_test(samples)
                res.posthoc_method = "Dunn (corrección de Holm)"

    if not res.posthoc.empty:
        res.posthoc["significación"] = res.posthoc["p_ajustado"].map(p_to_stars)
    return res


def two_way_anova(df: pd.DataFrame, value: str, factor_a: str, factor_b: str) -> pd.DataFrame:
    """ANOVA de dos vías (p. ej. genotipo × tratamiento) con interacción, suma de cuadrados tipo III."""
    import statsmodels.formula.api as smf
    from statsmodels.stats.anova import anova_lm

    data = df[[value, factor_a, factor_b]].dropna().rename(columns={value: "y", factor_a: "A", factor_b: "B"})
    model = smf.ols("y ~ C(A, Sum) * C(B, Sum)", data=data).fit()
    table = anova_lm(model, typ=3)
    names = {"Intercept": "Intercepto", "C(A, Sum)": factor_a, "C(B, Sum)": factor_b,
             "C(A, Sum):C(B, Sum)": f"{factor_a} × {factor_b}", "Residual": "Residual"}
    table = table.rename(index=names).rename(columns={"sum_sq": "SC", "df": "gl", "F": "F", "PR(>F)": "p"})
    table = table.drop(index="Intercepto", errors="ignore")
    table["significación"] = table["p"].map(lambda p: p_to_stars(p) if pd.notna(p) else "")
    return table.reset_index(names="efecto")


def _first_col(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    """Devuelve la primera columna existente (los nombres cambian entre versiones de pingouin)."""
    for c in candidates:
        if c in df.columns:
            return df[c]
    raise KeyError(f"Ninguna de las columnas {candidates} está en {list(df.columns)}")
