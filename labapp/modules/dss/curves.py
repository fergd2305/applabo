"""Estadística de las curvas de peso y DAI a lo largo del tiempo.

Se ofrecen dos enfoques complementarios:

1. ANOVA mixto de dos vías (grupo = entre sujetos, día = medidas repetidas).
   Es el "two-way repeated measures ANOVA" de GraphPad Prism. Necesita que cada
   ratón tenga datos TODOS los días analizados: los ratones con algún día
   ausente (p. ej. sacrificados antes por punto final humanitario) se excluyen.

2. Modelo lineal mixto (efecto aleatorio = ratón). Usa todos los datos
   disponibles aunque falten días, por lo que es la opción recomendada cuando
   hay ratones que no llegan al final. Los efectos se contrastan con pruebas
   de razón de verosimilitud (LRT).

Además, comparaciones post-hoc por día entre grupos, corregidas por
comparaciones múltiples (Holm, Šidák o Bonferroni).
"""

from __future__ import annotations

import itertools
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

from labapp.common.stats import p_to_stars

PADJUST = {"Holm": "holm", "Šidák": "sidak", "Bonferroni": "bonferroni"}


@dataclass
class CurveResult:
    table: pd.DataFrame = field(default_factory=pd.DataFrame)
    notes: list[str] = field(default_factory=list)
    n_mice: int = 0
    excluded: list[str] = field(default_factory=list)
    ok: bool = True


def _subset(time: pd.DataFrame, value: str, groups: list[str], days: list[float]) -> pd.DataFrame:
    d = time[time["grupo"].isin(groups) & time["dia"].isin(days)].dropna(subset=[value])
    return d[["raton", "grupo", "dia", value]]


def mixed_anova(time: pd.DataFrame, value: str, groups: list[str], days: list[float]) -> CurveResult:
    """ANOVA mixto (grupo × día) con corrección de Greenhouse-Geisser si no hay esfericidad."""
    import pingouin as pg

    res = CurveResult()
    d = _subset(time, value, groups, days)
    wide = d.pivot_table(index="raton", columns="dia", values=value, aggfunc="mean")
    wide = wide.reindex(columns=days)
    complete = wide.dropna()
    res.excluded = sorted(set(wide.index) - set(complete.index))
    if res.excluded:
        res.notes.append(f"{len(res.excluded)} ratón(es) excluidos por no tener datos todos los días: "
                         f"{', '.join(map(str, res.excluded[:15]))}. "
                         "Si son muchos, usa el modelo lineal mixto.")
    d = d[d["raton"].isin(complete.index)]
    res.n_mice = int(complete.shape[0])
    n_per_group = d.drop_duplicates("raton")["grupo"].value_counts()
    if len(n_per_group) < 2 or (n_per_group < 2).any() or len(days) < 2:
        res.ok = False
        res.notes.append("No hay datos suficientes (≥ 2 grupos con ≥ 2 ratones completos y ≥ 2 días).")
        return res
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        aov = pg.mixed_anova(d, dv=value, within="dia", between="grupo", subject="raton", correction=True)
    names = {"grupo": "Grupo", "dia": "Día", "Interaction": "Grupo × Día"}
    table = pd.DataFrame({"efecto": aov["Source"].map(lambda s: names.get(s, s)),
                          "gl1": aov["DF1"], "gl2": aov["DF2"], "F": aov["F"],
                          "p": aov[_col(aov, ["p_unc", "p-unc"])], "η² parcial": aov["np2"]})
    gg = _col(aov, ["p_GG_corr", "p-GG-corr"], required=False)
    if gg:
        table["p (Greenhouse-Geisser)"] = aov[gg]
        eps = aov["eps"] if "eps" in aov else None
        if eps is not None:
            table["ε"] = eps
        res.notes.append("Si se viola la esfericidad, usa la columna 'p (Greenhouse-Geisser)' para Día y Grupo × Día.")
    table["significación"] = table["p"].map(p_to_stars)
    res.table = table
    return res


def mixed_model(time: pd.DataFrame, value: str, groups: list[str], days: list[float]) -> CurveResult:
    """Modelo lineal mixto: valor ~ grupo * día (categórico) + (1 | ratón). Contrastes LRT."""
    import statsmodels.formula.api as smf

    res = CurveResult()
    d = _subset(time, value, groups, days).rename(columns={value: "y"})
    res.n_mice = d["raton"].nunique()
    if d["grupo"].nunique() < 2 or d["dia"].nunique() < 2 or res.n_mice < 4:
        res.ok = False
        res.notes.append("No hay datos suficientes para el modelo mixto.")
        return res
    d = d.assign(dia_c=d["dia"].astype(str))

    def fit(formula):
        """Prueba varios optimizadores y se queda con el de mayor verosimilitud."""
        model = smf.mixedlm(formula, d, groups=d["raton"])
        best, last_error = None, None
        for method in ("lbfgs", "powell", "nm"):
            try:
                r = model.fit(reml=False, method=method)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
            if np.isfinite(r.llf) and (best is None or r.llf > best.llf):
                best = r
        if best is None:
            raise RuntimeError(last_error)
        return best

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            full = fit("y ~ C(grupo) * C(dia_c)")
            additive = fit("y ~ C(grupo) + C(dia_c)")
            only_day = fit("y ~ C(dia_c)")
            only_group = fit("y ~ C(grupo)")
        except Exception as exc:  # noqa: BLE001
            res.ok = False
            res.notes.append(f"El modelo mixto no se pudo ajustar: {exc}")
            return res
    if any("converge" in str(w.message).lower() for w in caught):
        res.notes.append("Aviso: el ajuste del modelo mixto tuvo problemas de convergencia; "
                         "interpreta con cautela (pocos ratones o poca variabilidad entre ratones).")

    def lrt(big, small, name):
        stat = max(0.0, 2 * (big.llf - small.llf))
        df = len(big.fe_params) - len(small.fe_params)
        return {"efecto": name, "χ² (LRT)": stat, "gl": df, "p": stats.chi2.sf(stat, df)}

    table = pd.DataFrame([
        lrt(additive, only_day, "Grupo"),
        lrt(additive, only_group, "Día"),
        lrt(full, additive, "Grupo × Día"),
    ])
    table["significación"] = table["p"].map(p_to_stars)
    res.table = table
    res.notes.append(f"Modelo ajustado con {len(d)} observaciones de {res.n_mice} ratones "
                     "(se usan todos los datos disponibles, también de ratones con días ausentes).")
    return res


def posthoc_by_day(
    time: pd.DataFrame,
    value: str,
    groups: list[str],
    days: list[float],
    parametric: bool = True,
    padjust: str = "Holm",
    pairs: list[tuple[str, str]] | None = None,
) -> pd.DataFrame:
    """Compara los grupos en cada día (t de Welch o Mann-Whitney) y corrige por múltiples comparaciones."""
    d = _subset(time, value, groups, days)
    pairs = pairs or list(itertools.combinations(groups, 2))
    rows = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for day in days:
            dd = d[d["dia"] == day]
            for a, b in pairs:
                xa = dd.loc[dd["grupo"] == a, value].to_numpy(float)
                xb = dd.loc[dd["grupo"] == b, value].to_numpy(float)
                if len(xa) < 2 or len(xb) < 2 or (np.ptp(np.r_[xa, xb]) == 0):
                    continue
                if parametric:
                    r = stats.ttest_ind(xa, xb, equal_var=False)
                else:
                    r = stats.mannwhitneyu(xa, xb, alternative="two-sided")
                rows.append({"día": day, "grupo_A": a, "grupo_B": b, "n_A": len(xa), "n_B": len(xb),
                             "media_A": xa.mean(), "media_B": xb.mean(), "diferencia": xa.mean() - xb.mean(),
                             "estadístico": float(r.statistic), "p_sin_corregir": float(r.pvalue)})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["p_ajustado"] = multipletests(out["p_sin_corregir"], method=PADJUST.get(padjust, "holm"))[1]
    out["significación"] = out["p_ajustado"].map(p_to_stars)
    out.insert(3, "test", "t de Welch" if parametric else "U de Mann-Whitney")
    return out


def _col(df: pd.DataFrame, candidates: list[str], required: bool = True) -> str | None:
    for c in candidates:
        if c in df.columns:
            return c
    if required:
        raise KeyError(f"Ninguna de las columnas {candidates} está en {list(df.columns)}")
    return None
