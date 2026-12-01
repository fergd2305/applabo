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
from labapp.modules.dss import blocks, core, curves

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"
EXAMPLES = {
    "Formato del laboratorio: bloques por día, una hoja por tratamiento": EXAMPLES_DIR / "dss_ejemplo_bloques.xlsx",
    "Formato tabla: una fila por ratón y día": EXAMPLES_DIR / "dss_ejemplo.xlsx",
}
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
    st.dataframe(view, hide_index=True, width="stretch", **kw)


@st.cache_data(show_spinner=False)
def load(content: bytes) -> dict[str, pd.DataFrame]:
    return core.read_workbook(io.BytesIO(content))


@st.cache_data(show_spinner="Leyendo el Excel...")
def load_blocks(content: bytes) -> blocks.BlockData:
    return blocks.read_blocks(content)


def keep_valid(key: str, options: list, default: list) -> None:
    """Si cambian las opciones (otro Excel), vuelve a la selección por defecto en vez de dejarla vacía."""
    sig = f"_{key}_options"
    if st.session_state.get(sig) != list(options):
        st.session_state[sig] = list(options)
        st.session_state[key] = list(default)


def column_selector(label: str, columns: list[str], guess: str | None, key: str, required: bool) -> str | None:
    options = ([] if required else [NONE]) + columns
    idx = options.index(guess) if guess in options else 0
    choice = st.selectbox(label, options, index=idx, key=key)
    return None if choice == NONE else choice


# ---------------------------------------------------------------- 1. Cargar datos
st.header("1. Cargar datos")
c1, c2 = st.columns([2, 1])
with c1:
    upload = st.file_uploader("Excel con los datos del experimento (.xlsx)", type=["xlsx"])
with c2:
    use_example = st.toggle("Usar un Excel de ejemplo (datos inventados)", value=upload is None)
    example_name = st.selectbox("Ejemplo / plantilla", list(EXAMPLES), disabled=not use_example, key="ejemplo")
    st.download_button("⬇️ Descargar esta plantilla", EXAMPLES[example_name].read_bytes(),
                       file_name=EXAMPLES[example_name].name,
                       help="Úsala como plantilla para tus datos.")

if upload is not None and not use_example:
    content, source = upload.getvalue(), upload.name
elif use_example:
    content, source = EXAMPLES[example_name].read_bytes(), f"{EXAMPLES[example_name].name} (datos inventados)"
else:
    st.info("Carga un Excel o activa el ejemplo para empezar.")
    st.stop()

try:
    sheets = load(content)
except Exception as exc:  # noqa: BLE001
    st.error(f"No se pudo leer el Excel: {exc}")
    st.stop()
if sheets and core.is_table_format(sheets):
    fmt = "tabla"
else:
    block_data = load_blocks(content)
    if not block_data.ok:
        st.error("No se ha reconocido el formato del Excel. Se aceptan dos formatos (descarga las plantillas):")
        st.markdown("- **Bloques por día**: una hoja por tratamiento, una fila 'Día 1, Día 2…' y debajo "
                    "'Peso, Heces, Sangre…' para cada día.\n- **Tabla**: una fila por ratón y día con columnas "
                    "Ratón, Genotipo, Día, Peso.")
        show_table(pd.DataFrame([r.__dict__ for r in block_data.reports]))
        st.stop()
    fmt = "bloques"
st.success(f"Archivo: **{source}** · formato: **{'bloques por día' if fmt == 'bloques' else 'tabla'}** · "
           f"hojas: {', '.join(sheets) if fmt == 'tabla' else ', '.join(r.hoja for r in block_data.reports)}")

# ---------------------------------------------------------------- 2. Lectura
st.header("2. Lectura del Excel")
if fmt == "bloques":
    rep = pd.DataFrame([r.__dict__ for r in block_data.reports]).rename(columns={
        "hoja": "hoja", "leida": "leída", "motivo": "observaciones", "genotipos": "genotipos", "ratones": "ratones",
        "dias": "días con datos", "variables": "variables diarias", "puntos_finales": "puntos finales",
        "huecos_vacios": "filas vacías"})
    rep["leída"] = rep["leída"].map({True: "✅", False: "❌ (ignorada)"})
    st.markdown("**Qué se ha leído de cada hoja** (cada hoja leída = un tratamiento). Compruébalo con tu Excel:")
    show_table(rep)
    if block_data.messages:
        with st.expander(f"⚠️ Avisos sobre los datos ({len(block_data.messages)}): revísalos", expanded=True):
            for m in block_data.messages:
                st.markdown(f"- {m}")

    st.markdown("**Opciones de lectura**")
    o1, o2 = st.columns(2)
    with o1:
        legend_txt = ", ".join(sorted(set(block_data.legend.values()))) or "ninguna"
        use_dead = st.checkbox("Usar los valores de las celdas marcadas como muerto/sacrificado", value=False,
                               help=f"Leyendas de color encontradas: {legend_txt}. Esas celdas suelen ser copias del "
                                    "último día vivo, por eso por defecto NO se usan.")
        day_opts = {f"{h} · día {d:g}": (h, d) for h, d in
                    sorted({(h, d) for h, d in zip(block_data.time["hoja"], block_data.time["dia"])})}
        default_ex = [k for k, v in day_opts.items() if v in block_data.suspicious_days]
        keep_valid("excluir_dias", list(day_opts), default_ex)
        ex_days = st.multiselect("Excluir días de una hoja (p. ej. días copiados)", list(day_opts),
                                 key="excluir_dias")
    with o2:
        agree, total = block_data.scale_agreement
        impute = st.radio(
            "Si la 'Valoración pérdida de peso' está vacía",
            ["Calcularla con la escala estándar", "Contarla como 0 (lo que hace la fórmula del Excel)"],
            help=blocks.DAI_SCALE_TEXT, key="imputar").startswith("Calcular")
        if total:
            st.caption(f"Escala estándar ({blocks.DAI_SCALE_TEXT}): coincide con tus valoraciones en "
                       f"{agree} de {total} casos ({agree / total:.0%}).")
        all_days = sorted(block_data.time["dia"].unique())
        baseline_day = st.selectbox("Día basal para el % de peso", all_days, index=0,
                                    format_func=lambda d: f"Día {d:g}")
    use_treatment = True
    fallback = False
    data = core.prepare_blocks(block_data, use_dead, [day_opts[k] for k in ex_days], use_treatment,
                               baseline_day, fallback, impute)
else:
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
        time_map: dict[str, str | None] = {}
        labels = {"raton": "Ratón *", "genotipo": "Genotipo *", "tratamiento": "Grupo / tratamiento",
                  "dia": "Día *", "peso": "Peso *", "dai": "DAI", "heces": "Heces", "sangre": "Sangre",
                  "valoracion": "Valoración pérdida de peso"}
        keys = list(labels)
        for row_keys in (keys[:5], keys[5:]):
            for col, key in zip(st.columns(5), row_keys):
                with col:
                    time_map[key] = column_selector(labels[key], tcols, tguess[key], f"t_{key}",
                                                    required=key in core.REQUIRED_TIME)

        end_map = None
        if end_sheet:
            ecols = [str(c) for c in sheets[end_sheet].columns]
            eguess = guess_columns(ecols, core.END_SYNONYMS)
            st.markdown("**Puntos finales** (el resto de columnas numéricas también se podrán analizar)")
            elabels = {"raton": "Ratón *", "genotipo": "Genotipo", "tratamiento": "Grupo / tratamiento",
                       "longitud_colon": "Longitud de colon", "score_histologico": "Score histológico"}
            end_map = {}
            for col, key in zip(st.columns(5), elabels):
                with col:
                    end_map[key] = column_selector(elabels[key], ecols, eguess[key], f"e_{key}",
                                                   required=key == "raton")

        st.markdown("**Opciones**")
        o1, o2, o3 = st.columns(3)
        use_treatment = o1.checkbox("Formar grupos con genotipo · tratamiento",
                                    value=bool(time_map.get("tratamiento")),
                                    disabled=not time_map.get("tratamiento"),
                                    help="Si lo desactivas, los grupos son solo los genotipos.")
        baseline_day = o2.number_input("Día basal para el % de peso", value=0.0, step=1.0)
        fallback = o3.checkbox("Si falta el día basal, usar el primer día con peso", value=False)
    try:
        data = core.prepare(sheets, time_sheet, time_map, end_sheet, end_map, use_treatment, baseline_day,
                            fallback)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()

for msg in data.messages:
    st.warning(msg)

with st.expander("Ver datos procesados (tabla larga: una fila por ratón y día)"):
    st.dataframe(data.time, hide_index=True, width="stretch")
    if not data.endpoints.empty:
        st.dataframe(data.endpoints, hide_index=True, width="stretch")

# ---------------------------------------------------------------- 3. Grupos
st.header("3. Grupos")
keep_valid("excluir_ratones", sorted(data.time["raton"].unique()), [])
excluded = st.multiselect("Excluir ratones de todos los análisis (opcional)", sorted(data.time["raton"].unique()),
                          key="excluir_ratones",
                          help="Por ejemplo, un ratón con un error de registro o un outlier justificado. "
                               "Anota el motivo en tu cuaderno.")
data = core.exclude(data, excluded)
TABLES["datos_seguimiento"] = data.time
if not data.endpoints.empty:
    TABLES["datos_puntos_finales"] = data.endpoints
default_order = core.default_group_order(data.groups)
keep_valid("grupos", default_order, default_order)
groups = st.multiselect("Grupos a incluir (el orden de selección es el orden en las gráficas)",
                        default_order, key="grupos")
if len(groups) < 2:
    st.warning("Selecciona al menos 2 grupos.")
    st.stop()
n_per_group = data.time[data.time["grupo"].isin(groups)].groupby("grupo")["raton"].nunique().reindex(groups)
st.caption("Ratones por grupo: " + " · ".join(f"**{g}**: {n}" for g, n in n_per_group.items()))

pair_labels = {f"{a}  vs  {b}": (a, b) for a, b in core.meaningful_pairs(groups)}
all_pairs = {f"{a}  vs  {b}": (a, b) for a, b in itertools.combinations(groups, 2)}

# ---------------------------------------------------------------- 4. Resultados
st.header("4. Resultados")
all_days_data = sorted(data.time["dia"].unique())
d1, d2 = st.columns([1, 2])
shade_on = d1.checkbox("Sombrear el periodo de DSS en las curvas", value=data.dss_last_day is not None)
dss_period = None
if shade_on:
    dss_period = d2.select_slider("Periodo de DSS (días)", options=all_days_data,
                            value=(all_days_data[0], data.dss_last_day if data.dss_last_day in all_days_data
                                   else all_days_data[-1]), format_func=lambda d: f"{d:g}")
    if data.dss_last_day is not None:
        d2.caption(f"Detectado en el Excel: último día de DSS = día {data.dss_last_day:g}.")
tab_names = ["📉 Peso", "🩸 DAI y puntuaciones", "📏 Puntos finales", "💾 Exportar", "❓ Ayuda estadística"]
if not data.score_vars:
    tab_names.remove("🩸 DAI y puntuaciones")
tabs = dict(zip(tab_names, st.tabs(tab_names)))


def render_curve(value: str, ylabel: str, key: str, hline: float | None = None) -> None:
    sub = data.time[data.time["grupo"].isin(groups)].dropna(subset=[value])
    days_all = sorted(sub["dia"].unique())
    # Días con datos en TODOS los grupos (si un día falta en un grupo, el ANOVA excluiría a todos sus ratones)
    common = [d for d in days_all if sub.loc[sub["dia"] == d, "grupo"].nunique() == len(groups)]
    c1, c2, c3 = st.columns([2, 1, 1])
    default_days = [d for d in common if not (value == "peso_pct" and d == baseline_day)]
    keep_valid(f"{key}_days", days_all + ["|"] + default_days, default_days)
    days = c1.multiselect("Días incluidos en la estadística", days_all, key=f"{key}_days",
                          format_func=lambda d: f"{d:g}",
                          help="Por defecto: los días con datos en todos los grupos, sin el día basal del % de "
                               "peso (vale 100 en todos los ratones).")
    missing_days = [d for d in days_all if d not in common]
    if missing_days:
        c1.caption(f"Días sin datos en algún grupo (no seleccionados por defecto): "
                   f"{', '.join(f'{d:g}' for d in missing_days)}.")
    padjust = c2.selectbox("Corrección múltiple (post-hoc)", list(curves.PADJUST), key=f"{key}_padj")
    parametric = c3.radio("Post-hoc por día", ["t de Welch", "Mann-Whitney"], key=f"{key}_par",
                          horizontal=True) == "t de Welch"
    default_pairs = list(pair_labels)
    keep_valid(f"{key}_pairs", list(all_pairs), default_pairs)
    chosen = st.multiselect("Comparaciones post-hoc", list(all_pairs), key=f"{key}_pairs",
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

    shade = (dss_period[0], dss_period[1], "DSS") if dss_period else None
    fig = plots.line_mean_sem(summary, "dia", "grupo", groups=groups, xlabel="Día", ylabel=ylabel,
                              stars=stars, hline=hline, shade=shade,
                              figsize=(6.6, 3.8) if len(groups) > 4 else (5.0, 3.8))
    left, right = st.columns([3, 2])
    with left:
        st.pyplot(fig, width="content")
        if stars:
            st.caption(f"Asteriscos: {star_choice} ({padjust}). * p<0.05, ** p<0.01, *** p<0.001, **** p<0.0001.")
    FIGS[f"{key}_curva"] = fig
    with right:
        st.markdown("**Media ± SEM por día**")
        wide = summary.assign(txt=summary.apply(lambda r: f"{r['media']:.2f} ± {r['SEM']:.2f} (n={r['n']})", axis=1))
        st.dataframe(wide.pivot(index="dia", columns="grupo", values="txt"), width="stretch")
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

if "🩸 DAI y puntuaciones" in tabs:
    with tabs["🩸 DAI y puntuaciones"]:
        score_labels = {"dai": "DAI", "heces": "Heces", "sangre": "Sangre", "valoracion_usada": "Valoración peso"}
        var = st.radio("Variable", data.score_vars, horizontal=True, format_func=score_labels.get, key="score_var")
        if var == "dai" and "heces" in data.time:
            st.caption("DAI = (heces + sangre + valoración de pérdida de peso) / 3, cada componente de 0 a 4.")
        render_curve(var, core.label("valoracion" if var == "valoracion_usada" else var), var)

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
                st.pyplot(fig, width="content")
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
