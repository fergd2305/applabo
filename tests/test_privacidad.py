"""Comprueba que Git ignora los datos reales (el repositorio es público)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(),
                                reason="requiere git")


def ignored(path: str) -> bool:
    r = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT)
    return r.returncode == 0


@pytest.mark.parametrize("path", ["data/experimento.xlsx", "data/sub/x.csv", "mis_datos.xlsx", "otra/carpeta/r.csv",
                                  "resultados/DSS.zip", "figura.png", "data/LEEME.txt"])
def test_private_files_are_ignored(path):
    assert ignored(path), f"{path} NO está ignorado por .gitignore"


def test_example_is_not_ignored():
    assert not ignored("examples/dss_ejemplo.xlsx")


def test_no_tracked_data_outside_examples():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    risky = [f for f in files if f.lower().endswith((".xlsx", ".xls", ".csv", ".tsv"))
             and not f.startswith("examples/")]
    assert not risky, f"Ficheros de datos en Git: {risky}"
    assert not any(f.startswith("data/") for f in files)
