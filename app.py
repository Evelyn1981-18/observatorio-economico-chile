"""Interfaz web interactiva del Observatorio de Indicadores Económicos de Chile."""
import pandas as pd
import streamlit as st
from funciones import (
    API, CATALOGO, PRINCIPALES, hoy, consultar, separar, enriquecer,
    resumen, mensual, comparar, formato, metadatos, hojas_dossier, excel, pdf,
)

st.set_page_config(page_title="Observatorio Económico de Chile", page_icon="📊",
                   layout="wide", initial_sidebar_state="expanded")

# Estilo accesible: jerarquía clara, sin depender de recursos externos.
st.markdown("""
<style>
.block-container {max-width: 1160px; padding-top: 2rem; padding-bottom: 3rem;}
[data-testid="stMetric"] {border: 1px solid #8a9aaa55; border-radius: 12px;
                         padding: 1rem; min-height: 110px;}
[data-testid="stMetricLabel"] {font-weight: 600;}
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=900, max_entries=100, show_spinner=False)
def obtener(codigo=None, anio=None):
    return consultar(codigo, anio)


@st.cache_data(ttl=900, max_entries=12, show_spinner=False)
def exportar_dossier(actuales, series, fuentes, anio):
    return excel(hojas_dossier(actuales, series, fuentes, anio)), pdf(series, fuentes, anio)


@st.cache_data(ttl=900, max_entries=20, show_spinner=False)
def exportar_consulta(df, futuro, codigo, fuente, anio, ventanas):
    datos = enriquecer(df, codigo, ventanas)
    hojas = {
        "Resumen": pd.DataFrame([resumen(df,codigo)]),
        "Histórico": datos,
        "Análisis mensual": mensual(df),
        "Futuros publicados": futuro,
        "Metodología": metadatos({codigo:fuente}, anio),
    }
    return excel(hojas), pdf({codigo:pd.concat([df,futuro])}, {codigo:fuente}, anio, "Consulta individual")


def nombre(c):
    return CATALOGO[c][0]


def mostrar_fuente(meta):
    fecha = meta["Extracción"]
    if fecha:
        try:
            fecha = pd.Timestamp(fecha).strftime("%d-%m-%Y %H:%M")
        except ValueError:
            pass
    st.caption(f"Origen: {meta['Origen']} · Extracción: {fecha or 'No disponible'} · [Fuente]({meta['URL']})")
    if meta["Aviso"]:
        st.warning(meta["Aviso"])


def descargar(xlsx, reporte, prefijo):
    a,b = st.columns(2)
    a.download_button("Descargar Excel (.xlsx)", xlsx, file_name=f"{prefijo}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
    b.download_button("Descargar informe PDF", reporte, file_name=f"{prefijo}.pdf",
        mime="application/pdf", use_container_width=True)


def selector_anio(clave):
    return int(st.selectbox("Año de consulta", list(range(max(2026,hoy().year),1999,-1)),
                           index=max(2026,hoy().year)-2026, key=clave))


def filtrar(df, clave):
    if df.empty:
        return df
    inicio,fin = df.Fecha.min().date(),df.Fecha.max().date()
    if inicio == fin:
        st.caption(f"Única fecha disponible: {inicio:%d-%m-%Y}")
        return df
    intervalo = st.date_input("Rango de fechas",value=(inicio,fin),min_value=inicio,max_value=fin,
                             format="DD/MM/YYYY",key=clave)
    if not isinstance(intervalo,(tuple,list)) or len(intervalo)!=2:
        st.info("Selecciona una fecha inicial y una final.")
        return None
    return df[df.Fecha.between(pd.Timestamp(intervalo[0]),pd.Timestamp(intervalo[1]))].copy()


with st.sidebar:
    st.header("Observatorio económico")
    st.caption("Chile · Mindicador.cl")
    pagina = st.radio("Navegación", ["Inicio e indicadores", "Consulta histórica", "Comparación", "Informes y descargas"])
    st.divider()
    if st.button("Actualizar datos",use_container_width=True):
        obtener.clear()
        exportar_dossier.clear()
        exportar_consulta.clear()
        st.session_state.pop("dossier",None)
        st.success("Se realizará una nueva consulta.")
    st.caption("Los datos en línea se conservan en caché durante 15 minutos. Si falla la conexión, se utilizan los respaldos compatibles.")
    st.caption("Proyecto académico · Python y Streamlit")

st.title("Observatorio de Indicadores Económicos de Chile")
st.caption("Taller de Programación II · Consulta, análisis y visualización de datos económicos")

if pagina == "Inicio e indicadores":
    st.write("Explora los principales indicadores de Chile, conoce qué representan y analiza su evolución. Selecciona una sección en el menú lateral.")
    with st.spinner("Consultando indicadores..."):
        actuales, meta = obtener()
    mostrar_fuente(meta)
    if not actuales.empty:
        tarjetas = st.columns(3)
        for columna,c in zip(tarjetas,PRINCIPALES):
            fila = actuales[actuales["Código"]==c]
            if not fila.empty:
                r=fila.iloc[0]
                columna.metric(nombre(c),formato(r.Valor,r.Unidad))
                columna.caption(f"Dato del {r.Fecha:%d-%m-%Y}")
            else:
                columna.metric(nombre(c),"Sin datos")
        st.subheader("Últimos valores disponibles")
        tabla=actuales.copy()
        tabla["Fecha"]=tabla.Fecha.dt.strftime("%d-%m-%Y")
        st.dataframe(tabla[["Indicador","Código","Valor","Unidad","Fecha"]],
                     hide_index=True,use_container_width=True)
        st.caption("La fecha de cada indicador corresponde al registro devuelto por la fuente, no necesariamente al día de hoy.")
    else:
        st.info("Por el momento no hay indicadores disponibles.")
    st.subheader("Guía de indicadores")
    for c,(titulo,unidad,definicion) in CATALOGO.items():
        with st.expander(f"{titulo} · {c}"):
            st.write(definicion)
            st.caption(f"Unidad: {unidad}")
    st.info("Las series históricas de dólar observado, UF y UTM de 2026 cuentan con respaldo. Otros indicadores y años dependen de la disponibilidad de la API.")

elif pagina == "Consulta histórica":
    st.header("Consulta histórica")
    a,b = st.columns([2,1])
    with a:
        codigo=st.selectbox("Indicador", list(CATALOGO),format_func=nombre)
    with b:
        anio=selector_anio("anio_consulta")
    st.write(CATALOGO[codigo][2])
    with st.spinner("Consultando serie histórica..."):
        datos,meta=obtener(codigo,anio)
    mostrar_fuente(meta)
    if datos.empty:
        st.info("Prueba con otro año o indicador. Los respaldos corresponden a dólar, UF y UTM de 2026.")
        st.stop()
    seleccion=filtrar(datos,"fechas_individual")
    if seleccion is None:
        st.stop()
    df,futuro=separar(seleccion)
    unidad=CATALOGO[codigo][1]
    if df.empty:
        st.info("No hay registros históricos dentro del rango seleccionado.")
    else:
        s=resumen(df,codigo)
        tasa=unidad=="%"
        delta=s["Cambio acumulado (pp)" if tasa else "Cambio acumulado (%)"]
        for col,label,value in zip(st.columns(4),
                ["Último valor","Promedio","Cambio del período","Registros"],
                [formato(s["Último valor"],unidad),formato(s["Promedio"],unidad),formato(delta,"pp" if tasa else "%"),str(s["Registros"])]):
            col.metric(label,value)
        st.subheader("Evolución y tendencia")
        ventanas=tuple(st.multiselect("Medias móviles (cantidad de registros)",[7,30,90],default=[7,30]))
        e=enriquecer(df,codigo,ventanas)
        st.line_chart(e.set_index("Fecha")[["Valor"]+[f"MM{v}" for v in ventanas]], y_label=unidad)
        st.caption("Las medias móviles requieren el número completo de observaciones de su ventana; no equivalen necesariamente a días.")
        st.subheader("Variaciones entre registros")
        cambio="Cambio (pp)" if tasa else "Cambio (%)"
        if e[cambio].notna().any():
            st.bar_chart(e.set_index("Fecha")[cambio].dropna(),y_label="pp" if tasa else "%")
        else:
            st.info("Se necesitan al menos dos registros válidos para calcular variaciones.")
        a,b=st.columns(2)
        with a:
            st.subheader("Estadística descriptiva")
            campos=["Mediana","Mínimo","Máximo","Rango","Desviación estándar","Varianza","Volatilidad por registro","Alzas","Bajas","Sin variación"]
            filas=[]
            for k in campos:
                u=s["Unidad volatilidad"] if k=="Volatilidad por registro" else "" if k in ("Alzas","Bajas","Sin variación") else unidad+"²" if k=="Varianza" else unidad
                filas.append({"Medida":k,"Resultado":str(s[k]) if k in ("Alzas","Bajas","Sin variación") else formato(s[k],u)})
            st.dataframe(pd.DataFrame(filas),hide_index=True,use_container_width=True)
        with b:
            st.subheader("Distribución de valores")
            # Histograma de frecuencias con intervalos de ancho uniforme.
            import numpy as np
            frec,bordes=np.histogram(df.Valor,bins=min(15,max(1,int(len(df)**.5))))
            etiquetas=[f"{formato(x)} – {formato(y)}" for x,y in zip(bordes[:-1],bordes[1:])]
            st.bar_chart(pd.DataFrame({"Intervalo":etiquetas,"Frecuencia":frec}).set_index("Intervalo"))
            st.caption("Frecuencia: número de observaciones en cada intervalo.")
        st.subheader("Resumen mensual")
        st.dataframe(mensual(df),hide_index=True,use_container_width=True)
        st.caption("Los meses pueden ser parciales. Los cambios y volatilidad se calculan por observación.")
        with st.expander("Ver registros históricos y cálculos"):
            st.dataframe(e,hide_index=True,use_container_width=True)
        st.download_button("Descargar registros CSV",e.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{codigo}_{anio}.csv",mime="text/csv")
        st.subheader("Informe de esta consulta")
        with st.spinner("Preparando archivos..."):
            xlsx,reporte=exportar_consulta(df,futuro,codigo,meta,anio,ventanas)
        descargar(xlsx,reporte,f"Consulta_{codigo}_{anio}")
    if not futuro.empty:
        st.subheader("Valores futuros publicados")
        st.info("Estos valores fueron publicados por la fuente. No son proyecciones del observatorio y se excluyen de las estadísticas históricas.")
        st.dataframe(futuro,hide_index=True,use_container_width=True)

elif pagina == "Comparación":
    st.header("Comparación de indicadores")
    codigos=st.multiselect("Indicadores",list(PRINCIPALES),default=["dolar","uf"],format_func=nombre)
    anio=selector_anio("anio_comparacion")
    if len(codigos)<2:
        st.info("Selecciona al menos dos indicadores.")
        st.stop()
    series={}
    for c in codigos:
        with st.spinner(f"Consultando {nombre(c)}..."):
            df,meta=obtener(c,anio)
        st.markdown(f"**{nombre(c)}**")
        mostrar_fuente(meta)
        series[c]=separar(df)[0]
    niveles,base,cambios,coef=comparar(series)
    if niveles.empty:
        st.warning("No existen registros históricos con fechas coincidentes para todos los indicadores seleccionados.")
        st.stop()
    inicio=niveles.index.min().date()
    fin=niveles.index.max().date()
    if inicio!=fin:
        fechas=st.date_input("Período común",value=(inicio,fin),min_value=inicio,max_value=fin,format="DD/MM/YYYY",key="rango_comp")
        if not isinstance(fechas,(tuple,list)) or len(fechas)!=2:
            st.stop()
        series={c:df[df.Fecha.between(pd.Timestamp(fechas[0]),pd.Timestamp(fechas[1]))] for c,df in series.items()}
        niveles,base,cambios,coef=comparar(series)
    if niveles.empty:
        st.info("No existen fechas comunes en el rango.")
        st.stop()
    st.metric("Fechas coincidentes",len(niveles))
    st.caption(f"Base: {niveles.index.min():%d-%m-%Y}. Cada indicador comienza en 100 para comparar su cambio relativo.")
    st.subheader("Evolución relativa · Base 100")
    st.line_chart(base.rename(columns={c:nombre(c) for c in codigos}),y_label="Índice (base 100)")
    st.subheader("Correlación de Pearson")
    if not coef.empty:
        visible=coef.copy()
        visible["Indicador A"]=visible["Indicador A"].map(nombre)
        visible["Indicador B"]=visible["Indicador B"].map(nombre)
        st.dataframe(visible,hide_index=True,use_container_width=True)
    st.caption("Valores cercanos a +1 o −1 indican mayor asociación lineal; cercanos a 0, menor asociación lineal. Se requieren al menos tres pares y variabilidad. Correlación no implica causalidad. Los cambios se calculan después de alinear fechas, por lo que no siempre son diarios.")
    if not cambios.empty:
        st.subheader("Variaciones en fechas comunes")
        st.line_chart(cambios.rename(columns={c:nombre(c) for c in codigos}),y_label="%")
        if len(codigos)==2:
            st.subheader("Dispersión de las variaciones")
            st.scatter_chart(cambios,x=codigos[0],y=codigos[1])
    with st.expander("Ver fechas y valores comparados"):
        st.dataframe(niveles, use_container_width=True)

else:
    st.header("Informes y descargas")
    st.write("Genera un informe estándar del dólar observado, UF y UTM con sus registros disponibles. El Excel conserva la estructura de 14 hojas del trabajo en Colab.")
    anio=selector_anio("anio_informe")
    if st.button("Preparar informes",type="primary",use_container_width=True):
        with st.spinner("Consultando series y preparando informes..."):
            actuales,meta=obtener()
            fuentes={"Indicadores actuales":meta}
            series={}
            for c in PRINCIPALES:
                series[c],fuentes[c]=obtener(c,anio)
            if not any(not df.empty for df in series.values()):
                st.error("No hay series para generar el informe. Prueba el año 2026.")
                st.session_state.pop("dossier",None)
            else:
                xlsx,reporte=exportar_dossier(actuales,series,fuentes,anio)
                st.session_state["dossier"]=(anio,xlsx,reporte,series,fuentes)
    paquete=st.session_state.get("dossier")
    if paquete and paquete[0]==anio:
        _,xlsx,reporte,series,fuentes=paquete
        st.success("Informes preparados. Revisa la cobertura de los datos antes de descargarlos.")
        for c in PRINCIPALES:
            st.markdown(f"**{nombre(c)}** · {len(separar(series[c])[0])} registros históricos")
            mostrar_fuente(fuentes[c])
        st.markdown("**Últimos indicadores disponibles**")
        mostrar_fuente(fuentes["Indicadores actuales"])
        descargar(xlsx,reporte,f"Observatorio_Economico_{anio}")
        st.caption("Si una serie no está disponible, su hoja queda vacía. Las cifras históricas se separan de las publicadas para fechas futuras. Los indicadores del resumen actual corresponden a la última consulta, independientemente del año histórico.")

st.divider()
st.caption("Fuente: [Mindicador.cl](https://mindicador.cl/) · Elaboración propia · Aplicación informativa, sin predicciones económicas.")
