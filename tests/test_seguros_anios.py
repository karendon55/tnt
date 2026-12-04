"""
Tests de los años de la tabla de Seguros: el año en curso y los dos
anteriores, y los siguientes hasta el último con alguna renovación guardada
(la carta de enero llega en diciembre).

Los años de antes no salen en la tabla, pero cuentan para la subida del primero
y siguen en las celdas de cada seguro, que es de donde sale la lista de
renovaciones guardadas. Un seguro de baja sin nada en esos años no sale.

El año en curso entra como parámetro: estos tests no dependen de la fecha. Las
cifras esperadas están calculadas a mano. Datos inventados.
"""
import unittest

from app.services import insurance


def _seguro(id_, nombre, categoria, de_baja=0):
    return {"id": id_, "name": nombre, "category_id": categoria, "archived": de_baja}


def _renovacion(id_, seguro, anio, aseguradora, prima):
    return {"id": id_, "insurance_id": seguro, "year": anio, "insurer": aseguradora,
            "premium": prima, "note": None}


class TestQueAnios(unittest.TestCase):
    def test_el_anio_en_curso_y_los_dos_anteriores(self):
        self.assertEqual(insurance.shown_years(2026, []), [2024, 2025, 2026])

    def test_los_anios_de_antes_no_alargan_la_tabla(self):
        self.assertEqual(insurance.shown_years(2026, [2019, 2023, 2025]), [2024, 2025, 2026])

    def test_una_renovacion_del_anio_que_viene_suma_una_columna(self):
        self.assertEqual(insurance.shown_years(2026, [2025, 2027]), [2024, 2025, 2026, 2027])

    def test_sin_huecos_hasta_la_ultima_renovacion(self):
        self.assertEqual(insurance.shown_years(2026, [2028]), [2024, 2025, 2026, 2027, 2028])

    def test_un_anio_disparatado_no_estira_la_tabla(self):
        # El formulario deja guardar hasta dos años por delante; lo que entre por
        # otro camino (una copia restaurada) no pasa de ahí.
        self.assertEqual(insurance.shown_years(2026, [20260]), [2024, 2025, 2026, 2027, 2028])


# Hogar: 2023 (fuera de la tabla) 300, 2024 330, 2025 297; nada en 2026.
# Coche: 2022 400, recibos de 2023 sin prima, 2024 500 y 2025 550.
# Moto, de baja: solo 2022. Barco, de baja: 2024.
SEGUROS = [_seguro(1, "Hogar", 10), _seguro(2, "Coche", 11),
           _seguro(3, "Moto", None, de_baja=1), _seguro(4, "Barco", None, de_baja=1)]
RENOVACIONES = [
    _renovacion(101, 1, 2023, "Aseguradora A", 300.0),
    _renovacion(102, 1, 2024, "Aseguradora A", 330.0),
    _renovacion(103, 1, 2025, "Aseguradora B", 297.0),
    _renovacion(201, 2, 2022, "Aseguradora C", 400.0),
    _renovacion(202, 2, 2024, "Aseguradora C", 500.0),
    _renovacion(203, 2, 2025, "Aseguradora C", 550.0),
    _renovacion(301, 3, 2022, "Aseguradora D", 120.0),
    _renovacion(401, 4, 2024, "Aseguradora E", 100.0),
]
PAGADO = {(11, 2023): 480.0, (10, 2025): 297.0}


class TestTablaDeTresAnios(unittest.TestCase):
    def setUp(self):
        self.t = insurance.build_table(SEGUROS, RENOVACIONES, PAGADO, 2026)
        self.fila = {r.name: r for r in self.t.rows}

    def test_salen_tres_anios_aunque_el_ultimo_este_vacio(self):
        self.assertEqual(self.t.years, [2024, 2025, 2026])
        self.assertEqual(sorted(self.t.totals), [2024, 2025, 2026])
        # Al Hogar y al Coche, los dos activos, les falta la prima del año en curso.
        self.assertEqual(self.t.totals[2026], insurance.Total(None, None, None, (0, 2)))
        self.assertIsNone(self.t.totals[2024].partial)              # un año pasado no avisa

    def test_el_primer_anio_sube_frente_al_de_antes_aunque_no_salga(self):
        hogar = self.fila["Hogar"].cells
        self.assertAlmostEqual(hogar[2024].change_pct, 10.0)        # 300 -> 330
        self.assertFalse(hogar[2024].new_insurer)
        self.assertTrue(hogar[2025].new_insurer)
        self.assertAlmostEqual(hogar[2025].change_pct, -10.0)       # 330 -> 297
        self.assertIsNone(self.fila["Coche"].cells[2024].change_pct)  # 2023 sin prima

    def test_los_anios_de_antes_siguen_en_las_celdas(self):
        # De ahí sale la lista de renovaciones guardadas, con todas.
        self.assertEqual(self.fila["Hogar"].cells[2023].renewal_id, 101)
        self.assertEqual(self.fila["Coche"].cells[2022].premium, 400.0)
        self.assertEqual((self.fila["Coche"].cells[2023].premium, self.fila["Coche"].cells[2023].paid),
                         (None, 480.0))
        self.assertEqual(self.fila["Moto"].cells[2022].insurer, "Aseguradora D")

    def test_el_total_del_primer_anio_tambien_compara_con_el_de_antes(self):
        tot = self.t.totals
        # 2024: 330 + 500 + 100 = 930. Con prima en 2023 y 2024 solo está el
        # Hogar (300 -> 330): el Coche de 2023 solo tiene recibos.
        self.assertEqual((tot[2024].premium, tot[2024].paid), (930.0, None))
        self.assertAlmostEqual(tot[2024].change_pct, 10.0)
        # 2025: Hogar y Coche, 830 -> 847.
        self.assertEqual((tot[2025].premium, tot[2025].paid), (847.0, 297.0))
        self.assertAlmostEqual(tot[2025].change_pct, (847 - 830) / 830 * 100)
        self.assertNotIn(2023, tot)

    def test_un_seguro_de_baja_sin_nada_en_esos_anios_no_sale_en_la_tabla(self):
        self.assertEqual([r.name for r in self.t.shown_rows], ["Hogar", "Coche", "Barco"])
        self.assertEqual([r.name for r in self.t.rows], ["Hogar", "Coche", "Moto", "Barco"])

    def test_uno_activo_sale_aunque_no_tenga_nada(self):
        t = insurance.build_table([_seguro(1, "Hogar", 10), _seguro(2, "Mascota", None)],
                                  [_renovacion(1, 1, 2026, "A", 300.0)], {}, 2026)
        self.assertEqual([r.name for r in t.shown_rows], ["Hogar", "Mascota"])
        self.assertEqual(t.rows[1].cells, {})
        self.assertFalse(t.empty)

    def test_vacia_si_en_esos_anios_no_hay_nada(self):
        solo_viejos = insurance.build_table([_seguro(1, "Hogar", 10)],
                                            [_renovacion(1, 1, 2020, "A", 300.0)], {(10, 2021): 50.0}, 2026)
        self.assertTrue(solo_viejos.empty)
        self.assertEqual(solo_viejos.years, [2024, 2025, 2026])
        self.assertFalse(self.t.empty)

    def test_una_renovacion_disparatada_sigue_en_las_celdas_para_borrarla(self):
        t = insurance.build_table([_seguro(1, "Hogar", 10)], [_renovacion(7, 1, 20260, "A", 300.0)], {}, 2026)
        self.assertEqual(t.years, [2024, 2025, 2026, 2027, 2028])
        self.assertEqual(t.rows[0].cells[20260].renewal_id, 7)
        self.assertTrue(t.empty)

    def test_la_renovacion_del_anio_que_viene_tiene_su_subida(self):
        t = insurance.build_table([_seguro(1, "Hogar", 10)],
                                  [_renovacion(1, 1, 2026, "A", 300.0), _renovacion(2, 1, 2027, "A", 315.0)],
                                  {(10, 2026): 300.0}, 2026)
        self.assertEqual(t.years, [2024, 2025, 2026, 2027])
        self.assertAlmostEqual(t.rows[0].cells[2027].change_pct, 5.0)    # 300 -> 315
        self.assertAlmostEqual(t.totals[2027].change_pct, 5.0)
        self.assertIsNone(t.totals[2027].paid)


class TestTotalAMedias(unittest.TestCase):
    """En el año en curso y los siguientes, mientras falte la prima de algún
    seguro activo, el total dice cuántos van renovados: suma solo esos."""

    SEGUROS = [_seguro(1, "Hogar", 10), _seguro(2, "Coche", 11), _seguro(3, "Moto", None, de_baja=1)]
    RENOVACIONES = [
        _renovacion(1, 1, 2025, "A", 300.0), _renovacion(2, 2, 2025, "C", 500.0),
        _renovacion(3, 1, 2026, "A", 330.0), _renovacion(4, 2, 2026, "C", 550.0),
        _renovacion(5, 1, 2027, "A", 363.0), _renovacion(6, 3, 2025, "D", 120.0),
    ]

    def test_el_anio_siguiente_dice_cuantos_van_renovados(self):
        t = insurance.build_table(self.SEGUROS, self.RENOVACIONES, {}, 2026)
        self.assertEqual(t.totals[2027].partial, (1, 2))            # la Moto está de baja: no cuenta
        self.assertEqual(t.totals[2027].premium, 363.0)
        self.assertAlmostEqual(t.totals[2027].change_pct, 10.0)     # solo el Hogar: 330 -> 363

    def test_un_anio_completo_o_pasado_no_avisa(self):
        t = insurance.build_table(self.SEGUROS, self.RENOVACIONES, {}, 2026)
        self.assertIsNone(t.totals[2026].partial)                   # los dos activos, renovados
        self.assertIsNone(t.totals[2024].partial)                   # sin primas, pero ya pasó

    def test_el_anio_en_curso_tambien_avisa(self):
        t = insurance.build_table(self.SEGUROS, self.RENOVACIONES, {}, 2027)
        self.assertEqual(t.years, [2025, 2026, 2027])
        self.assertEqual(t.totals[2027].partial, (1, 2))
        self.assertIsNone(t.totals[2026].partial)

    def test_sin_seguros_activos_no_avisa(self):
        t = insurance.build_table([_seguro(3, "Moto", None, de_baja=1)], [], {}, 2026)
        self.assertIsNone(t.totals[2026].partial)


if __name__ == "__main__":
    unittest.main()
