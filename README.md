# 🧪 AppLabo

Aplicación **local** para analizar los resultados de laboratorio de mi tesis. Se ejecuta en tu propio
ordenador y se usa desde el navegador. Está hecha en Python con [Streamlit](https://streamlit.io).

**Módulos disponibles**

| Módulo | Qué hace |
|---|---|
| 🐭 **Colitis DSS** | Carga un Excel con el peso diario (y el DAI) de ratones WT y knockout, calcula el % de peso respecto al día 0, dibuja curvas de media ± SEM por grupo, aplica un ANOVA de medidas repetidas y un modelo lineal mixto con post-hoc por día, compara la longitud de colon, el score histológico y otros puntos finales con el test adecuado, y exporta las gráficas (PNG/SVG/PDF/TIFF) y las tablas (Excel). |

> 🔒 **Privacidad de los datos**
> El repositorio es **público**, pero tus datos nunca salen de tu ordenador:
> - La app solo escucha en `localhost`: nadie más puede abrirla, ni siquiera desde tu misma red.
> - Los Excel que cargas no se envían a ningún servidor, y las estadísticas de uso de Streamlit están desactivadas.
> - Git **ignora** la carpeta `data/`, la carpeta `resultados/`, cualquier `.xlsx`/`.csv` fuera de `examples/` y las figuras exportadas.
>   El único Excel del repositorio es `examples/dss_ejemplo.xlsx`, con **datos inventados**.

---

## 1. Instalación (solo la primera vez)

### Paso 1 · Instalar Python

Necesitas **Python 3.11 o posterior** (recomendado: 3.12 o 3.13).

- **Windows**: descárgalo de <https://www.python.org/downloads/>. Al instalarlo, **marca la casilla
  "Add python.exe to PATH"** en la primera pantalla.
- **Mac**: descarga el instalador de <https://www.python.org/downloads/> y ábrelo. Al terminar, ejecuta
  el archivo *Install Certificates.command* que aparece en la carpeta de Python.

Para comprobar que está instalado, abre una terminal (Windows: tecla Windows → escribe `cmd`;
Mac: Spotlight → *Terminal*) y escribe:

```bash
python --version
```

En Mac, usa `python3 --version`.

### Paso 2 · Descargar AppLabo

- **Opción fácil**: en la página del repositorio en GitHub pulsa **Code → Download ZIP** y descomprímelo en una
  carpeta tuya, por ejemplo `Documentos/applabo`.
- **Con Git** (recomendado si vas a hacer cambios):

```bash
git clone https://github.com/fergd2305/applabo.git
```

---

## 2. Abrir la app

### Windows

Haz doble clic en **`iniciar_windows.bat`**.

### Mac

Haz doble clic en **`iniciar_mac.command`**.
- Si macOS dice que no puede abrirlo porque es de un desarrollador no identificado: haz clic derecho sobre el
  archivo → **Abrir** → **Abrir**.
- Si dice que no tienes permiso, abre la Terminal en la carpeta del proyecto y ejecuta una vez:

```bash
chmod +x iniciar_mac.command
```

La primera vez el lanzador tarda unos minutos porque crea un entorno de Python (`.venv`) e instala las librerías.
Las siguientes veces arranca en segundos. La app se abre en el navegador en <http://localhost:8501>.
Para cerrarla, cierra la ventana negra de la terminal.

<details>
<summary>Abrirla a mano desde la terminal (alternativa a los lanzadores)</summary>

Windows, desde la carpeta del proyecto:

```bash
py -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

```bash
streamlit run Inicio.py
```

En Mac es igual, pero con `python3 -m venv .venv` y `source .venv/bin/activate`.
Las siguientes veces solo tienes que activar el entorno y ejecutar `streamlit run Inicio.py`.
</details>

---

## 3. Uso del módulo de colitis por DSS

1. **Prepara el Excel** con uno de los dos formatos de abajo (también lo puedes descargar desde la app
   con el botón *Descargar plantilla de ejemplo*). **Guarda tus Excel reales en la carpeta `data/`.**
2. En la app, entra en **Colitis DSS** (menú de la izquierda), desactiva *Usar el Excel de ejemplo* y carga tu archivo.
3. En **2. Hojas y columnas**, comprueba que cada columna se ha reconocido bien. Si no, elígela a mano.
4. En **3. Grupos**, elige qué grupos incluir. El orden en que los selecciones será el orden en las gráficas.
5. Revisa los resultados en cada pestaña y descarga todo desde **💾 Exportar**.

### Formatos de Excel que entiende la app

La app reconoce el formato **sola** y muestra una tabla con lo que ha leído de cada hoja para que lo compruebes.

#### A) Formato del laboratorio: bloques por día (recomendado)

Es el formato de las hojas de seguimiento habituales. La plantilla es `examples/dss_ejemplo_bloques.xlsx`.

```
           |        Día 1         |              Día 2                  | ... |  Día 8  |
           | Peso Heces Sangre .. | Peso Heces Sangre Pérdida Valor. DAI| ... |   ...   | Longitud
BAMBI-WT 1 | 25.1   0     0       | 25.3  ...                           |     |         |   6.2
         2 | ...
BAMBI-KO 1 | ...
```

- **Cada hoja es un tratamiento** (Control, Neo-Met…). Las hojas sin datos de este tipo se ignoran.
- Cada día empieza en una columna **Peso**. El número de día se lee del rótulo **"Día N"** de encima, aunque esté
  en una celda combinada o desplazada.
- El **genotipo** puede estar en celdas combinadas o solo en la primera fila del grupo. Al lado va el **número de
  ratón**.
- Las columnas que hay detrás del último día (**Longitud**, etc.) son puntos finales.
- El **% de peso** se calcula respecto al primer día (normalmente el Día 1). El **DAI** se recalcula como
  (heces + sangre + valoración de pérdida de peso) / 3. Si la valoración está vacía, se calcula con la escala
  estándar (0: < 1 %, 1: 1–5 %, 2: 5–10 %, 3: 10–20 %, 4: > 20 %) o se cuenta como 0 (tú eliges).
- **Ratones muertos**: si las celdas están coloreadas con el color de una leyenda "Muertos" o "Sacrificados",
  esos días no se usan, porque suelen ser copias del último día vivo.
- Una nota con **"Último día DSS"** sirve para sombrear el periodo de DSS en las gráficas.
- La app avisa si un **día entero es copia del anterior**: se excluye por defecto. También avisa si un ratón tiene
  el **mismo peso los últimos días** sin estar marcado, por si es un ratón muerto sin marcar.
- Las tablas de medias, volúmenes bebidos y notas que haya debajo se ignoran.

#### B) Formato tabla: una fila por ratón y día

Plantilla: `examples/dss_ejemplo.xlsx`.

**Hoja `seguimiento`**: una fila por ratón y día.

| Ratón | Genotipo | Tratamiento | Día | Peso (g) | DAI | Heces | Sangre |
|---|---|---|---|---|---|---|---|
| M01 | WT | DSS 2.5% | 0 | 22.1 | 0 | 0 | 0 |

- Las columnas obligatorias son **Ratón, Genotipo, Día y Peso**. Las demás son opcionales.
- Las columnas pueden llamarse distinto (`Mouse ID`, `Day`, `Weight`…): la app reconoce muchos sinónimos y
  además las puedes elegir a mano.

**Hoja `puntos_finales`** (opcional): una fila por ratón, con longitud de colon, score histológico y cualquier
otra columna numérica (MPO, citoquinas, peso del bazo…).

> 💡 Si un Excel tuyo no se lee bien, guárdalo en `data/` y ejecuta `python -m pytest`: el test
> `test_real_files_in_data` comprueba todos tus Excel de `data/` (solo en tu ordenador, nunca se suben).

### Qué estadística se aplica

| Datos | Test |
|---|---|
| Curvas de peso y DAI | **ANOVA de dos vías de medidas repetidas** (grupo × día, con corrección de Greenhouse-Geisser). Solo usa los ratones que tienen datos todos los días. |
| | **Modelo lineal mixto** (ratón como efecto aleatorio). Usa todos los datos aunque falten días; es el recomendado si hay ratones sacrificados antes. |
| | **Post-hoc por día** (t de Welch o Mann-Whitney), con corrección de Holm, Šidák o Bonferroni. |
| Puntos finales, 2 grupos | t de Student, o t de Welch si las varianzas son distintas. No paramétrico: U de Mann-Whitney. |
| Puntos finales, 3 o más grupos | ANOVA + Tukey, o ANOVA de Welch + Games-Howell. No paramétrico: Kruskal-Wallis + Dunn (Holm). |
| Diseño genotipo × tratamiento | ANOVA de dos vías con interacción (tipo III). |

En modo **Automático**, la elección entre test paramétrico y no paramétrico se hace con Shapiro-Wilk (normalidad)
y Brown-Forsythe (igualdad de varianzas). El **score histológico** usa por defecto un test no paramétrico porque es
una escala ordinal. La pestaña **❓ Ayuda estadística** de la app lo explica con más detalle.

> ⚠️ La app te ayuda a analizar, pero la decisión estadística final es tuya y de tu director/a.
> Antes de publicar, comprueba que los tests coinciden con lo que usa tu grupo o con lo que piden las revistas.

---

## 4. Estructura del proyecto

```
applabo/
├── Inicio.py                 # página de inicio (arranque: streamlit run Inicio.py)
├── pages/
│   └── 1_Colitis_DSS.py      # interfaz del módulo DSS (cada archivo aquí = una página del menú)
├── labapp/
│   ├── common/               # piezas reutilizables por todos los módulos
│   │   ├── columns.py        #   reconocimiento de columnas del Excel
│   │   ├── stats.py          #   descriptivos y comparación de grupos
│   │   ├── plots.py          #   gráficas (curvas, barras + puntos, corchetes de significación)
│   │   └── export.py         #   exportar a Excel y ZIP
│   └── modules/
│       └── dss/              # lógica específica de DSS (sin interfaz)
│           ├── blocks.py     #   lector del formato de bloques por día
│           ├── core.py       #   formato tabla, % de peso, DAI, grupos
│           └── curves.py     #   estadística de las curvas
├── examples/                 # plantillas con datos INVENTADOS (bloques y tabla)
├── scripts/                  # generan las plantillas de ejemplo
├── tests/                    # pruebas automáticas
├── data/                     # ← TUS DATOS REALES (ignorada por Git, no se sube)
├── iniciar_windows.bat / iniciar_mac.command
└── requirements.txt
```

### Añadir un módulo nuevo (por ejemplo, citometría o qPCR)

1. Crea la lógica en `labapp/modules/<nombre>/`: lectura de datos y cálculos, sin Streamlit. Así se puede probar
   con tests.
2. Crea la página en `pages/2_<Nombre>.py`. Aparecerá sola en el menú. Reutiliza `labapp.common`:
   `compare_groups` para comparar grupos, `plots.bar_points` / `plots.line_mean_sem` para las gráficas y
   `tables_to_excel` / `build_zip` para exportar.
3. Añade un Excel de ejemplo **con datos inventados** en `examples/` y tests en `tests/`.
4. Añade el módulo a la tabla de `Inicio.py` y de este README.

---

## 5. Comprobar que todo funciona (tests)

Con el entorno activado (`.venv`):

```bash
python -m pytest
```

Los tests comprueban los cálculos, que la app se abre sin errores con el Excel de ejemplo y que Git
**no** subiría archivos de `data/` ni otros Excel o CSV.

## 6. Subir cambios a GitHub sin subir datos

Antes de cada `git commit`, revisa qué se va a subir:

```bash
git status
```

No debe aparecer ningún archivo de `data/` ni ningún Excel o CSV fuera de `examples/`. Si alguna vez subes
datos por error, no basta con borrarlos en un commit nuevo: siguen en el historial. En ese caso pide ayuda para
reescribir el historial.

## 7. Problemas frecuentes

| Problema | Solución |
|---|---|
| `python` no se reconoce (Windows) | Reinstala Python marcando **Add python.exe to PATH**, o usa `py` en lugar de `python`. |
| Falla la instalación de librerías | Comprueba la conexión a internet, borra la carpeta `.venv` y vuelve a abrir el lanzador. |
| Actualizar las librerías | Borra la carpeta `.venv` y vuelve a abrir el lanzador. |
| "Port 8501 is already in use" | La app ya está abierta en otra ventana: ciérrala, o abre <http://localhost:8501>. |
| Una columna no se reconoce | Elígela a mano en *2. Hojas y columnas*. |
| Un ratón no aparece en el % de peso | No tiene peso el día 0. Corrige el Excel o activa *usar el primer día con peso*. |
