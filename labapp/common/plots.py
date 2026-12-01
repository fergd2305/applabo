"""Gráficas compartidas (matplotlib), con un estilo sobrio apto para tesis/artículos."""

from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")  # sin ventana: dibujamos a memoria

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# Paleta apta para daltónicos (Okabe-Ito). El primer grupo (normalmente WT) en negro.
PALETTE = ["#000000", "#D55E00", "#0072B2", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#F0E442"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]

EXPORT_FORMATS = {"PNG (300 dpi)": "png", "SVG (editable)": "svg", "PDF (vectorial)": "pdf", "TIFF (300 dpi)": "tiff"}


def apply_style(font_size: int = 11) -> None:
    plt.rcParams.update(
        {
            "font.size": font_size,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.linewidth": 1.0,
            "xtick.major.width": 1.0,
            "ytick.major.width": 1.0,
            "legend.frameon": False,
            "savefig.bbox": "tight",
            "svg.fonttype": "none",  # texto editable en Illustrator/Inkscape
            "pdf.fonttype": 42,
        }
    )


def group_styles(groups: list[str]) -> dict[str, dict]:
    return {g: {"color": PALETTE[i % len(PALETTE)], "marker": MARKERS[i % len(MARKERS)]}
            for i, g in enumerate(groups)}


def fig_to_bytes(fig: plt.Figure, fmt: str, dpi: int = 300) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format=fmt, dpi=dpi)
    return buf.getvalue()


def line_mean_sem(
    summary: pd.DataFrame,
    x: str,
    group: str,
    mean: str = "media",
    sem: str = "SEM",
    groups: list[str] | None = None,
    xlabel: str = "",
    ylabel: str = "",
    title: str = "",
    stars: dict | None = None,
    figsize: tuple[float, float] = (5.0, 3.8),
    hline: float | None = None,
    shade: tuple[float, float, str] | None = None,
) -> plt.Figure:
    """Curvas media ± SEM por grupo. `stars` = {valor_x: texto} se dibuja encima.
    `shade` = (desde, hasta, texto) sombrea un periodo (p. ej. la administración de DSS)."""
    apply_style()
    groups = groups or list(pd.unique(summary[group]))
    styles = group_styles(groups)
    fig, ax = plt.subplots(figsize=figsize)
    if shade is not None:
        ax.axvspan(shade[0], shade[1], color="0.92", zorder=0, lw=0)
        ax.text((shade[0] + shade[1]) / 2, 1.0, shade[2], transform=ax.get_xaxis_transform(), ha="center",
                va="bottom", fontsize=9, color="0.35")
    if hline is not None:
        ax.axhline(hline, color="0.7", lw=0.8, ls="--", zorder=0)
    for g in groups:
        d = summary[summary[group] == g].sort_values(x)
        if d.empty:
            continue
        st = styles[g]
        n_txt = f" (n={int(d['n'].max())})" if "n" in d else ""
        ax.errorbar(d[x], d[mean], yerr=d[sem].fillna(0), label=f"{g}{n_txt}", color=st["color"],
                    marker=st["marker"], markersize=5, lw=1.5, capsize=3, elinewidth=1,
                    markerfacecolor="white" if groups.index(g) % 2 else st["color"])
    if stars:
        top = (summary[mean] + summary[sem].fillna(0)).groupby(summary[x]).max()
        span = (summary[mean] + summary[sem].fillna(0)).max() - (summary[mean] - summary[sem].fillna(0)).min()
        for xv, txt in stars.items():
            if txt and txt != "ns" and xv in top.index:
                ax.text(xv, top[xv] + 0.04 * span, txt, ha="center", va="bottom", fontsize=11)
    days = sorted(summary[x].unique())
    if len(days) <= 15:
        ax.set_xticks(days)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)
    if len(groups) > 4:  # muchas curvas: leyenda fuera del gráfico
        ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1), fontsize=8)
    else:
        ax.legend(loc="best", fontsize=9)
    fig.tight_layout()
    return fig


def individual_lines(
    df: pd.DataFrame,
    x: str,
    y: str,
    subject: str,
    group: str,
    groups: list[str],
    xlabel: str = "",
    ylabel: str = "",
) -> plt.Figure:
    """Una línea por animal, en paneles por grupo (útil para detectar errores de entrada de datos)."""
    apply_style(font_size=9)
    styles = group_styles(groups)
    ncol = min(4, len(groups))
    nrow = int(np.ceil(len(groups) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.0 * ncol, 2.6 * nrow), sharex=True, sharey=True, squeeze=False)
    for ax, g in zip(axes.flat, groups):
        d = df[df[group] == g]
        for _, m in d.groupby(subject):
            m = m.sort_values(x)
            ax.plot(m[x], m[y], color=styles[g]["color"], lw=0.9, alpha=0.8, marker=".", ms=3)
            ax.annotate(str(m[subject].iloc[0]), (m[x].iloc[-1], m[y].iloc[-1]), fontsize=6, color="0.4",
                        xytext=(2, 0), textcoords="offset points")
        ax.set_title(f"{g} (n={d[subject].nunique()})", fontsize=9)
    for ax in axes.flat[len(groups):]:
        ax.set_visible(False)
    for ax in axes[-1]:
        ax.set_xlabel(xlabel)
    for ax in axes[:, 0]:
        ax.set_ylabel(ylabel)
    fig.tight_layout()
    return fig


def bar_points(
    df: pd.DataFrame,
    value: str,
    group: str,
    groups: list[str],
    ylabel: str = "",
    title: str = "",
    posthoc: pd.DataFrame | None = None,
    show_ns: bool = False,
    kind: str = "barras",
    figsize: tuple[float, float] | None = None,
    seed: int = 0,
) -> plt.Figure:
    """Barras (media ± SEM) o cajas, con los puntos individuales y corchetes de significación."""
    apply_style()
    styles = group_styles(groups)
    figsize = figsize or (1.2 + 0.9 * len(groups), 3.8)
    fig, ax = plt.subplots(figsize=figsize)
    rng = np.random.default_rng(seed)
    xs = np.arange(len(groups))
    ymax = -np.inf
    ymin = np.inf
    for i, g in enumerate(groups):
        y = df.loc[df[group] == g, value].dropna().to_numpy(dtype=float)
        if len(y) == 0:
            continue
        color = styles[g]["color"]
        if kind == "cajas":
            ax.boxplot(y, positions=[i], widths=0.55, showfliers=False, medianprops={"color": color, "lw": 2},
                       boxprops={"color": color}, whiskerprops={"color": color}, capprops={"color": color})
            top = y.max()
        else:
            m = y.mean()
            s = y.std(ddof=1) / np.sqrt(len(y)) if len(y) > 1 else 0
            ax.bar(i, m, width=0.6, color=color, alpha=0.25, edgecolor=color, lw=1.2)
            ax.errorbar(i, m, yerr=s, color=color, capsize=5, lw=1.5)
            top = max(m + s, y.max())
        ax.scatter(i + rng.uniform(-0.15, 0.15, len(y)), y, s=22, color=color, edgecolor="white", lw=0.5, zorder=3)
        ymax = max(ymax, top)
        ymin = min(ymin, y.min())

    if posthoc is not None and not posthoc.empty and np.isfinite(ymax):
        rows = posthoc if show_ns else posthoc[posthoc["p_ajustado"] < 0.05]
        span = ymax - min(0, ymin) if kind == "barras" else ymax - ymin
        step = 0.09 * (span or 1)
        level = ymax + step * 0.6
        pos = {g: i for i, g in enumerate(groups)}
        rows = rows.assign(_w=[abs(pos.get(a, 0) - pos.get(b, 0)) for a, b in zip(rows["grupo_A"], rows["grupo_B"])])
        for _, r in rows.sort_values("_w").iterrows():
            if r["grupo_A"] not in pos or r["grupo_B"] not in pos:
                continue
            x1, x2 = sorted((pos[r["grupo_A"]], pos[r["grupo_B"]]))
            ax.plot([x1, x1, x2, x2], [level, level + step * 0.25, level + step * 0.25, level], color="black", lw=1)
            label = r.get("significación") or ""
            ax.text((x1 + x2) / 2, level + step * 0.3, label, ha="center", va="bottom",
                    fontsize=10 if label != "ns" else 8)
            level += step
        ax.set_ylim(top=level + step * 0.3)

    if kind == "barras" and ymin >= 0:
        ax.set_ylim(bottom=0)
    ax.set_xticks(xs)
    ax.set_xticklabels(groups, rotation=30 if len(groups) > 2 else 0, ha="right" if len(groups) > 2 else "center")
    ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return fig
