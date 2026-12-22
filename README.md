# Observatorio de Indicadores Económicos de Chile

Proyecto académico de Taller de Programación II. Aplicación web interactiva para usuarios que desean conocer y analizar indicadores económicos chilenos. Desarrollada en Python y Streamlit a partir del análisis realizado en Google Colab.

## Funcionalidades

- Últimos valores disponibles de 12 indicadores y glosario de términos, unidades y fechas.
- Consulta histórica por indicador, año y rango de fechas; gráficos interactivos, estadísticas descriptivas, variaciones, volatilidad, medias móviles y resumen mensual.
- Comparación de dólar observado, UF y UTM mediante índice base 100, fechas coincidentes y correlación de Pearson.
- Descarga CSV, Excel e informe PDF para consultas individuales.
- Dossier estándar en Excel de 14 hojas y PDF automático con estadísticas y gráficos.
- Identificación de la fuente, fecha de extracción, avisos de indisponibilidad y separación de los valores futuros publicados de los históricos. No utiliza un modelo predictivo.

## Instalación y ejecución

Se recomienda Python 3.12.

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Despliegue en Streamlit Community Cloud

1. Subir el contenido de esta carpeta al repositorio de GitHub, manteniendo la estructura de archivos.
2. Entrar a https://share.streamlit.io/ y conectar la cuenta de GitHub.
3. Crear una aplicación desde el repositorio, rama `main`, archivo principal `app.py`.
4. Desplegar y compartir la URL que asigna Streamlit.

## Estructura

```
app.py              # Interfaz y navegación
funciones.py        # Datos, análisis estadístico y exportación
requirements.txt   # Dependencias
README.md           # Documentación
test_funciones.py   # Pruebas de respaldo y exportación sin conexión
datos/
  indicadores_actuales.json
  dolar_2026.json
  uf_2026.json
  utm_2026.json
```

## Datos y funcionamiento sin conexión

Fuente: https://mindicador.cl/api. La API abierta no requiere clave. Se consulta primero en línea con un tiempo de espera de seis segundos. Si la consulta falla o no entrega datos válidos, se utiliza únicamente el archivo de respaldo de la misma consulta. Los cuatro JSON incorporados provienen de la extracción realizada el 22 de diciembre de 2026 y conservan su fecha y URL originales. El historial fuera de esas tres series y ese año depende de la API. La aplicación no escribe archivos en Drive ni actualiza de forma permanente el repositorio; los resultados en línea quedan en caché temporal durante 15 minutos. Los archivos de respaldo pueden actualizarse manualmente conservando su estructura. Los archivos generados son entregados al navegador desde la memoria.

## Metodología

Los datos se convierten a fechas de Chile, se ordenan y se eliminan registros inválidos o duplicados. Las estadísticas son muestrales cuando corresponde; la volatilidad es la desviación estándar de cambios por observación, sin anualizar. Para indicadores en porcentaje se usan puntos porcentuales. Las medias móviles se calculan sobre 7, 30 o 90 observaciones y no necesariamente días. Las comparaciones emplean fechas comunes sin interpolación; la relación lineal no implica causalidad. No se calcula pronóstico. Los valores futuros publicados por la fuente se muestran por separado.

La versión web adapta el reporte de Colab al formato dinámico: conserva las 14 secciones del Excel estándar y amplía el resumen a UTM, pero el PDF y Excel no son copias byte a byte de los productos del notebook.

## Pruebas locales

```bash
python -m unittest -v test_funciones.py
```

Fuente de datos: Mindicador.cl. Elaboración propia para fines académicos.
