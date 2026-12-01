"""Tests del lector de Excel en formato 'bloques por día' (formato del laboratorio).

Usan examples/dss_ejemplo_bloques.xlsx (datos inventados) y variantes generadas en el momento.
Si tienes tus Excel reales en data/ (ignorada por Git), test_real_files_in_data comprueba que se leen.
"""

import io
from pathlib import Path

import numpy as np
import openpyxl
import pytest

from labapp.modules.dss import blocks, core

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "dss_ejemplo_bloques.xlsx"


@pytest.fixture(scope="module")
def bd():
    return blocks.read_blocks(EXAMPLE)


def test_parse_day_labels():
    assert blocks.parse_day("Día 5\t\t\t\t") == 5
    assert blocks.parse_day("DIA 1") == 1
    assert blocks.parse_day("Dia -1") == -1
    assert blocks.parse_day("Day 0") == 0
    assert blocks.parse_day("D3") == 3
    assert blocks.parse_day("Diarrea") is None
    assert blocks.parse_day(5) is None


def test_weight_loss_scale():
    assert [blocks.weight_loss_score(x) for x in (-2, 0.9, 1, 4.9, 5, 9.9, 10, 19.9, 20, 35)] == \
        [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]


def test_sheets_and_structure(bd):
    read = {r.hoja: r for r in bd.reports}
    assert read["Control"].leida and read["Tratamiento X"].leida
    assert not read["LEEME"].leida  # hoja sin datos: se ignora con explicación
    assert read["Control"].ratones == 14 and read["Control"].huecos_vacios == 2
    assert "sin datos de peso: 4" in read["Control"].dias
    assert set(bd.time["dia"]) == {1, 2, 3, 5, 6, 7, 8}
    assert set(bd.time["tratamiento"]) == {"Control", "Tratamiento X"}
    assert bd.dss_last_day == 5
    assert set(bd.legend.values()) == {"muerto", "sacrificado"}


def test_rows_below_table_are_ignored(bd):
    # Las filas de 'Bebido/DSS/VOR' y las medias por genotipo no son ratones
    assert bd.time["genotipo"].isin(["BAMBI-WT", "BAMBI-KO"]).all()
    assert bd.time["numero"].astype(int).between(1, 7).all()


def test_dead_mice_values_are_ignored(bd):
    t = bd.time
    dead = t[(t["raton"] == "Control / BAMBI-KO / 3") & (t["dia"] >= 6)]
    assert (dead["estado"] == "muerto").all() and len(dead) == 3
    long_default = blocks.to_long(bd)
    m = long_default[long_default["raton"] == "Control / BAMBI-KO / 3"]
    assert m["dia"].max() == 5  # los días 6-8 (copiados) no se usan
    long_keep = blocks.to_long(bd, use_dead_values=True)
    assert long_keep[long_keep["raton"] == "Control / BAMBI-KO / 3"]["dia"].max() == 8


def test_endpoints(bd):
    e = bd.endpoints
    assert "longitud_colon" in e.columns
    assert e.loc[e["raton"] == "Control / BAMBI-KO / 3", "longitud_colon"].isna().all()  # muerto
    assert e["longitud_colon"].notna().sum() == 26


def test_dai_and_percent_weight(bd):
    d = core.prepare_blocks(bd)
    t = d.time
    assert np.allclose(t.loc[t["dia"] == 1, "peso_pct"], 100)
    ok = t.dropna(subset=["dai"])
    expected = (ok["heces"] + ok["sangre"] + ok["valoracion_usada"]) / 3
    assert np.allclose(ok["dai"], expected)
    # 'Tratamiento X' tiene la valoración vacía el día 3: se calcula con la escala
    d3 = t[(t["tratamiento"] == "Tratamiento X") & (t["dia"] == 3)]
    assert d3["valoracion"].isna().all() and d3["valoracion_usada"].notna().all()
    zero = core.prepare_blocks(bd, impute_weight_score=False).time
    assert (zero.loc[zero.index.isin(d3.index), "valoracion_usada"] == 0).all()
    assert bd.scale_agreement[0] == bd.scale_agreement[1] > 100
    assert core.default_group_order(d.groups)[0] == "BAMBI-WT · Control"


def _modified(edit) -> bytes:
    wb = openpyxl.load_workbook(EXAMPLE)
    edit(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_copied_day_is_detected_and_excluded():
    def copy_day3_to_day4(wb):
        ws = wb["Tratamiento X"]
        # Día 3 empieza en la columna 15 (O) y el día 4 en la 21 (U): peso, heces, sangre
        for r in range(7, 23):
            for k in range(3):
                ws.cell(r, 21 + k).value = ws.cell(r, 15 + k).value
    bd = blocks.read_blocks(_modified(copy_day3_to_day4))
    assert ("Tratamiento X", 4) in bd.suspicious_days
    d = core.prepare_blocks(bd, exclude_days=bd.suspicious_days)
    assert not ((d.time["tratamiento"] == "Tratamiento X") & (d.time["dia"] == 4)).any()


def test_unmarked_dead_mouse_warning():
    def carry_forward(wb):
        ws = wb["Control"]  # BAMBI-WT nº 1 (fila 7): mismo peso los días 6, 7 y 8
        for c in (39, 45):
            ws.cell(7, c).value = ws.cell(7, 33).value
    bd = blocks.read_blocks(_modified(carry_forward))
    assert any("Control / BAMBI-WT / 1" in m and "mismo peso" in m for m in bd.messages)


def test_genotype_only_in_first_row_and_no_merges():
    def unmerge(wb):
        ws = wb["Control"]
        for rng in list(ws.merged_cells.ranges):
            ws.unmerge_cells(str(rng))
    bd = blocks.read_blocks(_modified(unmerge))
    c = bd.time[bd.time["hoja"] == "Control"]
    assert set(c["genotipo"]) == {"BAMBI-WT", "BAMBI-KO"}
    assert set(c["dia"]) == {1, 2, 3, 5, 6, 7, 8}


def test_unknown_layout_is_reported():
    wb = openpyxl.Workbook()
    wb.active["A1"] = "nada que ver"
    buf = io.BytesIO()
    wb.save(buf)
    bd = blocks.read_blocks(buf.getvalue())
    assert not bd.ok and bd.reports[0].motivo


REAL = sorted((ROOT / "data").glob("**/*.xlsx")) if (ROOT / "data").exists() else []


@pytest.mark.skipif(not REAL, reason="No hay Excel reales en data/ (normal en GitHub)")
@pytest.mark.parametrize("path", REAL, ids=[p.name for p in REAL])
def test_real_files_in_data(path):
    """Tus Excel de data/ se pueden leer (solo se ejecuta en tu ordenador)."""
    sheets = core.read_workbook(path)
    if core.is_table_format(sheets):
        return
    bd = blocks.read_blocks(path)
    assert bd.ok, [r.motivo for r in bd.reports]
    d = core.prepare_blocks(bd, exclude_days=bd.suspicious_days)
    assert d.time["peso_pct"].notna().any()
