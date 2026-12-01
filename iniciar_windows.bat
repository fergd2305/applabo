@echo off
REM Abre AppLabo en Windows. Haz doble clic en este archivo.
REM La primera vez crea el entorno de Python e instala las librerias (tarda unos minutos).
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creando el entorno de Python...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo.
        echo ERROR: no se encuentra Python. Instalalo desde https://www.python.org/downloads/
        echo y marca la casilla "Add python.exe to PATH" durante la instalacion.
        pause
        exit /b 1
    )
)

if not exist ".venv\instalado.txt" (
    echo Instalando librerias, espera...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (pause & exit /b 1)
    echo ok > ".venv\instalado.txt"
)

if not exist "data" mkdir data

echo.
echo AppLabo se abrira en el navegador (http://localhost:8501).
echo Para cerrarla, cierra esta ventana.
".venv\Scripts\python.exe" -m streamlit run Inicio.py
pause
