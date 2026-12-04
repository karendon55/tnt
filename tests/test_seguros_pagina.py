"""
Tests de la página Configuración › Seguros: la tabla por años, guardar y borrar
renovaciones, y añadir, editar, dar de baja y reactivar seguros.

Los avisos viajan en la URL, que queda en el historial del navegador: nombran
el seguro y el año, nunca la prima. Datos inventados.
"""
import os
import re
import tempfile
import unittest
from datetime import date
from urllib.parse import parse_qs, urlsplit

_TMP = tempfile.mkdtemp(prefix="tnt-seguros-pagina-test-")
os.environ["TNT_DB"] = os.path.join(_TMP, "seguros-pagina.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.db import cursor, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import insurance  # noqa: E402

init_db()
client = TestClient(app, base_url="http://127.0.0.1:8000")
HOY = date.today().year


def _anios(pagina):
    """Los años de la cabecera de la tabla por años."""
    return [int(a) for a in re.findall(r'<th class="num">(\d{4})</th>', pagina)]


def _cuerpo(pagina):
    """El cuerpo de la tabla por años, que es la primera de la página."""
    return pagina.split("<tbody>", 1)[1].split("</tbody>", 1)[0]


def _pie(pagina):
    """La fila del total."""
    return pagina.split("<tfoot>", 1)[1].split("</tfoot>", 1)[0]


class _Base(unittest.TestCase):
    def setUp(self):
        self._vaciar()
        with cursor() as cur:
            padre = cur.execute("INSERT INTO categories(name, kind) VALUES ('Prueba seguros', 'expense')").lastrowid
            self.cat_a = cur.execute("INSERT INTO categories(name, parent_id, kind) "
                                     "VALUES ('Seguro de prueba A', ?, 'expense')", (padre,)).lastrowid
            self.cat_b = cur.execute("INSERT INTO categories(name, parent_id, kind) "
                                     "VALUES ('Seguro de prueba B', ?, 'expense')", (padre,)).lastrowid
            self.cuenta = cur.execute("INSERT INTO accounts(name, type) VALUES ('Banco', 'bank')").lastrowid
        self.addCleanup(self._vaciar)

    @staticmethod
    def _vaciar():
        with cursor() as cur:
            for sql in ("DELETE FROM insurance_years", "DELETE FROM insurances", "DELETE FROM transactions",
                        "DELETE FROM accounts",
                        "DELETE FROM categories WHERE name LIKE 'Seguro de prueba%' OR name = 'Prueba seguros'"):
                cur.execute(sql)

    def seguro(self, nombre, categoria=None, renovaciones=(), de_baja=False):
        with cursor() as cur:
            sid = insurance.create_insurance(cur, nombre, categoria)
            for anio, aseguradora, prima in renovaciones:
                insurance.save_renewal(cur, sid, anio, aseguradora, prima, None)
            if de_baja:
                insurance.set_archived(cur, sid, True)
        return sid

    def recibo(self, categoria, fecha, importe):
        with cursor() as cur:
            cur.execute("INSERT INTO transactions(account_id, date, amount, description, category_id, hash) "
                        "VALUES (?, ?, ?, 'RECIBO', ?, ?)", (self.cuenta, fecha, importe, categoria, f"h-{fecha}-{importe}"))

    def enviar(self, url, **datos):
        r = client.post(url, data=datos, follow_redirects=False)
        self.assertEqual(r.status_code, 303, r.text[:200])
        destino = urlsplit(r.headers["location"])
        self.assertEqual(destino.path, "/seguros")
        return parse_qs(destino.query), r.headers["location"]

    @staticmethod
    def renovaciones():
        with cursor() as cur:
            return [tuple(r) for r in cur.execute(
                "SELECT i.name, y.year, y.insurer, y.premium FROM insurance_years y "
                "JOIN insurances i ON i.id = y.insurance_id ORDER BY i.name, y.year")]


class TestPagina(_Base):
    def test_sin_seguros_dice_por_donde_empezar(self):
        pagina = client.get("/seguros").text
        self.assertIn("Todavía no sigues ningún seguro", pagina)
        self.assertIn('action="/seguros/nuevo"', pagina)
        self.assertNotIn('action="/seguros/renovacion"', pagina)

    def test_con_seguros_y_sin_primas_explica_que_falta(self):
        self.seguro("Hogar", self.cat_a)
        pagina = client.get("/seguros").text
        self.assertIn("Guarda la prima de la última renovación", pagina)
        self.assertIn('action="/seguros/renovacion"', pagina)

    def test_la_tabla_enseña_prima_subida_aseguradora_y_pagado(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 2, "Aseguradora A", 300.0), (HOY - 1, "Aseguradora B", 330.0)])
        self.seguro("Coche", self.cat_b, [(HOY - 1, "Aseguradora C", 500.0)])
        self.recibo(self.cat_a, f"{HOY - 1}-04-01", -330.0)
        pagina = client.get("/seguros").text
        for texto in ("300,00 €", "330,00 €", "+10,0%", "Aseguradora A", "Aseguradora B", "nueva",
                      "pagado 330,00 €", "Total", "830,00 €"):
            with self.subTest(texto=texto):
                self.assertIn(texto, pagina)
        for anio in (HOY - 2, HOY - 1, HOY):
            self.assertRegex(pagina, rf'<th[^>]*>\s*{anio}\s*</th>')
        self.assertIn('class="table-scroll"', pagina)

    def test_el_anio_en_curso_dice_lo_que_llevas(self):
        self.seguro("Hogar", self.cat_a, [(HOY, "Aseguradora A", 300.0)])
        self.recibo(self.cat_a, f"{HOY}-01-15", -100.0)
        self.assertIn("llevas 100,00 €", client.get("/seguros").text)

    def test_una_subida_va_en_rojo_y_una_bajada_en_verde(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 2, "A", 300.0), (HOY - 1, "A", 330.0)])
        self.seguro("Coche", self.cat_b, [(HOY - 2, "C", 500.0), (HOY - 1, "C", 450.0)])
        pagina = client.get("/seguros").text
        self.assertRegex(pagina, r'class="[^"]*amount-neg[^"]*"[^>]*>\s*\+10,0%')
        self.assertRegex(pagina, r'class="[^"]*amount-pos[^"]*"[^>]*>\s*-10,0%')

    def test_los_de_baja_se_ven_pero_no_se_ofrecen_para_renovar(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 1, "A", 300.0)])
        self.seguro("Moto", None, [(HOY - 2, "D", 120.0)], de_baja=True)
        pagina = client.get("/seguros").text
        self.assertRegex(_cuerpo(pagina), r"Moto\s*<span[^>]*>· de baja</span>")
        formulario = pagina.split('action="/seguros/renovacion"', 1)[1].split("</form>", 1)[0]
        self.assertIn(">Hogar<", formulario)
        self.assertNotIn(">Moto<", formulario)

    def test_todos_los_campos_tienen_etiqueta(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 1, "A", 300.0)])
        pagina = client.get("/seguros").text
        ids = re.findall(r'<(?:input|select)[^>]*\bid="([^"]+)"', pagina)
        self.assertTrue(ids)
        for campo in ids:
            with self.subTest(campo=campo):
                self.assertRegex(pagina, rf'<label[^>]*for="{re.escape(campo)}"')
        sueltos = re.findall(r'<(?:input|select)(?![^>]*\b(?:id|aria-label)=)(?![^>]*type="hidden")[^>]*>', pagina)
        self.assertEqual(sueltos, [], "campos sin etiqueta ni aria-label")

    def test_los_botones_de_icono_tienen_nombre(self):
        self.seguro("Hogar", self.cat_a, [(2025, "A", 300.0)])
        pagina = client.get("/seguros").text
        self.assertIn('aria-label="Borrar la renovación de 2025 de Hogar"', pagina)


class TestAnios(_Base):
    """La tabla enseña el año en curso y los dos anteriores, aunque estén vacíos;
    los de antes siguen en la lista de renovaciones guardadas."""

    def test_salen_el_anio_en_curso_y_los_dos_anteriores_aunque_esten_vacios(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 1, "A", 300.0)])
        pagina = client.get("/seguros").text
        self.assertEqual(_anios(pagina), [HOY - 2, HOY - 1, HOY])
        self.assertEqual(_cuerpo(pagina).count("—"), 2)           # las dos casillas sin nada

    def test_un_anio_de_antes_no_sale_pero_cuenta_para_la_subida_y_sigue_en_la_lista(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 3, "A", 280.0), (HOY - 2, "A", 308.0)])
        pagina = client.get("/seguros").text
        self.assertEqual(_anios(pagina), [HOY - 2, HOY - 1, HOY])
        self.assertIn("+10,0%", _cuerpo(pagina))                   # 280 -> 308
        self.assertIn(f'aria-label="Borrar la renovación de {HOY - 3} de Hogar"', pagina)

    def test_la_renovacion_del_anio_que_viene_suma_una_columna(self):
        self.seguro("Hogar", self.cat_a, [(HOY, "A", 300.0), (HOY + 1, "A", 330.0)])
        pagina = client.get("/seguros").text
        self.assertEqual(_anios(pagina), [HOY - 2, HOY - 1, HOY, HOY + 1])
        self.assertIn("+10,0%", _cuerpo(pagina))

    def test_un_seguro_de_baja_sin_nada_en_esos_anios_no_sale_en_la_tabla(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 1, "A", 300.0)])
        self.seguro("Moto", None, [(HOY - 5, "D", 120.0)], de_baja=True)
        pagina = client.get("/seguros").text
        self.assertNotIn("Moto", _cuerpo(pagina))
        self.assertIn('value="Moto"', pagina)                          # sigue en «Tus seguros»
        self.assertIn(f'aria-label="Borrar la renovación de {HOY - 5} de Moto"', pagina)

    def test_si_solo_hay_anios_de_antes_dice_que_falta_la_prima(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 4, "A", 300.0)])
        pagina = client.get("/seguros").text
        self.assertIn(f"De {HOY - 2} a {HOY} no hay primas ni recibos.", pagina)
        self.assertIn("Guarda la prima de la última renovación", pagina)
        self.assertNotIn("tabla-anios", pagina)
        self.assertIn(f'aria-label="Borrar la renovación de {HOY - 4} de Hogar"', pagina)

    def test_si_todos_estan_de_baja_y_sin_nada_en_esos_anios_dice_como_seguir(self):
        self.seguro("Moto", None, [(HOY - 4, "D", 120.0)], de_baja=True)
        pagina = client.get("/seguros").text
        self.assertIn(f"Todos tus seguros están de baja y de {HOY - 2} a {HOY}", pagina)
        self.assertNotIn("Guarda la prima", pagina)                     # no hay con qué guardarla
        self.assertNotIn('action="/seguros/renovacion"', pagina)

    def test_el_total_del_anio_siguiente_dice_cuantos_van_renovados(self):
        self.seguro("Hogar", self.cat_a, [(HOY, "A", 300.0), (HOY + 1, "A", 330.0)])
        self.seguro("Coche", self.cat_b, [(HOY, "C", 500.0)])
        pie = _pie(client.get("/seguros").text)
        self.assertIn("1 de 2 renovados", pie)
        self.assertEqual(pie.count("renovados"), 1)                     # el año en curso está completo

    def test_el_pie_solo_habla_de_los_anios_de_antes_si_los_hay(self):
        self.seguro("Hogar", self.cat_a, [(HOY - 1, "A", 300.0)])
        self.assertNotIn("De los años de antes", client.get("/seguros").text)
        self.seguro("Coche", self.cat_b, [(HOY - 3, "C", 500.0)])
        self.assertIn("De los años de antes quedan sus renovaciones", client.get("/seguros").text)


class TestRenovar(_Base):
    def setUp(self):
        super().setUp()
        self.hogar = self.seguro("Hogar", self.cat_a)

    def datos(self, **cambios):
        d = {"insurance_id": str(self.hogar), "year": "2026", "insurer": "Aseguradora A",
             "premium": "412.50", "note": ""}
        d.update(cambios)
        return d

    def test_guarda_y_lo_dice_sin_la_prima(self):
        q, destino = self.enviar("/seguros/renovacion", **self.datos())
        self.assertEqual(q["msg"], ["Renovación de 2026 de «Hogar» guardada."])
        self.assertNotIn("412", destino)
        self.assertEqual(self.renovaciones(), [("Hogar", 2026, "Aseguradora A", 412.5)])

    def test_acepta_la_coma_decimal(self):
        self.enviar("/seguros/renovacion", **self.datos(premium="412,5"))
        self.assertEqual(self.renovaciones(), [("Hogar", 2026, "Aseguradora A", 412.5)])

    def test_lo_que_no_vale_no_se_guarda(self):
        casos = [
            ({"premium": "0"}, "La prima tiene que ser una cantidad mayor que cero."),
            ({"premium": "-5"}, "La prima tiene que ser una cantidad mayor que cero."),
            ({"premium": "abc"}, "La prima tiene que ser una cantidad mayor que cero."),
            ({"premium": "1.234,50"}, "La prima tiene que ser una cantidad mayor que cero."),
            ({"year": "dos mil"}, f"El año tiene que estar entre 1990 y {insurance.max_year()}."),
            ({"year": "1900"}, f"El año tiene que estar entre 1990 y {insurance.max_year()}."),
            ({"insurer": "   "}, "Falta la aseguradora."),
            ({"insurance_id": str(self.hogar + 999)}, "Ese seguro ya no existe."),
        ]
        for cambio, error in casos:
            with self.subTest(**cambio):
                q, _ = self.enviar("/seguros/renovacion", **self.datos(**cambio))
                self.assertEqual(q["err"], [error])
        self.assertEqual(self.renovaciones(), [])

    def test_borrar_una_renovacion(self):
        self.enviar("/seguros/renovacion", **self.datos())
        with cursor() as cur:
            rid = cur.execute("SELECT id FROM insurance_years").fetchone()[0]
        q, _ = self.enviar(f"/seguros/renovacion/{rid}/borrar")
        self.assertEqual(q["msg"], ["Renovación de 2026 de «Hogar» borrada."])
        self.assertEqual(self.renovaciones(), [])
        q, _ = self.enviar(f"/seguros/renovacion/{rid}/borrar")
        self.assertEqual(q["err"], ["Esa renovación ya no estaba."])


class TestGestionarSeguros(_Base):
    def test_añadir_con_y_sin_categoria(self):
        q, _ = self.enviar("/seguros/nuevo", name="Hogar", category_id=str(self.cat_a))
        self.assertEqual(q["msg"], ["Seguro «Hogar» añadido."])
        self.enviar("/seguros/nuevo", name="Mascota", category_id="")
        with cursor() as cur:
            filas = [tuple(r) for r in cur.execute("SELECT name, category_id FROM insurances ORDER BY id")]
        self.assertEqual(filas, [("Hogar", self.cat_a), ("Mascota", None)])

    def test_añadir_lo_que_no_vale(self):
        self.seguro("Hogar", self.cat_a)
        casos = [({"name": "  ", "category_id": ""}, "Falta el nombre del seguro."),
                 ({"name": "Otro", "category_id": str(self.cat_a)}, "Esa categoría ya es la de «Hogar»."),
                 ({"name": "Otro", "category_id": "999999"}, "Esa categoría no existe."),
                 ({"name": "x" * 61, "category_id": ""}, "El nombre del seguro no puede pasar de 60 letras.")]
        for datos, error in casos:
            with self.subTest(**{k: v[:10] for k, v in datos.items()}):
                q, _ = self.enviar("/seguros/nuevo", **datos)
                self.assertEqual(q["err"], [error])

    def test_editar(self):
        sid = self.seguro("Hogar", self.cat_a)
        q, _ = self.enviar(f"/seguros/{sid}/editar", name="Hogar: mi casa", category_id=str(self.cat_b))
        self.assertEqual(q["msg"], ["Seguro «Hogar: mi casa» guardado."])
        with cursor() as cur:
            self.assertEqual(tuple(cur.execute("SELECT name, category_id FROM insurances").fetchone()),
                             ("Hogar: mi casa", self.cat_b))

    def test_dar_de_baja_y_reactivar(self):
        sid = self.seguro("Hogar", self.cat_a, [(2025, "A", 300.0)])
        q, _ = self.enviar(f"/seguros/{sid}/baja")
        self.assertEqual(q["msg"], ["«Hogar» dado de baja; su historia se queda."])
        q, _ = self.enviar(f"/seguros/{sid}/alta")
        self.assertEqual(q["msg"], ["«Hogar» reactivado."])
        q, _ = self.enviar(f"/seguros/{sid + 999}/baja")
        self.assertEqual(q["err"], ["Ese seguro ya no existe."])
        self.assertEqual(self.renovaciones(), [("Hogar", 2025, "A", 300.0)])


if __name__ == "__main__":
    unittest.main()
