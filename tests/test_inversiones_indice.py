"""
Tests de la cifra del índice de referencia en Inversiones: guardarla con la
valoración, borrarla y ver el fondo frente a ella.

El informe de Indexa da la rentabilidad del índice «desde el inicio» hasta el
último mes publicado, normalmente el anterior al del informe; el formulario lo
propone así y la cifra se guarda en el último día de ese mes. Si la cifra no
vale, no se guarda nada del formulario, tampoco la valoración: guardar media
cosa obliga a adivinar qué entró.

La base es temporal y propia; cada test limpia al entrar y al salir porque
`unittest discover` comparte proceso. Datos inventados.
"""
import html
import json
import os
import re
import tempfile
import unittest
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

_TMP = tempfile.mkdtemp(prefix="tnt-inversiones-indice-test-")
os.environ["TNT_DB"] = os.path.join(_TMP, "inversiones-indice.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.db import cursor, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import benchmark  # noqa: E402
from app.services.balances import contributed  # noqa: E402

init_db()
client = TestClient(app, base_url="http://127.0.0.1:8000")


class _Base(unittest.TestCase):
    def setUp(self):
        self._vaciar()
        with cursor() as cur:
            cur.execute("INSERT INTO accounts(name, type, initial_balance) "
                        "VALUES ('Fondo de prueba', 'investment', 20000)")
            self.fondo = cur.lastrowid
        self.addCleanup(self._vaciar)

    @staticmethod
    def _vaciar():
        with cursor() as cur:
            for tabla in ("account_benchmarks", "account_valuations", "transactions", "accounts"):
                cur.execute(f"DELETE FROM {tabla}")

    @staticmethod
    def valoraciones():
        with cursor() as cur:
            return [(r["date"], r["value"]) for r in cur.execute(
                "SELECT date, value FROM account_valuations ORDER BY date")]

    @staticmethod
    def indice():
        with cursor() as cur:
            return [(r["date"], r["since_inception_pct"]) for r in cur.execute(
                "SELECT date, since_inception_pct FROM account_benchmarks ORDER BY date")]

    def poner(self, valoraciones=(), indice=(), flujos=()):
        with cursor() as cur:
            for fecha, valor in valoraciones:
                cur.execute("INSERT INTO account_valuations(account_id, date, value) VALUES (?, ?, ?)",
                            (self.fondo, fecha, valor))
            for fecha, pct in indice:
                benchmark.save_index(cur, self.fondo, date.fromisoformat(fecha), pct)
            for fecha, importe in flujos:
                cur.execute("INSERT INTO transactions(account_id, date, amount, description, hash) "
                            "VALUES (?, ?, ?, 'APORTACION', ?)", (self.fondo, fecha, importe, f"h-{fecha}"))

    def guardar(self, **campos):
        datos = {"date": "2026-11-30", "value": "20500", "note": "",
                 "index_pct": "", "index_date": "2026-10-31"}
        datos.update(campos)
        r = client.post(f"/cuentas/{self.fondo}/valoracion", data=datos, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        destino = urlsplit(r.headers["location"])
        return destino.path, parse_qs(destino.query), r.headers["location"]

    @staticmethod
    def serie(pagina: str) -> dict:
        m = re.search(r'class="fund-chart"[^>]*data-serie="([^"]*)"', pagina)
        return json.loads(html.unescape(m.group(1)))


class TestGuardarConLaValoracion(_Base):
    def test_guarda_las_dos_cosas_y_lo_dice(self):
        ruta, q, _ = self.guardar(index_pct="4,2")
        self.assertEqual(ruta, "/inversiones")
        self.assertEqual(q["msg"], ["Valoración del 30/11/2026 e índice de octubre de 2026 guardados."])
        self.assertEqual(self.valoraciones(), [("2026-11-30", 20500.0)])
        self.assertEqual(self.indice(), [("2026-10-31", 4.2)])

    def test_ni_la_cifra_ni_el_valor_viajan_en_la_url(self):
        # El aviso va en la URL, y la URL queda en el historial del navegador.
        *_, destino = self.guardar(index_pct="4,2")
        for dato in ("4,2", "4.2", "4%2C2", "20500"):
            self.assertNotIn(dato, destino)

    def test_sin_cifra_del_indice_solo_guarda_la_valoracion(self):
        _, q, _ = self.guardar(index_pct="  ")
        self.assertEqual(q["msg"], ["Valoración del 30/11/2026 guardada."])
        self.assertEqual(self.valoraciones(), [("2026-11-30", 20500.0)])
        self.assertEqual(self.indice(), [])

    def test_el_mes_se_guarda_en_su_ultimo_dia(self):
        self.guardar(index_pct="4,2", index_date="2026-10-05")
        self.assertEqual(self.indice(), [("2026-10-31", 4.2)])

    def test_puede_ser_del_mismo_mes_que_el_informe(self):
        # El de septiembre de 2025 trae el índice hasta septiembre, no hasta agosto.
        self.guardar(date="2025-09-30", index_pct="2,9", index_date="2025-09-30")
        self.assertEqual(self.indice(), [("2025-09-30", 2.9)])

    def test_el_mismo_mes_sustituye_la_cifra(self):
        self.guardar(index_pct="4,2")
        self.guardar(index_pct="4,3")
        self.assertEqual(self.indice(), [("2026-10-31", 4.3)])


class TestSiLaCifraNoVale(_Base):
    def comprobar_que_no_guarda(self, error, **campos):
        ruta, q, _ = self.guardar(**campos)
        self.assertEqual(ruta, "/inversiones")
        self.assertNotIn("msg", q)
        self.assertEqual(q["err"], [error])
        self.assertEqual(self.valoraciones(), [], "la valoración no puede quedarse a medias")
        self.assertEqual(self.indice(), [])

    def test_una_cifra_que_no_es_un_porcentaje(self):
        for pct in ("abc", "nan", "inf", "4,2,7", "-100", "-150", "1000"):
            with self.subTest(pct=pct):
                self.comprobar_que_no_guarda(
                    "La cifra del índice tiene que ser un porcentaje como 4,2, "
                    "mayor que -100 % y menor que 1.000 %.", index_pct=pct)

    def test_sin_mes(self):
        self.comprobar_que_no_guarda("Falta el mes del índice.", index_pct="4,2", index_date="  ")

    def test_con_un_mes_imposible(self):
        for mes in ("2026-13-01", "octubre"):
            with self.subTest(mes=mes):
                self.comprobar_que_no_guarda("El mes del índice no es una fecha válida.",
                                             index_pct="4,2", index_date=mes)

    def test_el_indice_no_puede_ser_de_despues_del_informe(self):
        self.comprobar_que_no_guarda("El índice no puede ser de un mes posterior al del informe.",
                                     index_pct="4,2", index_date="2026-12-31")

    def test_si_la_valoracion_no_vale_tampoco_entra_el_indice(self):
        self.comprobar_que_no_guarda("El valor tiene que ser una cantidad igual o mayor que cero.",
                                     value="-5", index_pct="4,2")


class TestBorrar(_Base):
    def test_borra_solo_esa_cifra_y_vuelve_diciendo_el_mes(self):
        self.poner(valoraciones=[("2026-10-31", 20400.0)], indice=[("2026-09-30", 4.1), ("2026-10-31", 4.2)])
        with cursor() as cur:
            septiembre = next(f["id"] for f in benchmark.load_index(cur, self.fondo)
                              if f["date"] == date(2026, 9, 30))
        r = client.post(f"/inversiones/indice/{septiembre}/borrar", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        destino = urlsplit(r.headers["location"])
        self.assertEqual(destino.path, "/inversiones")
        self.assertEqual(parse_qs(destino.query)["msg"], ["Cifra del índice de septiembre de 2026 borrada."])
        self.assertEqual(self.indice(), [("2026-10-31", 4.2)])
        self.assertEqual(self.valoraciones(), [("2026-10-31", 20400.0)])

    def test_una_que_ya_no_estaba(self):
        r = client.post("/inversiones/indice/999999/borrar", follow_redirects=False)
        self.assertEqual(parse_qs(urlsplit(r.headers["location"]).query)["err"],
                         ["Esa cifra del índice ya no estaba."])


class TestPagina(_Base):
    def test_el_formulario_propone_el_mes_anterior_al_del_informe(self):
        # Calculado aquí a mano: el informe propone el cierre del mes pasado, y
        # el índice, el cierre del mes anterior a ese.
        hoy = date.today()
        informe = hoy.replace(day=1) - timedelta(days=1)
        indice = informe.replace(day=1) - timedelta(days=1)
        pagina = client.get("/inversiones").text
        m = re.search(rf'id="idx-date-{self.fondo}"[^>]*value="([^"]+)"', pagina, re.S)
        self.assertIsNotNone(m, "falta el campo del mes del índice")
        self.assertEqual(m.group(1), indice.isoformat())

    def test_los_dos_campos_nuevos_tienen_etiqueta(self):
        pagina = client.get("/inversiones").text
        for campo in (f"idx-pct-{self.fondo}", f"idx-date-{self.fondo}"):
            with self.subTest(campo=campo):
                self.assertRegex(pagina, rf'<label for="{campo}">[^<]+</label>')

    def test_sin_dos_meses_que_comparar_no_hay_conmutador(self):
        self.poner(valoraciones=[("2026-09-30", 20300.0), ("2026-10-31", 20400.0)],
                   indice=[("2026-10-31", 4.2)])
        pagina = client.get("/inversiones").text
        self.assertNotIn('data-vista="indice"', pagina)
        self.assertIn("Para comparar tu fondo con su índice", pagina)
        self.assertIsNone(self.serie(pagina)["indice"])

    def test_con_dos_meses_aparecen_el_conmutador_y_la_serie(self):
        self.poner(valoraciones=[("2026-08-31", 20200.0), ("2026-09-30", 20300.0), ("2026-10-31", 20400.0)],
                   indice=[("2026-08-31", 4.0), ("2026-09-30", 4.104)],
                   flujos=[("2026-09-15", 50.0)])
        pagina = client.get("/inversiones").text
        self.assertIn('data-vista="valor"', pagina)
        self.assertIn('data-vista="indice"', pagina)
        self.assertRegex(pagina, r'data-vista="valor"\s+aria-pressed="true"')
        self.assertRegex(pagina, r'data-vista="indice"\s+aria-pressed="false"')
        self.assertNotIn("Para comparar tu fondo con su índice", pagina)
        # La gráfica enseña lo que calcula el servicio, no otra cuenta.
        esperada = benchmark.compare(
            [(date(2026, 8, 31), 20200.0), (date(2026, 9, 30), 20300.0), (date(2026, 10, 31), 20400.0)],
            [(date(2026, 9, 15), 50.0)], [(date(2026, 8, 31), 4.0), (date(2026, 9, 30), 4.104)])
        indice = self.serie(pagina)["indice"]
        self.assertEqual(indice["labels"], ["ago 26", "sep 26", "oct 26"])
        self.assertEqual(indice["fund"], [round(v, 4) for v in esperada.fund])
        self.assertEqual(indice["index"], [None if v is None else round(v, 4) for v in esperada.index])
        self.assertIn("hasta septiembre de 2026", pagina)

    def test_la_serie_del_valor_sigue_dando_lo_aportado_de_cada_fecha(self):
        self.poner(valoraciones=[("2026-08-31", 20200.0), ("2026-09-30", 20300.0), ("2026-10-31", 20400.0)],
                   flujos=[("2026-09-15", 50.0), ("2026-10-31", 25.0)])
        valor = self.serie(client.get("/inversiones").text)["valor"]
        with cursor() as cur:
            esperado = [contributed(cur, self.fondo, f) for f in ("2026-08-31", "2026-09-30", "2026-10-31")]
        self.assertEqual(valor["contributed"], esperado)
        self.assertEqual(valor["value"], [20200.0, 20300.0, 20400.0])
        self.assertEqual(valor["labels"], ["ago 26", "sep 26", "oct 26"])

    def test_el_historico_del_indice_tiene_su_boton_de_borrar(self):
        self.poner(valoraciones=[("2026-10-31", 20400.0)], indice=[("2026-09-30", 4.1), ("2026-10-31", 4.2)])
        pagina = client.get("/inversiones").text
        self.assertIn("Histórico del índice (2)", pagina)
        self.assertIn('aria-label="Borrar la cifra del índice de octubre de 2026 de Fondo de prueba"', pagina)
        self.assertIn("+4,2%", pagina)


if __name__ == "__main__":
    unittest.main()
