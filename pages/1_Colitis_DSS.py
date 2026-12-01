"""Módulo de colitis por DSS: peso, DAI y puntos finales."""

from __future__ import annotations

import io
import itertools
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from labapp.common import plots
from labapp.common.columns import guess_columns
from labapp.common.export import build_zip, safe_name, tables_to_excel
from labapp.common.stats import (
    MODE_AUTO,
    MODE_NONPARAMETRIC,
    MODE_PARAMETRIC,
    compare_groups,
    format_p,
    two_way_anova,
)
from labapp.modules.dss import core, curves

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "dss_ejemplo.xlsx"
NONE = "(ninguna)"

st.set_page_config(page_title="Colitis DSS · AppLabo", page_icon="🐭", layout="wide")
st.title("🐭 Colitis inducida por DSS")

# Figuras y tablas que se van generando y luego se exportan juntas
FIGS: dict[str, plt.Figure] = {}
TABLES: dict[str, pd.DataFrame] = {}


def show_table(df: pd.DataFrame, **kw) -> None:
    """Muestra una tabla con los p-valores legibles y los decimales redondeados."""
    if df is None or df.empty:
        st.caption("(sin datos)")
        return
    view = df.copy()
    for c in view.columns:
        if c == "p" or str(c).startswith("p_") or str(c).startswith("p ("):
            view[c] = view[c].map(format_p)
        elif pd.api.types.is_float_dtype(view[c]):
            view[c] = view[c].round(3)
    st.dataframe(view, hide_index=True, use_container_width=True, **kw)


@st.cache_data(show_spinner=False)
def load(content: bytes) -> dict[str, pd.DataFrame]:
    return core.read_workbook(io.BytesIO(content))


def column_selector(label: str, columns: list[str], guess: str | None, key: str, required: bool) -> str | None:
    options = ([] if required else [NONE]) + columns
    idx = options.index(guess) if guess in options else 0
    choice = st.selectbox(label, options, index=idx, key=key)
    return None if choice == NONE else choice


# ---------------------------------------------------------------- 1. Cargar datos
st.header("1. Cargar datos")
c1, c2 = st.columns([2, 1])
with c1:
    upload = st.file_uploader("Excel con los datos del experimento (.xlsx)", type=["xlsx", "xls"])
with c2:
    use_example = st.toggle("Usar el Excel de ejemplo (datos inventados)", value=upload is None)
    st.download_button("⬇️ Descargar plantilla de ejemplo", EXAMPLE.read_bytes(), file_name="dss_ejemplo.xlsx",
                       help="Úsala como plantilla para tus datos: mismas hojas y columnas.")

if upload is not None and not use_example:
    content, source = upload.getvalue(), upload.name
elif use_example:
    content, source = EXAMPLE.read_bytes(), "dss_ejemplo.xlsx (datos inventados)"
else:
    st.info("Carga un Excel o activa el ejemplo para empezar.")
    st.stop()

try:
    sheets = load(content)
except Exception as exc:  # noqa: BLE001
    st.error(f"No se pudo leer el Excel: {exc}")
    st.stop()
if not sheets:
    st.error("El Excel no tiene hojas con datos.")
    st.stop()
st.success(f"Archivo: **{source}** · hojas: {', '.join(sheets)}")

# ---------------------------------------------------------------- 2. Columnas
st.header("2. Hojas y columnas")
time_guess, end_guess = core.guess_sheets(sheets)
names = list(sheets)
with st.expander("Revisa que las columnas se han reconocido bien", expanded=False):
    s1, s2 = st.columns(2)
    time_sheet = s1.selectbox("Hoja de seguimiento (ratón × día)", names, index=names.index(time_guess))
    end_options = [NONE] + [n for n in names if n != time_sheet]
    end_sheet = s2.selectbox("Hoja de puntos finales (un ratón por fila)", end_options,
                             index=end_options.index(end_guess) if end_guess in end_options else 0)
    end_sheet = None if end_sheet == NONE else end_sheet

    tcols = [str(c) for c in sheets[time_sheet].columns]
    tguess = guess_columns(tcols, core.TIME_SYNONYMS)
    st.markdown("**Seguimiento**")
    cols = st.columns(6)
    time_map: dict[str, str | None] = {}
    labels = {"raton": "Ratón *", "genotipo": "Genotipo *", "tratamiento": "Grupo / tratamiento",
              "dia": "Día *", "peso": "Peso *", "dai": "DAI"}
    for col, key in zip(cols, labels):
        with col:
            time_map[key] = column_selector(labels[key], tcols, tguess[key], f"t_{key}",
                                            required=key in core.REQUIRED_TIME)

    end_map = None
    if end_sheet:
        ecols = [str(c) for c in sheets[end_sheet].columns]
        eguess = guess_columns(ecols, core.END_SYNONYMS)
        st.markdown("**Puntos finales** (el resto de columnas numéricas también se podrán analizar)")
        cols = st.columns(5)
        elabels = {"raton": "Ratón *", "genotipo": "Genotipo", "tratamiento": "Grupo / tratamiento",
                   "longitud_colon": "Longitud de colon", "score_histologico": "Score histológico"}
        end_map = {}
        for col, key in zip(cols, elabels):
            with col:
                end_map[key] = column_selector(elabels[key], ecols, eguess[key], f"e_{key}", required=key == "raton")

    st.markdown("**Opciones**")
    o1, o2, o3 = st.columns(3)
    use_treatment = o1.checkbox("Formar grupos con genotipo · tratamiento", value=bool(time_map.get("tratamiento")),
                                disabled=not time_map.get("tratamiento"),
                                help="Si lo desactivas, los grupos son solo los genotipos.")
    baseline_day = o2.number_input("Día basal para el % de peso", value=0.0, step=1.0)
    fallback = o3.checkbox("Si falta el día basal, usar el primer día con peso", value=False)

try:
    data = core.prepare(sheets, time_sheet, time_map, end_sheet, end_map, use_treatment, baseline_day, fallback)
except ValueError as exc:
    st.error(str(exc))
    st.stop()
for msg in data.messages:
    st.warning(msg)

with st.expander("Ver datos procesados"):
    st.dataframe(data.time, hide_index=True, use_container_width=True)
    if not data.endpoints.empty:
        st.dataframe(data.endpoints, hide_index=True, use_container_width=True)
TABLES["datos_seguimiento"] = data.time
if not data.endpoints.empty:
    TABLES["datos_puntos_finales"] = data.endpoints

# ---------------------------------------------------------------- 3. Grupos
st.header("3. Grupos")
default_order = core.default_group_order(data.groups)
groups = st.multiselect("Grupos a incluir (el orden de selección es el orden en las gráficas)",
                        default_order, default=default_order)
if len(groups) < 2:
    st.warning("Selecciona al menos 2 grupos.")
    st.stop()
n_per_group = data.time[data.time["grupo"].isin(groups)].groupby("grupo")["raton"].nunique().reindex(groups)
st.caption("Ratones por grupo: " + " · ".join(f"**{g}**: {n}" for g, n in n_per_group.items()))

pair_labels = {f"{a}  vs  {b}": (a, b) for a, b in core.meaningful_pairs(groups)}
all_pairs = {f"{a}  vs  {b}": (a, b) for a, b in itertools.combinations(groups, 2)}

# ---------------------------------------------------------------- 4. Resultados
st.header("4. Resultados")
tab_names = ["📉 Peso", "🩸 DAI", "📏 Puntos finales", "💾 Exportar", "❓ Ayuda estadística"]
if not data.has_dai:
    tab_names.remove("🩸 DAI")
tabs = dict(zip(tab_names, st.tabs(tab_names)))


def render_curve(value: str, ylabel: str, key: str, hline: float | None = None) -> None:
    days_all = sorted(data.time.loc[data.time[value].notna(), "dia"].unique())
    c1, c2, c3 = st.columns([2, 1, 1])
    default_days = [d for d in days_all if d != baseline_day] if value == "peso_pct" else days_all
    days = c1.multiselect("Días incluidos en la estadística", days_all, default=default_days, key=f"{key}_days",
                          help="Por defecto se excluye el día basal del % de peso (vale 100 en todos los ratones).")
    padjust = c2.selectbox("Corrección múltiple (post-hoc)", list(curves.PADJUST), key=f"{key}_padj")
    parametric = c3.radio("Post-hoc por día", ["t de Welch", "Mann-Whitney"], key=f"{key}_par",
                          horizontal=True) == "t de Welch"
    default_pairs = list(pair_labels)
    chosen = st.multiselect("Comparaciones post-hoc", list(all_pairs), default=default_pairs, key=f"{key}_pairs",
                            help="Por defecto, solo las comparaciones que cambian un único factor.")
    pairs = [all_pairs[c] for c in chosen]
    hp = core.highlight_pair(groups)
    hp_label = f"{hp[0]}  vs  {hp[1]}" if hp else None
    star_options = ["(ninguna)"] + chosen
    star_choice = st.selectbox("Comparación cuyos asteriscos se marcan en la gráfica", star_options,
                               index=star_options.index(hp_label) if hp_label in star_options else 0,
                               key=f"{key}_star")

    summary = core.curve_summary(data.time, value, groups)
    posthoc = curves.posthoc_by_day(data.time, value, groups, days, parametric, padjust, pairs) if days else pd.DataFrame()
    stars = None
    if star_choice != "(ninguna)" and not posthoc.empty:
        a, b = all_pairs[star_choice]
        sel = posthoc[(posthoc["grupo_A"] == a) & (posthoc["grupo_B"] == b)]
        stars = dict(zip(sel["día"], sel["significación"]))

    fig = plots.line_mean_sem(summary, "dia", "grupo", groups=groups, xlabel="Día", ylabel=ylabel,
                              stars=stars, hline=hline)
    left, right = st.columns([3, 2])
    with left:
        st.pyplot(fig, use_container_width=False)
        if stars:
            st.caption(f"Asteriscos: {star_choice} ({padjust}). * p<0.05, ** p<0.01, *** p<0.001, **** p<0.0001.")
    FIGS[f"{key}_curva"] = fig
    with right:
        st.markdown("**Media ± SEM por día**")
        wide = summary.assign(txt=summary.apply(lambda r: f"{r['media']:.2f} ± {r['SEM']:.2f} (n={r['n']})", axis=1))
        st.dataframe(wide.pivot(index="dia", columns="grupo", values="txt"), use_container_width=True)
    TABLES[f"{key}_resumen"] = summary

    if st.checkbox("Mostrar curvas individuales por ratón (para revisar los datos)", key=f"{key}_ind"):
        d = data.time[data.time["grupo"].isin(groups)].dropna(subset=[value])
        fig_i = plots.individual_lines(d, "dia", value, "raton", "grupo", groups, "Día", ylabel)
        st.pyplot(fig_i)
        FIGS[f"{key}_individuales"] = fig_i

    if not days or len(days) < 2:
        st.info("Selecciona al menos 2 días para la estadística.")
        return
    st.subheader("Estadística")
    a1, a2 = st.columns(2)
    with a1:
        st.markdown("**Modelo lineal mixto** (recomendado si hay ratones con días ausentes)")
        mm = curves.mixed_model(data.time, value, groups, days)
        show_table(mm.table)
        for n in mm.notes:
            st.caption(n)
        TABLES[f"{key}_modelo_mixto"] = mm.table
    with a2:
        st.markdown("**ANOVA de dos vías de medidas repetidas** (grupo × día)")
        aov = curves.mixed_anova(data.time, value, groups, days)
        show_table(aov.table)
        for n in aov.notes:
            st.caption(n)
        TABLES[f"{key}_ANOVA_mixto"] = aov.table
    st.markdown(f"**Post-hoc por día** ({'t de Welch' if parametric else 'Mann-Whitney'}, corrección de {padjust} "
                "sobre todas las comparaciones y días)")
    show_table(posthoc)
    TABLES[f"{key}_posthoc_por_dia"] = posthoc


with tabs["📉 Peso"]:
    view = st.radio("Variable", ["% respecto al día basal", "Peso en gramos"], horizontal=True, key="peso_var")
    if view.startswith("%"):
        render_curve("peso_pct", core.label("peso_pct"), "peso_pct", hline=100)
    else:
        render_curve("peso", core.label("peso"), "peso_g")

if "🩸 DAI" in tabs:
    with tabs["🩸 DAI"]:
        render_curve("dai", core.label("dai"), "dai")

with tabs["📏 Puntos finales"]:
    if data.endpoints.empty or not data.endpoint_vars:
        st.info("No se han encontrado puntos finales (longitud de colon, score histológico...). "
                "Añade una hoja 'puntos_finales' con una fila por ratón.")
    else:
        variables = st.multiselect("Variables a analizar", data.endpoint_vars,
                                   default=[v for v in data.endpoint_vars
                                            if v in ("longitud_colon", "score_histologico")] or data.endpoint_vars[:1],
                                   format_func=core.label)
        modes = {"Automático (según normalidad)": MODE_AUTO, "Paramétrico": MODE_PARAMETRIC,
                 "No paramétrico": MODE_NONPARAMETRIC}
        kind = st.radio("Tipo de gráfica", ["barras", "cajas"], horizontal=True,
                        format_func=lambda k: "Barras (media ± SEM) + puntos" if k == "barras" else "Cajas (mediana, RIC) + puntos")
        show_ns = st.checkbox("Mostrar también las comparaciones no significativas (ns)", value=False)
        only_meaningful = st.checkbox("Mostrar en la gráfica solo las comparaciones de un único factor",
                                      value=use_treatment,
                                      help="Oculta corchetes cruzados como WT·Agua vs KO·DSS. La estadística no cambia.")
        ends = data.endpoints[data.endpoints["grupo"].isin(groups)]
        for var in variables:
            st.divider()
            st.subheader(core.label(var))
            default_mode = 2 if var == "score_histologico" else 0
            mode_label = st.selectbox("Test", list(modes), index=default_mode, key=f"mode_{var}",
                                      help="El score histológico es una escala ordinal: se recomienda no paramétrico.")
            res = compare_groups(ends, var, "grupo", groups, modes[mode_label])
            ph = res.posthoc
            if only_meaningful and not ph.empty:
                keep = set(core.meaningful_pairs(groups))
                ph = ph[[(a, b) in keep or (b, a) in keep for a, b in zip(ph["grupo_A"], ph["grupo_B"])]]
            g_present = [g for g in groups if g in set(ends.dropna(subset=[var])["grupo"])]
            fig = plots.bar_points(ends, var, "grupo", g_present, ylabel=core.label(var), posthoc=ph,
                                   show_ns=show_ns, kind=kind)
            left, right = st.columns([2, 3])
            with left:
                st.pyplot(fig, use_container_width=False)
            FIGS[f"final_{safe_name(var)}"] = fig
            with right:
                if res.test == "ninguno":
                    st.warning(" ".join(res.warnings))
                else:
                    verdict = "significativo" if res.p < 0.05 else "no significativo"
                    st.markdown(f"**{res.test}**: p = {format_p(res.p)} ({verdict})")
                    st.caption(res.reason)
                    if res.posthoc_method and len(g_present) > 2:
                        st.markdown(f"Post-hoc: **{res.posthoc_method}**")
                    show_table(res.posthoc)
                    for w in res.warnings:
                        st.caption(f"ℹ️ {w}")
            with st.expander("Descriptivos y supuestos"):
                show_table(res.descriptives)
                show_table(res.assumptions)
            name = safe_name(var)[:18]
            TABLES[f"{name}_test"] = res.summary_table()
            TABLES[f"{name}_posthoc"] = res.posthoc
            TABLES[f"{name}_descriptivos"] = res.descriptives
            TABLES[f"{name}_supuestos"] = res.assumptions

            factorial = (use_treatment and ends["genotipo"].nunique() >= 2
                         and ends.get("tratamiento", pd.Series(dtype=str)).nunique() >= 2)
            if factorial:
                with st.expander("ANOVA de dos vías: genotipo × tratamiento"):
                    st.caption("Responde a: ¿el efecto del tratamiento depende del genotipo? (fila de interacción). "
                               "Es paramétrico: úsalo solo si los datos son aproximadamente normales.")
                    try:
                        tw = two_way_anova(ends, var, "genotipo", "tratamiento")
                        show_table(tw)
                        TABLES[f"{name}_ANOVA_2vias"] = tw
                    except Exception as exc:  # noqa: BLE001
                        st.caption(f"No se pudo calcular: {exc}")

with tabs["💾 Exportar"]:
    st.markdown("Descarga todas las gráficas y tablas generadas con la configuración actual.")
    formats = st.multiselect("Formatos de las gráficas", list(plots.EXPORT_FORMATS),
                             default=["PNG (300 dpi)", "SVG (editable)"])
    prefix = st.text_input("Nombre del análisis (prefijo de los archivos)", value=f"DSS_{date.today():%Y%m%d}")
    excel = tables_to_excel(TABLES)
    st.download_button("⬇️ Descargar tablas (Excel)", excel, file_name=f"{safe_name(prefix)}_tablas.xlsx")
    if st.button("Preparar ZIP con gráficas y tablas"):
        with st.spinner("Generando archivos..."):
            files = {f"{safe_name(prefix)}/tablas.xlsx": excel}
            for name, fig in FIGS.items():
                for f in formats:
                    ext = plots.EXPORT_FORMATS[f]
                    files[f"{safe_name(prefix)}/figuras/{name}.{ext}"] = plots.fig_to_bytes(fig, ext)
            st.session_state["zip"] = build_zip(files)
            st.session_state["zip_name"] = f"{safe_name(prefix)}.zip"
    if "zip" in st.session_state:
        st.download_button("⬇️ Descargar ZIP", st.session_state["zip"], file_name=st.session_state["zip_name"],
                           type="primary")
    st.caption(f"{len(FIGS)} gráficas y {len(TABLES)} tablas. Guarda los resultados de datos reales fuera del "
               "repositorio o en la carpeta `resultados/` (excluida de Git).")

with tabs["❓ Ayuda estadística"]:
    st.markdown(
        """
**Curvas de peso y DAI (medidas repetidas en el mismo ratón)**
- *ANOVA de dos vías de medidas repetidas* (grupo entre sujetos × día dentro de sujetos), equivalente al
  *two-way RM ANOVA* de GraphPad Prism. Solo usa ratones con datos **todos** los días seleccionados.
  Si no se cumple la esfericidad, usa la p con corrección de **Greenhouse-Geisser**.
- *Modelo lineal mixto* (ratón como efecto aleatorio): equivalente al *mixed-effects model* de Prism. Usa todos
  los datos aunque falten días (ratones sacrificados antes por punto final humanitario). **Es la opción
  recomendada** cuando hay datos ausentes.
- Lo más importante suele ser la **interacción Grupo × Día**: indica que las curvas evolucionan de forma distinta.
- *Post-hoc por día*: compara pares de grupos en cada día, corrigiendo por el número total de comparaciones.

**Puntos finales (un valor por ratón)**
- 2 grupos: t de Student (o de Welch si las varianzas difieren) · no paramétrico: U de Mann-Whitney.
- 3 o más grupos: ANOVA + Tukey (o ANOVA de Welch + Games-Howell) · no paramétrico: Kruskal-Wallis + Dunn.
- El **score histológico** es ordinal (puntuaciones enteras): lo habitual es usar tests **no paramétricos**.
- Con diseño genotipo × tratamiento, el *ANOVA de dos vías* dice si el efecto del DSS depende del genotipo.

**Notación**: ns p ≥ 0.05 · * p < 0.05 · ** p < 0.01 · *** p < 0.001 · **** p < 0.0001.
Las barras de error son SEM (error estándar de la media).
        """
    )

plt.close("all")
