"""Consultas, transformación, análisis y exportación del observatorio."""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.request import Request, urlopen
from http.client import HTTPException
from io import BytesIO
from xml.sax.saxutils import escape
import json
import math
import numpy as np
import pandas as pd

API = "https://mindicador.cl/api"
DATOS = Path(__file__).resolve().parent / "datos"
CHILE = ZoneInfo("America/Santiago")
PRINCIPALES = ("dolar", "uf", "utm")
CATALOGO = {
    "dolar": ("Dólar observado", "CLP/USD", "Cantidad de pesos chilenos por dólar estadounidense."),
    "dolar_intercambio": ("Dólar acuerdo (intercambio)", "CLP/USD", "Referencia histórica de tipo de cambio; no equivale al dólar observado actual."),
    "uf": ("Unidad de Fomento (UF)", "CLP", "Unidad reajustable que refleja la evolución de precios; se usa en créditos y contratos."),
    "utm": ("Unidad Tributaria Mensual (UTM)", "CLP", "Unidad reajustable utilizada principalmente en tributación y multas."),
    "ivp": ("Índice de Valor Promedio (IVP)", "CLP", "Unidad de reajuste basada en la evolución de precios."),
    "euro": ("Euro", "CLP/EUR", "Cantidad de pesos chilenos por euro."),
    "ipc": ("Índice de Precios al Consumidor (IPC)", "%", "Variación del nivel de precios de una canasta de consumo; verificar el período de referencia."),
    "imacec": ("IMACEC", "%", "Indicador mensual de actividad económica; refleja su evolución."),
    "tpm": ("Tasa de Política Monetaria (TPM)", "%", "Tasa de referencia de la política monetaria del Banco Central."),
    "libra_cobre": ("Libra de cobre", "USD/libra", "Precio de referencia de una libra de cobre."),
    "tasa_desempleo": ("Tasa de desempleo", "%", "Proporción de personas desocupadas dentro de la fuerza de trabajo."),
    "bitcoin": ("Bitcoin", "USD", "Precio de referencia de Bitcoin en dólares estadounidenses."),
}


def hoy():
    return datetime.now(CHILE).date()


def fecha_dato(valor):
    """Fecha civil en Chile a partir del timestamp de Mindicador."""
    if not isinstance(valor, str):
        raise ValueError("Fecha no textual")
    fecha = pd.to_datetime(valor, errors="raise", utc=True)
    if pd.isna(fecha):
        raise ValueError("Fecha ausente")
    return fecha.tz_convert(CHILE).tz_localize(None).normalize()


def numero(valor):
    if isinstance(valor, bool):
        raise ValueError("Valor no numérico")
    valor = float(valor)
    if not math.isfinite(valor):
        raise ValueError("Valor no finito")
    return valor


def tabla_actual(payload):
    filas = []
    for codigo, (nombre, unidad, _) in CATALOGO.items():
        registro = payload.get(codigo)
        if not isinstance(registro, dict) or registro.get("codigo") != codigo:
            continue
        try:
            filas.append(dict(Código=codigo, Indicador=nombre, Unidad=unidad,
                              Fecha=fecha_dato(registro["fecha"]), Valor=numero(registro["valor"])))
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
    return pd.DataFrame(filas, columns=["Código", "Indicador", "Unidad", "Fecha", "Valor"])


def tabla_historica(payload, codigo, anio):
    """Valida identidad, elimina nulos y duplicados y ordena por fecha."""
    if payload.get("codigo") != codigo or not isinstance(payload.get("serie"), list):
        raise ValueError("La serie no corresponde a la consulta.")
    filas = []
    for registro in payload["serie"]:
        try:
            fecha = fecha_dato(registro["fecha"])
            if fecha.year == anio:
                filas.append((fecha, numero(registro["valor"])))
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
    df = pd.DataFrame(filas, columns=["Fecha", "Valor"])
    if df.empty:
        return df
    # Ante valores incompatibles para la misma fecha no elegimos arbitrariamente.
    conflictos = df.groupby("Fecha")["Valor"].nunique()
    if (conflictos > 1).any():
        raise ValueError("Existen valores incompatibles en fechas duplicadas.")
    return df.drop_duplicates("Fecha").sort_values("Fecha").reset_index(drop=True)


def consultar(codigo=None, anio=None):
    """Prioriza API; si no hay datos válidos, usa exclusivamente el respaldo de esa consulta."""
    if codigo is not None and (codigo not in CATALOGO or not isinstance(anio, int)):
        raise ValueError("Indicador o año inválido.")
    url = API if codigo is None else f"{API}/{codigo}/{anio}"
    archivo = DATOS / ("indicadores_actuales.json" if codigo is None else f"{codigo}_{anio}.json")
    def transformar(payload):
        if not isinstance(payload, dict):
            raise ValueError("Respuesta inválida.")
        return tabla_actual(payload) if codigo is None else tabla_historica(payload, codigo, anio)
    def resultado(df, origen, extraccion, aviso=""):
        return df, {"Origen": origen, "Extracción": extraccion, "URL": url, "Aviso": aviso}
    problema = ""
    try:
        req = Request(url, headers={"User-Agent": "ObservatorioEconomico/1.0", "Accept": "application/json"})
        with urlopen(req, timeout=6) as respuesta:
            payload = json.load(respuesta)
        df = transformar(payload)
        if not df.empty:
            return resultado(df, "API en línea", datetime.now(CHILE).isoformat(timespec="seconds"))
        problema = "La API no entregó registros válidos para esta consulta."
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as exc:
        problema = f"No fue posible obtener datos en línea ({type(exc).__name__})."
    try:
        respaldo = json.loads(archivo.read_text(encoding="utf-8"))
        if respaldo["fuente"] != url:
            raise ValueError("Fuente no coincide")
        df = transformar(respaldo["datos"])
        if not df.empty:
            return resultado(df, "Respaldo incorporado", respaldo["fecha_extraccion"],
                             problema + " Los datos pueden estar desactualizados.")
    except (OSError, ValueError, TypeError, KeyError):
        pass
    columnas = ["Código", "Indicador", "Unidad", "Fecha", "Valor"] if codigo is None else ["Fecha", "Valor"]
    return resultado(pd.DataFrame(columns=columnas), "Sin datos", "", problema + " No existe respaldo válido.")


def separar(df, corte=None):
    corte = pd.Timestamp(corte or hoy())
    if df.empty:
        return df.copy(), df.copy()
    return df[df.Fecha <= corte].copy(), df[df.Fecha > corte].copy()


def enriquecer(df, codigo, ventanas=(7, 30, 90)):
    df = df.sort_values("Fecha").copy()
    valores = pd.to_numeric(df["Valor"])
    df["Cambio absoluto"] = valores.diff()
    if CATALOGO[codigo][1] == "%":
        df["Cambio (pp)"] = valores.diff()
    else:
        df["Cambio (%)"] = valores.pct_change(fill_method=None).mul(100).replace([np.inf, -np.inf], np.nan)
    for ventana in ventanas:
        df[f"MM{ventana}"] = valores.rolling(ventana, min_periods=ventana).mean()
    return df


def resumen(df, codigo):
    if df.empty:
        return {}
    df = df.sort_values("Fecha")
    v = df.Valor
    tasa = CATALOGO[codigo][1] == "%"
    cambios = v.diff() if tasa else v.pct_change(fill_method=None).mul(100).replace([np.inf, -np.inf], np.nan)
    inicial, final = v.iloc[0], v.iloc[-1]
    return {
        "Indicador": CATALOGO[codigo][0], "Unidad": CATALOGO[codigo][1],
        "Fecha inicial": df.Fecha.iloc[0].date().isoformat(), "Fecha final": df.Fecha.iloc[-1].date().isoformat(),
        "Registros": len(v), "Valor inicial": inicial, "Último valor": final,
        "Promedio": v.mean(), "Mediana": v.median(), "Mínimo": v.min(), "Máximo": v.max(),
        "Rango": v.max() - v.min(), "Desviación estándar": v.std(), "Varianza": v.var(),
        "Cambio absoluto": final-inicial,
        "Cambio acumulado (%)": (final/inicial-1)*100 if not tasa and inicial != 0 else np.nan,
        "Cambio acumulado (pp)": final-inicial if tasa else np.nan,
        "Volatilidad por registro": cambios.std(), "Unidad volatilidad": "pp" if tasa else "%",
        "Alzas": int((cambios>0).sum()), "Bajas": int((cambios<0).sum()),
        "Sin variación": int((cambios==0).sum()),
    }


def mensual(df):
    if df.empty:
        return pd.DataFrame(columns=["Mes", "Registros", "Promedio", "Mínimo", "Máximo", "Último"])
    return (df.assign(Mes=df.Fecha.dt.strftime("%Y-%m")).groupby("Mes").Valor
            .agg(Registros="count", Promedio="mean", Mínimo="min", Máximo="max", Último="last").reset_index())


def comparar(series):
    """Compara solo fechas comunes. Los cambios se calculan tras alinear las series."""
    if len(series) < 2 or any(df.empty for df in series.values()):
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    niveles = pd.concat([df.set_index("Fecha").Valor.rename(c) for c, df in series.items()], axis=1, join="inner").dropna().sort_index()
    if niveles.empty:
        return niveles, niveles.copy(), niveles.copy(), pd.DataFrame()
    base = niveles.divide(niveles.iloc[0].replace(0, np.nan)).mul(100)
    # Para tasas porcentuales la comparación de movimientos usa puntos porcentuales.
    cambios = pd.DataFrame({c: niveles[c].diff() if CATALOGO[c][1] == "%"
                            else niveles[c].pct_change(fill_method=None).mul(100) for c in niveles})
    cambios = cambios.replace([np.inf, -np.inf], np.nan).dropna()
    coef = []
    for i,a in enumerate(niveles.columns):
        for b in niveles.columns[i+1:]:
            for tipo, tabla in [("Niveles", niveles), ("Cambios", cambios)]:
                r = tabla[a].corr(tabla[b]) if len(tabla) >= 3 and tabla[a].nunique() > 1 and tabla[b].nunique() > 1 else np.nan
                coef.append({"Indicador A": a, "Indicador B": b, "Tipo": tipo, "Coeficiente": r, "Registros": len(tabla)})
    return niveles, base, cambios, pd.DataFrame(coef)


def formato(valor, unidad=""):
    try:
        if not math.isfinite(float(valor)):
            return "No disponible"
        s = f"{valor:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")
        return f"{s} {unidad}".strip()
    except (TypeError, ValueError):
        return str(valor)


def metadatos(fuentes, anio):
    filas = [{"Concepto": "Fuente de información", "Descripción": API},
             {"Concepto": "Año analizado", "Descripción": str(anio)},
             {"Concepto": "Generación", "Descripción": datetime.now(CHILE).isoformat(timespec="seconds")},
             {"Concepto": "Medias móviles", "Descripción": "7, 30 y 90 observaciones, no días."},
             {"Concepto": "Variaciones", "Descripción": "% respecto del registro anterior; pp para tasas."},
             {"Concepto": "Volatilidad", "Descripción": "Desviación estándar muestral de los cambios por observación."},
             {"Concepto": "Comparación", "Descripción": "Fechas comunes; base 100; Pearson. Correlación no implica causalidad."},
             {"Concepto": "Datos futuros", "Descripción": "Valores publicados por la fuente, no proyecciones propias."},
             {"Concepto": "Respaldo", "Descripción": "Archivos JSON incorporados; no se requiere acceso a Google Drive."},
             {"Concepto": "Corte", "Descripción": str(hoy())}]
    for codigo, meta in fuentes.items():
        for k,v in meta.items():
            filas.append({"Concepto": f"{codigo} — {k}", "Descripción": str(v)})
    return pd.DataFrame(filas)


def hojas_dossier(actuales, series, fuentes, anio):
    """Dossier estándar: estructura de las 14 hojas del notebook."""
    pasados = {c: separar(series[c])[0] for c in PRINCIPALES}
    futuros = separar(series["uf"])[1]
    dolar = pasados["dolar"]
    estadisticas = resumen(dolar, "dolar")
    niveles, base, cambios, coef = comparar({c: pasados[c] for c in ("dolar", "uf")})
    comparativo = niveles.join(base.add_prefix("Base100 "), how="left").reset_index() if not niveles.empty else pd.DataFrame(columns=["Fecha","dolar","uf","Base100 dolar","Base100 uf"])
    return {
        "Resumen ejecutivo": pd.DataFrame([resumen(pasados[c],c) for c in PRINCIPALES if not pasados[c].empty]),
        "Indicadores actuales": actuales,
        "Historico dolar": dolar,
        "Historico UF": pasados["uf"],
        "UF futura": futuros,
        "Historico UTM": pasados["utm"],
        "Estadisticas dolar": pd.DataFrame([estadisticas]) if estadisticas else pd.DataFrame(),
        "Variaciones dolar": enriquecer(dolar,"dolar",ventanas=()),
        "Medias moviles": enriquecer(dolar,"dolar"),
        "Analisis mensual": mensual(dolar),
        "Comparativo dolar UF": comparativo,
        "Datos correlacion": cambios.reset_index(),
        "Coeficientes correlacion": coef,
        "Metodologia": metadatos(fuentes,anio),
    }


def excel(hojas):
    """Genera un archivo XLSX en memoria con tablas filtrables y formato numérico."""
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.formatting.rule import CellIsRule
    salida = BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl", date_format="DD-MM-YYYY", datetime_format="DD-MM-YYYY") as writer:
        for nombre, datos in hojas.items():
            tabla = datos.replace([np.inf,-np.inf],np.nan).copy()
            if len(tabla.columns) == 0:
                tabla = pd.DataFrame({"Estado":["Sin datos para la consulta"]})
            tabla.to_excel(writer, sheet_name=nombre[:31], index=False)
            ws = writer.sheets[nombre[:31]]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            ws.sheet_view.showGridLines = False
            ws.sheet_properties.tabColor = "17365D"
            ws.row_dimensions[1].height = 32
            for c in ws[1]:
                c.fill = PatternFill("solid", fgColor="17365D")
                c.font = Font(bold=True,color="FFFFFF")
                c.alignment = Alignment(vertical="center", wrap_text=True)
            for i,col in enumerate(tabla.columns,1):
                letra = get_column_letter(i)
                largo = max([len(str(col))]+[len(str(v)) for v in tabla[col].dropna().head(500)])
                ws.column_dimensions[letra].width = min(65,max(16,largo+3))
                for c in list(ws[letra])[1:]:
                    if c.row % 2 == 0:
                        c.fill = PatternFill("solid", fgColor="EDF2F7")
                    c.alignment = Alignment(vertical="center",wrap_text= isinstance(c.value,str) and len(c.value)>60)
                    if isinstance(c.value,(int,float)):
                        c.number_format = '0.0000' if str(col)=="Coeficiente" else '#,##0' if str(col) in {"Registros","Alzas","Bajas","Sin variación"} else '#,##0.00'
                if "Cambio" in str(col) and ws.max_row > 1:
                    for op,color in [("greaterThan","E2EFDA"),("lessThan","FCE8E6")]:
                        ws.conditional_formatting.add(f"{letra}2:{letra}{ws.max_row}",CellIsRule(operator=op,formula=["0"],fill=PatternFill("solid",fgColor=color)))
    return salida.getvalue()


def pdf(series, fuentes, anio, titulo="Informe económico"):
    """Informe automático con cifras, gráficos históricos, fuentes y metodología."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    salida = BytesIO()
    azul = colors.HexColor("#17365D")
    estilos = getSampleStyleSheet()
    estilos["Title"].textColor = azul
    estilos["Heading2"].textColor = azul
    doc = SimpleDocTemplate(salida, pagesize=A4, rightMargin=42,leftMargin=42, topMargin=48,bottomMargin=48)
    story = [Paragraph("Observatorio de Indicadores Económicos de Chile", estilos["Title"]),
             Paragraph(f"{escape(titulo)} | {anio}", estilos["Heading2"]),
             Paragraph(f"Generado en Chile: {datetime.now(CHILE):%d-%m-%Y %H:%M}. Fuente: Mindicador.cl.", estilos["Normal"]), Spacer(1,12)]
    paginas = [(c,df) for c,df in series.items() if not df.empty]
    if not paginas:
        story += [Paragraph("Sin registros históricos para el período.",estilos["Normal"])]
    for i,(codigo,datos) in enumerate(paginas):
        if i>0:
            story.append(PageBreak())
        df,futuro = separar(datos)
        s = resumen(df,codigo)
        nombre,unidad,_ = CATALOGO[codigo]
        story.append(Paragraph(escape(nombre),estilos["Heading2"]))
        meta = fuentes.get(codigo,{})
        story.append(Paragraph(escape(f"Unidad: {unidad}. Origen: {meta.get('Origen','')}. Extracción: {meta.get('Extracción','')}. {meta.get('Aviso','')}"),estilos["Normal"]))
        if not s:
            story.append(Paragraph("No hay registros hasta la fecha de corte.",estilos["Normal"]))
            continue
        story += [Spacer(1,8),Paragraph(f"Período: {s['Fecha inicial']} al {s['Fecha final']} | {s['Registros']} registros.",estilos["Normal"])]
        keys = ["Valor inicial","Último valor","Promedio","Mediana","Mínimo","Máximo","Desviación estándar","Cambio absoluto","Cambio acumulado (pp)" if unidad=="%" else "Cambio acumulado (%)","Volatilidad por registro"]
        tabla = [["Medida","Resultado"]]
        for k in keys:
            u = s["Unidad volatilidad"] if k=="Volatilidad por registro" else "pp" if "(pp)" in k else "%" if "(%)" in k else "pp" if unidad == "%" and k in ("Cambio absoluto","Desviación estándar") else unidad
            tabla.append([k,formato(s[k],u)])
        t = Table(tabla,colWidths=[255,235],repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),azul),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#EDF2F7"),colors.white]),("FONTSIZE",(0,0),(-1,-1),9),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        story += [Spacer(1,8),t,Spacer(1,12)]
        fig = Figure(figsize=(7.2,2.8),dpi=140)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.plot(df.Fecha,df.Valor,color="#1565C0",lw=1.6,label="Histórico",marker="." if len(df)<20 else None)
        mm = df.Valor.rolling(7,min_periods=7).mean()
        if mm.notna().any(): ax.plot(df.Fecha,mm,color="#18846B",lw=1.3,label="MM7")
        ax.set_ylabel(unidad);ax.grid(alpha=.2);ax.legend(fontsize=8);fig.autofmt_xdate();fig.tight_layout()
        im = BytesIO();fig.savefig(im,format="png");im.seek(0)
        story += [Image(im,width=490,height=190),Spacer(1,6)]
        delta = s["Cambio acumulado (pp)" if unidad=="%" else "Cambio acumulado (%)"]
        story.append(Paragraph(escape(f"El valor final difiere del inicial en {formato(s['Cambio absoluto'],'pp' if unidad=='%' else unidad)}. Cambio acumulado: {formato(delta,'pp' if unidad=='%' else '%')}. La volatilidad se calcula por observación y no es una proyección."),estilos["Normal"]))
        if len(futuro):
            story.append(Paragraph(f"Se excluyen {len(futuro)} valores futuros ya publicados de las estadísticas históricas.",estilos["Normal"]))
    if len(paginas)>=2:
        story.append(PageBreak())
        story.append(Paragraph("Comparación y metodología",estilos["Heading2"]))
        niveles,base,cambios,coef = comparar({c:separar(df)[0] for c,df in paginas if c in ("dolar","uf")})
        if not coef.empty:
            for _,r in coef.iterrows():
                story.append(Paragraph(escape(f"{r['Indicador A']} / {r['Indicador B']} — {r['Tipo']}: {formato(r['Coeficiente'])}; n={r['Registros']}."),estilos["Normal"]))
            fig = Figure(figsize=(7.2,3.1),dpi=140)
            FigureCanvasAgg(fig)
            ax = fig.subplots()
            for c in base:
                ax.plot(base.index,base[c],label=CATALOGO[c][0],lw=1.6)
            ax.axhline(100,color="#808080",linestyle="--",lw=.8)
            ax.set_ylabel("Índice base 100")
            ax.set_title("Evolución comparativa en fechas comunes")
            ax.legend(fontsize=8);ax.grid(alpha=.2);fig.autofmt_xdate();fig.tight_layout()
            im = BytesIO();fig.savefig(im,format="png");im.seek(0)
            story += [Spacer(1,8),Image(im,width=490,height=211)]
        else:
            story.append(Paragraph("Las series comparables no contienen fechas comunes suficientes.",estilos["Normal"]))
    story += [Spacer(1,10),Paragraph("Metodología y limitaciones",estilos["Heading2"]),
              Paragraph("Datos ordenados por fecha, sin duplicados ni valores inválidos. Las estadísticas usan registros disponibles hasta la fecha de corte. Las variaciones se calculan por observación; para tasas porcentuales se utilizan puntos porcentuales. La desviación estándar es muestral. Las correlaciones de Pearson emplean fechas comunes y no implican causalidad. Los respaldos tienen fecha de extracción propia. Los valores publicados para fechas futuras no son predicciones. Este informe es informativo.",estilos["Normal"])]
    def pie(canvas,doc):
        canvas.setFont("Helvetica",8);canvas.setFillColor(azul)
        canvas.drawString(42,25,"Mindicador.cl | Elaboración propia")
        canvas.drawRightString(A4[0]-42,25,f"Página {doc.page}")
    doc.build(story,onFirstPage=pie,onLaterPages=pie)
    return salida.getvalue()
