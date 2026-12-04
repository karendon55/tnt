"""
Tests del servicio de Seguros: la prima de cada renovación, la subida frente
al año anterior y lo pagado según los recibos.

Cada seguro tiene su categoría; lo pagado es el neto de sus movimientos en el
año natural (un recibo devuelto se anula con su devolución). La subida es
frente al año inmediatamente anterior, y la del total cuenta solo los seguros
con prima los dos años: si no, añadir un seguro parecería una subida.

Las cifras esperadas están calculadas a mano. Datos inventados.
"""
import os
import tempfile
import unittest

_TMP = tempfile.mkdtemp(prefix="tnt-seguros-test-")
os.environ["TNT_DB"] = os.path.join(_TMP, "seguros.db")

from app.db import connect, cursor, init_db  # noqa: E402
from app.services import insurance  # noqa: E402

init_db()


def _seguro(id_, nombre, categoria, de_baja=0):
    return {"id": id_, "name": nombre, "category_id": categoria, "archived": de_baja}


def _renovacion(id_, seguro, anio, aseguradora, prima, nota=None):
    return {"id": id_, "insurance_id": seguro, "year": anio, "insurer": aseguradora,
            "premium": prima, "note": nota}


SEGUROS = [_seguro(1, "Hogar", 10), _seguro(2, "Coche", 11), _seguro(3, "Moto", None, de_baja=1)]
RENOVACIONES = [
    _renovacion(101, 1, 2024, "Aseguradora A", 300.0),
    _renovacion(102, 1, 2025, "aseguradora a ", 330.0, "sube el contenido"),
    _renovacion(103, 1, 2026, "Aseguradora B", 297.0),
    _renovacion(201, 2, 2025, "Aseguradora C", 500.0),
    _renovacion(202, 2, 2026, "Aseguradora C", 550.0),
    _renovacion(301, 3, 2024, "Aseguradora D", 120.0),
]
PAGADO = {(10, 2024): 300.0, (10, 2025): 330.0, (10, 2026): 0.0, (11, 2023): 480.0, (11, 2026): 275.0}


class TestTabla(unittest.TestCase):
    def setUp(self):
        self.t = insurance.build_table(SEGUROS, RENOVACIONES, PAGADO, 2026)
        self.fila = {r.name: r for r in self.t.rows}

    def test_los_anios_son_el_actual_y_los_dos_anteriores(self):
        self.assertEqual(self.t.years, [2024, 2025, 2026])

    def test_los_de_baja_van_al_final(self):
        self.assertEqual([(r.name, r.archived) for r in self.t.rows],
                         [("Hogar", False), ("Coche", False), ("Moto", True)])

    def test_la_subida_es_frente_al_anio_anterior(self):
        hogar = self.fila["Hogar"].cells
        self.assertIsNone(hogar[2024].change_pct)                  # no hay 2023
        self.assertAlmostEqual(hogar[2025].change_pct, 10.0)       # 300 -> 330
        self.assertAlmostEqual(hogar[2026].change_pct, -10.0)      # 330 -> 297

    def test_sin_prima_el_anio_anterior_no_hay_subida(self):
        coche = self.fila["Coche"].cells
        self.assertIsNone(coche[2025].change_pct)                  # 2024 sin prima
        self.assertAlmostEqual(coche[2026].change_pct, 10.0)       # 500 -> 550

    def test_un_cambio_de_aseguradora_se_marca(self):
        hogar = self.fila["Hogar"].cells
        self.assertFalse(hogar[2024].new_insurer)                  # el primero no es un cambio
        self.assertFalse(hogar[2025].new_insurer)                  # mismo nombre, otras mayúsculas
        self.assertTrue(hogar[2026].new_insurer)
        self.assertEqual((hogar[2025].insurer, hogar[2025].note), ("aseguradora a ", "sube el contenido"))
        self.assertEqual(hogar[2025].renewal_id, 102)

    def test_lo_pagado_sale_de_su_categoria_y_anio(self):
        hogar, coche, moto = (self.fila[n].cells for n in ("Hogar", "Coche", "Moto"))
        self.assertEqual((hogar[2024].paid, hogar[2026].paid), (300.0, 0.0))
        self.assertEqual(coche[2023].paid, 480.0)                  # recibos sin prima tecleada
        self.assertIsNone(coche[2023].premium)
        self.assertIsNone(coche[2025].paid)                        # ese año no hay recibos
        self.assertIsNone(moto[2024].paid)                         # sin categoría, no se sabe
        self.assertNotIn(2025, moto)

    def test_un_anio_sin_nada_no_tiene_celda(self):
        self.assertNotIn(2024, self.fila["Coche"].cells)

    def test_el_total_suma_y_la_subida_es_a_igualdad_de_seguros(self):
        tot = self.t.totals
        self.assertNotIn(2023, tot)                                 # fuera de la tabla
        self.assertEqual((tot[2024].premium, tot[2024].change_pct, tot[2024].paid), (420.0, None, 300.0))
        # 2025: solo Hogar tiene prima en 2024 y 2025 (300 -> 330); el Coche entra
        # ese año y la Moto ya no está: no cuentan para la subida.
        self.assertEqual(tot[2025].premium, 830.0)
        self.assertAlmostEqual(tot[2025].change_pct, 10.0)
        # 2026: Hogar y Coche, 830 -> 847.
        self.assertEqual((tot[2026].premium, tot[2026].paid), (847.0, 275.0))
        self.assertAlmostEqual(tot[2026].change_pct, (847 - 830) / 830 * 100)

    def test_un_anio_con_recibos_y_sin_prima_no_entra_en_la_subida_del_total(self):
        # El Coche tiene recibos en 2024 pero su prima no se tecleó: en 2025 no
        # hay con qué compararlo, y el total sube solo por el Hogar (300 -> 330).
        t = insurance.build_table(
            [_seguro(1, "Hogar", 10), _seguro(2, "Coche", 11)],
            [_renovacion(1, 1, 2024, "A", 300.0), _renovacion(2, 1, 2025, "A", 330.0),
             _renovacion(3, 2, 2025, "C", 500.0)],
            {(11, 2024): 480.0}, 2026)
        self.assertIsNone(t.rows[1].cells[2024].premium)
        self.assertAlmostEqual(t.totals[2025].change_pct, 10.0)

    def test_un_seguro_de_baja_va_al_final_aunque_sea_el_mas_antiguo(self):
        t = insurance.build_table([_seguro(1, "Moto", None, de_baja=1), _seguro(2, "Hogar", 10)], [], {}, 2026)
        self.assertEqual([r.name for r in t.rows], ["Hogar", "Moto"])

    def test_sin_nada_salen_los_tres_anios_vacios(self):
        vacia = insurance.build_table(SEGUROS, [], {}, 2026)
        self.assertEqual(vacia.years, [2024, 2025, 2026])
        self.assertEqual((vacia.totals[2024], vacia.totals[2025]), (insurance.Total(None, None, None),) * 2)
        self.assertEqual(vacia.totals[2026], insurance.Total(None, None, None, (0, 2)))  # faltan las dos del año
        self.assertTrue(vacia.empty)
        self.assertEqual([r.cells for r in vacia.rows], [{}, {}, {}])


class _ConBase(unittest.TestCase):
    def setUp(self):
        self._vaciar()
        with cursor() as cur:
            padre = cur.execute("INSERT INTO categories(name, kind) VALUES ('Prueba seguros', 'expense')").lastrowid
            self.cat_hogar = cur.execute("INSERT INTO categories(name, parent_id, kind) "
                                         "VALUES ('Seguro de prueba A', ?, 'expense')", (padre,)).lastrowid
            self.cat_coche = cur.execute("INSERT INTO categories(name, parent_id, kind) "
                                         "VALUES ('Seguro de prueba B', ?, 'expense')", (padre,)).lastrowid
            self.cuenta = cur.execute("INSERT INTO accounts(name, type) VALUES ('Banco', 'bank')").lastrowid
        self.addCleanup(self._vaciar)

    @staticmethod
    def _vaciar():
        with cursor() as cur:
            cur.execute("DELETE FROM insurance_years")
            cur.execute("DELETE FROM insurances")
            cur.execute("DELETE FROM transactions")
            cur.execute("DELETE FROM accounts")
            cur.execute("DELETE FROM categories WHERE name LIKE 'Seguro de prueba%' OR name = 'Prueba seguros'")

    def recibo(self, cur, categoria, fecha, importe, traspaso=None):
        cur.execute("INSERT INTO transactions(account_id, date, amount, description, category_id, transfer_id, hash) "
                    "VALUES (?, ?, ?, 'RECIBO SEGURO', ?, ?, ?)",
                    (self.cuenta, fecha, importe, categoria, traspaso, f"h-{categoria}-{fecha}-{importe}"))

    @staticmethod
    def renovaciones():
        with cursor() as cur:
            return [tuple(r) for r in cur.execute(
                "SELECT insurance_id, year, insurer, premium, note FROM insurance_years ORDER BY insurance_id, year")]


class TestPagado(_ConBase):
    def test_neto_por_categoria_y_anio_natural(self):
        with cursor() as cur:
            self.recibo(cur, self.cat_hogar, "2025-03-01", -100.0)
            self.recibo(cur, self.cat_hogar, "2025-03-05", 100.0)       # el recibo devuelto
            self.recibo(cur, self.cat_hogar, "2025-06-01", -50.0)
            self.recibo(cur, self.cat_hogar, "2026-01-10", -60.25)
            self.recibo(cur, self.cat_coche, "2026-02-01", -20.0)       # otra categoría
            otro = cur.execute("SELECT id FROM transactions LIMIT 1").fetchone()[0]
            self.recibo(cur, self.cat_hogar, "2026-02-01", -999.0, traspaso=otro)
            pagado = insurance.paid_by_category_year(cur, [self.cat_hogar])
        self.assertEqual(pagado, {(self.cat_hogar, 2025): 50.0, (self.cat_hogar, 2026): 60.25})

    def test_sin_categorias_no_pregunta_nada(self):
        with cursor() as cur:
            self.assertEqual(insurance.paid_by_category_year(cur, []), {})


class TestCargar(_ConBase):
    def test_tres_consultas_y_la_misma_tabla(self):
        with cursor() as cur:
            hogar = insurance.create_insurance(cur, "Hogar", self.cat_hogar)
            coche = insurance.create_insurance(cur, "Coche", self.cat_coche)
            for anio, prima in ((2024, 300.0), (2025, 330.0), (2026, 297.0)):
                insurance.save_renewal(cur, hogar, anio, "Aseguradora A", prima, None)
                insurance.save_renewal(cur, coche, anio, "Aseguradora C", prima + 200, None)
                self.recibo(cur, self.cat_hogar, f"{anio}-05-01", -prima)
        con = connect()
        consultas = []
        con.set_trace_callback(lambda sql: consultas.append(sql) if sql.lstrip().upper().startswith("SELECT") else None)
        tabla = insurance.load(con.cursor(), 2026)
        con.close()
        self.assertEqual(len(consultas), 3, consultas)
        self.assertEqual(tabla.years, [2024, 2025, 2026])
        fila = {r.name: r for r in tabla.rows}
        self.assertEqual((fila["Hogar"].cells[2025].premium, fila["Hogar"].cells[2025].paid), (330.0, 330.0))
        self.assertAlmostEqual(fila["Coche"].cells[2026].change_pct, (497 - 530) / 530 * 100)


class TestRenovaciones(_ConBase):
    def setUp(self):
        super().setUp()
        with cursor() as cur:
            self.hogar = insurance.create_insurance(cur, "Hogar", self.cat_hogar)

    def test_guardar_y_el_mismo_anio_sustituye(self):
        with cursor() as cur:
            insurance.save_renewal(cur, self.hogar, 2026, "  Aseguradora A ", 300.0, "  ")
            insurance.save_renewal(cur, self.hogar, 2026, "Aseguradora B", 310.5, " cambio ")
        self.assertEqual(self.renovaciones(), [(self.hogar, 2026, "Aseguradora B", 310.5, "cambio")])

    def test_rechaza_lo_que_no_es_una_renovacion(self):
        malas = [(2026, "A", 0.0), (2026, "A", -5.0), (2026, "A", float("nan")), (2026, "A", float("inf")),
                 (2026, "  ", 300.0), (1989, "A", 300.0), (insurance.max_year() + 1, "A", 300.0)]
        for anio, aseguradora, prima in malas:
            with self.subTest(anio=anio, aseguradora=aseguradora, prima=prima):
                with cursor() as cur:
                    with self.assertRaises(ValueError):
                        insurance.save_renewal(cur, self.hogar, anio, aseguradora, prima, None)
        self.assertEqual(self.renovaciones(), [])

    def test_no_guarda_en_un_seguro_que_no_existe(self):
        with cursor() as cur:
            with self.assertRaisesRegex(ValueError, "Ese seguro ya no existe"):
                insurance.save_renewal(cur, self.hogar + 999, 2026, "A", 300.0, None)

    def test_borrar_dice_de_que_seguro_y_anio_era(self):
        with cursor() as cur:
            insurance.save_renewal(cur, self.hogar, 2025, "A", 300.0, None)
            insurance.save_renewal(cur, self.hogar, 2026, "A", 310.0, None)
            id_2025 = cur.execute("SELECT id FROM insurance_years WHERE year = 2025").fetchone()[0]
            self.assertEqual(insurance.delete_renewal(cur, id_2025), ("Hogar", 2025))
            self.assertIsNone(insurance.delete_renewal(cur, id_2025))
        self.assertEqual(self.renovaciones(), [(self.hogar, 2026, "A", 310.0, None)])


class TestSeguros(_ConBase):
    def test_crear_con_o_sin_categoria(self):
        with cursor() as cur:
            insurance.create_insurance(cur, "  Hogar  ", self.cat_hogar)
            insurance.create_insurance(cur, "Mascota", None)
            filas = [tuple(r) for r in cur.execute("SELECT name, category_id, archived FROM insurances ORDER BY id")]
        self.assertEqual(filas, [("Hogar", self.cat_hogar, 0), ("Mascota", None, 0)])

    def test_una_categoria_es_de_un_solo_seguro(self):
        with cursor() as cur:
            insurance.create_insurance(cur, "Hogar", self.cat_hogar)
            with self.assertRaisesRegex(ValueError, "Esa categoría ya es la de «Hogar»"):
                insurance.create_insurance(cur, "Otro", self.cat_hogar)

    def test_rechaza_sin_nombre_o_con_una_categoria_que_no_existe(self):
        with cursor() as cur:
            with self.assertRaisesRegex(ValueError, "Falta el nombre del seguro"):
                insurance.create_insurance(cur, "   ", None)
            with self.assertRaisesRegex(ValueError, "Esa categoría no existe"):
                insurance.create_insurance(cur, "Hogar", 999999)

    def test_editar_nombre_y_categoria(self):
        with cursor() as cur:
            hogar = insurance.create_insurance(cur, "Hogar", self.cat_hogar)
            coche = insurance.create_insurance(cur, "Coche", self.cat_coche)
            insurance.update_insurance(cur, hogar, "Hogar: mi casa", None)
            insurance.update_insurance(cur, coche, "Coche", self.cat_hogar)     # la deja libre Hogar
            with self.assertRaisesRegex(ValueError, "Esa categoría ya es la de «Coche»"):
                insurance.update_insurance(cur, hogar, "Hogar: mi casa", self.cat_hogar)
            filas = [tuple(r) for r in cur.execute("SELECT name, category_id FROM insurances ORDER BY id")]
        self.assertEqual(filas, [("Hogar: mi casa", None), ("Coche", self.cat_hogar)])

    def test_dar_de_baja_y_reactivar_sin_perder_la_historia(self):
        with cursor() as cur:
            hogar = insurance.create_insurance(cur, "Hogar", self.cat_hogar)
            insurance.save_renewal(cur, hogar, 2025, "A", 300.0, None)
            self.assertEqual(insurance.set_archived(cur, hogar, True), "Hogar")
            self.assertEqual(cur.execute("SELECT archived FROM insurances").fetchone()[0], 1)
            self.assertEqual(insurance.set_archived(cur, hogar, False), "Hogar")
            self.assertIsNone(insurance.set_archived(cur, hogar + 999, True))
        self.assertEqual(self.renovaciones(), [(hogar, 2025, "A", 300.0, None)])

    def test_si_se_borra_su_categoria_el_seguro_se_queda_sin_ella(self):
        with cursor() as cur:
            hogar = insurance.create_insurance(cur, "Hogar", self.cat_hogar)
            cur.execute("DELETE FROM categories WHERE id = ?", (self.cat_hogar,))
            self.assertEqual(cur.execute("SELECT category_id FROM insurances WHERE id = ?", (hogar,)).fetchone()[0],
                             None)


if __name__ == "__main__":
    unittest.main()
