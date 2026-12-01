#!/bin/bash
# Abre AppLabo en Mac. Haz doble clic en este archivo.
# La primera vez crea el entorno de Python e instala las librerías (tarda unos minutos).
cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "Creando el entorno de Python..."
    if ! python3 -m venv .venv; then
        echo
        echo "ERROR: no se encuentra Python 3. Instálalo desde https://www.python.org/downloads/"
        read -r -p "Pulsa Intro para cerrar."
        exit 1
    fi
fi

if [ ! -f ".venv/instalado.txt" ]; then
    echo "Instalando librerías, espera..."
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt || { read -r -p "Error. Pulsa Intro."; exit 1; }
    echo ok > .venv/instalado.txt
fi

mkdir -p data

echo
echo "AppLabo se abrirá en el navegador (http://localhost:8501)."
echo "Para cerrarla, pulsa Ctrl+C en esta ventana o ciérrala."
.venv/bin/python -m streamlit run Inicio.py
