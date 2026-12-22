"""Pruebas reproducibles usando los respaldos originales, sin consumir la API."""
import unittest
from unittest.mock import patch
from datetime import date
from io import BytesIO
import pandas as pd
from openpyxl import load_workbook
from funciones import consultar, separar, resumen, enriquecer, comparar, hojas_dossier, excel, pdf

class PruebasObservatorio(unittest.TestCase):
    def setUp(self):
        self.red=patch("funciones.urlopen",side_effect=OSError("API no disponible"))
        self.fecha=patch("funciones.hoy",return_value=date(2026,12,22))
        self.red.start()
        self.fecha.start()
        self.addCleanup(self.red.stop)
        self.addCleanup(self.fecha.stop)
        self.actuales,self.meta=consultar()
        self.series={}
        self.fuentes={"Indicadores actuales":self.meta}
        for c in ("dolar","uf","utm"):
            self.series[c],self.fuentes[c]=consultar(c,2026)

    def test_respaldo(self):
        self.assertEqual(len(self.actuales),12)
        self.assertEqual(self.meta["Origen"],"Respaldo incorporado")
        self.assertEqual([len(self.series[c]) for c in ("dolar","uf","utm")],[245,365,12])
        for c,df in self.series.items():
            self.assertFalse(df.Fecha.duplicated().any())
            self.assertFalse(df.isna().any().any())
            self.assertTrue(df.Fecha.is_monotonic_increasing)
            self.assertEqual(self.fuentes[c]["Origen"],"Respaldo incorporado")

    def test_estadisticas(self):
        d=separar(self.series["dolar"])[0]
        s=resumen(d,"dolar")
        self.assertAlmostEqual(s["Último valor"],1005.62,places=2)
        self.assertEqual(s["Registros"],245)
        self.assertEqual(len(separar(self.series["uf"])[1]),9)
        self.assertEqual(enriquecer(d,"dolar")["MM7"].isna().sum(),6)

    def test_sin_datos(self):
        df,meta=consultar("dolar",2025)
        self.assertTrue(df.empty)
        self.assertEqual(meta["Origen"],"Sin datos")

    def test_comparacion(self):
        niveles,base,cambios,coef=comparar({c:separar(self.series[c])[0] for c in ("dolar","uf")})
        self.assertEqual(len(niveles),245)
        self.assertEqual(len(cambios),244)
        self.assertTrue((base.iloc[0]==100).all())
        self.assertEqual(len(coef),2)
        print("Correlaciones:",coef.to_dict("records"))

    def test_exportaciones(self):
        hojas=hojas_dossier(self.actuales,self.series,self.fuentes,2026)
        libro=load_workbook(BytesIO(excel(hojas)),read_only=True)
        self.assertEqual(len(libro.sheetnames),14)
        self.assertEqual(libro["Historico dolar"].max_row,246)
        self.assertEqual(libro["UF futura"].max_row,10)
        self.assertEqual(libro["Historico UTM"].max_row,13)
        reporte=pdf(self.series,self.fuentes,2026)
        self.assertTrue(reporte.startswith(b"%PDF"))
        self.assertGreater(len(reporte),10000)

    def test_una_observacion_y_sin_series(self):
        df=self.series["utm"].head(1)
        self.assertTrue(pd.isna(resumen(df,"utm")["Volatilidad por registro"]))
        self.assertEqual(len(enriquecer(df,"utm")),1)
        vacio=self.series["utm"].iloc[:0]
        hojas=hojas_dossier(self.actuales,{"dolar":vacio,"uf":vacio,"utm":df},self.fuentes,2026)
        self.assertEqual(len(load_workbook(BytesIO(excel(hojas))).sheetnames),14)

if __name__=="__main__":
    unittest.main()
