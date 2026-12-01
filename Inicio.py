"""Página de inicio de AppLabo.  Arranque:  streamlit run Inicio.py"""

import streamlit as st

from labapp import __version__

st.set_page_config(page_title="AppLabo", page_icon="🧪", layout="wide")

st.title("🧪 AppLabo")
st.caption(f"Análisis de resultados de laboratorio · versión {__version__}")

st.markdown(
    """
Elige un módulo en el **menú de la izquierda**.

| Módulo | Qué hace |
|---|---|
| **Colitis DSS** | % de peso respecto al día 0, curvas de peso y DAI (media ± SEM), ANOVA mixto / modelo mixto, comparación de longitud de colon, score histológico y otros puntos finales, exportación de gráficas y tablas. |

#### Cómo se usa
1. Prepara tu Excel con el mismo formato que el **Excel de ejemplo** (`examples/dss_ejemplo.xlsx`).
2. Guarda tus Excel reales en la carpeta **`data/`** del proyecto.
3. En el módulo, carga el Excel, revisa que las columnas se han reconocido bien y mira los resultados.
4. Descarga las gráficas (PNG, SVG, PDF, TIFF) y las tablas (Excel) en la pestaña **Exportar**.
"""
)

st.info(
    "🔒 **Privacidad.** La app se ejecuta solo en tu ordenador (`localhost`): los Excel que cargas no se "
    "envían a ningún servidor. La carpeta `data/` y cualquier Excel fuera de `examples/` están excluidos "
    "de Git, así que no se suben a GitHub."
)
