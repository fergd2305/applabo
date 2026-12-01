"""Prueba la interfaz completa con el simulador de Streamlit (sin abrir el navegador)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def test_home_page_runs():
    at = AppTest.from_file(str(ROOT / "Inicio.py")).run(timeout=60)
    assert not at.exception
    assert "AppLabo" in at.title[0].value


def test_dss_page_with_example_runs():
    at = AppTest.from_file(str(ROOT / "pages" / "1_Colitis_DSS.py")).run(timeout=180)
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    # Las tres partes de resultados se han generado
    md = " ".join(m.value for m in at.markdown)
    assert "Modelo lineal mixto" in md
    assert "Kruskal-Wallis" in md  # score histológico, no paramétrico por defecto
    # Cambiar a peso en gramos y quitar un grupo no rompe nada
    at.radio(key="peso_var").set_value("Peso en gramos").run(timeout=180)
    assert not at.exception, at.exception
    ms = at.multiselect[0]
    ms.set_value(ms.value[1::2]).run(timeout=180)  # solo los 2 grupos DSS
    assert not at.exception, at.exception
    md = " ".join(m.value for m in at.markdown)
    assert "U de Mann-Whitney" in md


def test_export_zip():
    at = AppTest.from_file(str(ROOT / "pages" / "1_Colitis_DSS.py")).run(timeout=180)
    btn = [b for b in at.button if "ZIP" in b.label][0]
    btn.click().run(timeout=180)
    assert not at.exception, at.exception
    assert len(at.session_state["zip"]) > 10_000
