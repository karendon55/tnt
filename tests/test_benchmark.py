"""
Tests del servicio que compara un fondo con su índice de referencia.

El informe de Indexa da la rentabilidad del índice «desde el inicio» hasta el
último mes publicado. TNT la guarda con el último día de ese mes y calcula la
del fondo con sus valoraciones y aportaciones, ponderada por tiempo: entre dos
valoraciones, lo ganado sin contar lo aportado, sobre lo que había más lo
aportado según los días que estuvo dentro (Dietz modificado), y los tramos
encadenados. Así una aportación no cuenta como rentabilidad. Las dos se miden
desde el primer mes en que hay de las dos cosas.

Las cifras esperadas están calculadas a mano en cada test. Datos inventados.
"""
import os
import tempfile
import unittest
from datetime import date as D

_TMP = tempfile.mkdtemp(prefix="tnt-indice-test-")
os.environ["TNT_DB"] = os.path.join(_TMP, "indice.db")

from app.db import cursor, init_db  # noqa: E402
from app.services import benchmark  # noqa: E402
from app.services.balances import contributed, contributed_from, load_flows  # noqa: E402

init_db()

ENE, FEB, MAR, ABR, MAY = D(2026, 1, 31), D(2026, 2, 28), D(2026, 3, 31), D(2026, 4, 30), D(2026, 5, 31)


class _Casi(unittest.TestCase):
    def casi(self, obtenidos, esperados, places=9):
        """Lista contra lista, con los huecos (None) en su sitio."""
        self.assertEqual(len(obtenidos), len(esperados), obtenidos)
        for i, (o, e) in enumerate(zip(obtenidos, esperados)):
            with self.subTest(posicion=i):
                if e is None:
                    self.assertIsNone(o)
                else:
                    self.assertIsNotNone(o)
                    self.assertAlmostEqual(o, e, places=places)


class TestFinDeMes(unittest.TestCase):
    def test_cualquier_dia_va_al_ultimo_de_su_mes(self):
        casos = {D(2026, 2, 10): D(2026, 2, 28), D(2028, 2, 1): D(2028, 2, 29),
                 D(2026, 12, 31): D(2026, 12, 31), D(2026, 4, 30): D(2026, 4, 30),
                 D(2026, 1, 1): D(2026, 1, 31)}
        for dia, fin in casos.items():
            with self.subTest(dia=dia):
                self.assertEqual(benchmark.month_end(dia), fin)


class TestLeerPorcentaje(unittest.TestCase):
    def test_como_viene_en_el_informe_o_como_se_teclea(self):
        casos = {"4,2": 4.2, "4.2": 4.2, " +4,2 ": 4.2, "+4,2 %": 4.2, "-0,3": -0.3,
                 "−0,3 %": -0.3, "0": 0.0, "12": 12.0, "4,20": 4.2}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(benchmark.parse_pct(texto), esperado)

    def test_rechaza_lo_que_no_es_una_rentabilidad(self):
        # -100 % es perderlo todo y no se puede medir desde ahí; 1000 % es una errata.
        for texto in ("", "   ", "abc", "4,2,7", "1.234,5", "nan", "inf", "-inf",
                      "1e9", "1e-3", "-100", "-150", "1000", "++5", "5 6"):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    benchmark.parse_pct(texto)


class TestComparar(_Casi):
    def test_las_dos_se_miden_desde_el_primer_mes_comun(self):
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0), (MAR, 1030.2)]
        indice = [(ENE, 2.0), (FEB, 3.02)]
        c = benchmark.compare(valoraciones, [], indice)
        self.assertEqual(c.months, [ENE, FEB, MAR])
        # Fondo: 1010 / 1000 = +1 %; 1030,2 / 1000 = +3,02 %.
        self.casi(c.fund, [0.0, 1.0, 3.02])
        # Índice: 1,0302 / 1,02 = +1 %. En marzo no hay: llega con un mes de retraso.
        self.casi(c.index, [0.0, 1.0, None])
        self.assertEqual((c.base, c.last_common), (ENE, FEB))
        self.assertAlmostEqual(c.fund_at_last_common, 1.0)
        self.assertAlmostEqual(c.index_at_last_common, 1.0)

    def test_empieza_en_el_primer_mes_con_las_dos_cosas(self):
        valoraciones = [(D(2025, 12, 31), 900.0), (ENE, 1000.0), (FEB, 1010.0)]
        indice = [(ENE, 2.0), (FEB, 3.02)]
        c = benchmark.compare(valoraciones, [], indice)
        self.assertEqual(c.months, [ENE, FEB])
        self.casi(c.fund, [0.0, 1.0])

    def test_un_indice_de_antes_de_la_primera_valoracion_no_cuenta(self):
        # El índice de diciembre no tiene valoración con la que compararse: la
        # base es enero, y el índice se mide desde enero, no desde diciembre.
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0)]
        indice = [(D(2025, 12, 31), 1.0), (ENE, 2.0), (FEB, 3.02)]
        c = benchmark.compare(valoraciones, [], indice)
        self.assertEqual(c.months, [ENE, FEB])
        self.casi(c.fund, [0.0, 1.0])
        self.casi(c.index, [0.0, 1.0])

    def test_si_la_linea_del_fondo_se_para_en_la_base_no_hay_comparacion(self):
        # Dos meses con las dos cifras, pero el fondo está vacío desde el primero:
        # no hay rentabilidad que medir, y con un solo mes no hay nada que comparar.
        self.assertIsNone(benchmark.compare([(ENE, 0.0), (FEB, 0.0)], [], [(ENE, 1.0), (FEB, 1.0)]))

    def test_un_indice_de_un_mes_sin_valoracion_alarga_la_serie(self):
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0)]
        indice = [(ENE, 2.0), (FEB, 3.02), (MAR, 4.04)]
        c = benchmark.compare(valoraciones, [], indice)
        self.assertEqual(c.months, [ENE, FEB, MAR])
        self.casi(c.fund, [0.0, 1.0, None])
        self.casi(c.index, [0.0, 1.0, 2.0])               # 1,0404 / 1,02 = +2 %
        self.assertEqual(c.last_common, FEB)

    def test_los_meses_que_faltan_quedan_vacios(self):
        # Falta la valoración de marzo y el índice de febrero. El fondo mide de
        # febrero a abril de una vez: 1030 / 1010, encadenado al +1 % de febrero.
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0), (ABR, 1030.0)]
        indice = [(ENE, 2.0), (MAR, 2.51), (ABR, 3.02)]
        c = benchmark.compare(valoraciones, [], indice)
        self.assertEqual(c.months, [ENE, FEB, MAR, ABR])
        self.casi(c.fund, [0.0, 1.0, None, 3.0])
        self.casi(c.index, [0.0, None, 0.5, 1.0])
        self.assertEqual(c.last_common, ABR)

    def test_vale_la_ultima_valoracion_de_cada_mes(self):
        # Una el viernes 27/02 y otra el 28: cuenta la del 28. Y una sola el 27
        # también es la de febrero, aunque el índice esté a día 28.
        valoraciones = [(ENE, 1000.0), (D(2026, 2, 27), 1500.0), (FEB, 1010.0)]
        c = benchmark.compare(valoraciones, [], [(ENE, 2.0), (FEB, 3.02)])
        self.casi(c.fund, [0.0, 1.0])
        c = benchmark.compare([(ENE, 1000.0), (D(2026, 2, 27), 1010.0)], [], [(ENE, 2.0), (FEB, 3.02)])
        self.casi(c.fund, [0.0, 1.0])

    def test_sin_dos_meses_que_comparar_no_hay_comparacion(self):
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0)]
        casos = {"sin índice": [],
                 "un solo mes común": [(FEB, 3.0)],
                 "índice de otros meses": [(MAR, 3.0), (ABR, 3.5)]}
        for caso, indice in casos.items():
            with self.subTest(caso=caso):
                self.assertIsNone(benchmark.compare(valoraciones, [], indice))
        self.assertIsNone(benchmark.compare([], [], [(ENE, 2.0), (FEB, 3.0)]))


class TestDietz(_Casi):
    """Lo aportado o retirado entre dos valoraciones no es rentabilidad."""
    INDICE = [(MAR, 2.0), (ABR, 2.204)]                   # 1,02204 / 1,02 = +0,2 %

    def test_una_aportacion_no_cuenta_como_rentabilidad(self):
        # 500 € el 15/04: 15 de los 30 días dentro.
        c = benchmark.compare([(MAR, 10000.0), (ABR, 10520.0)], [(D(2026, 4, 15), 500.0)], self.INDICE)
        self.casi(c.fund, [0.0, (10520 - 10000 - 500) / (10000 + 500 * 15 / 30) * 100])
        self.casi(c.index, [0.0, 0.2])

    def test_un_reembolso_tampoco(self):
        # 500 € fuera el 10/04: estuvieron dentro 10 de los 30 días; fuera, 20.
        c = benchmark.compare([(MAR, 10000.0), (ABR, 9600.0)], [(D(2026, 4, 10), -500.0)], self.INDICE)
        self.casi(c.fund, [0.0, (9600 - 10000 + 500) / (10000 - 500 * 20 / 30) * 100])

    def test_los_tramos_se_encadenan(self):
        # Ene→feb, +1 % sin movimientos. Feb→mar, 200 € el 14/03: 17 de 31 días dentro.
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0), (MAR, 1222.0)]
        indice = [(ENE, 1.0), (FEB, 1.0), (MAR, 1.0)]
        c = benchmark.compare(valoraciones, [(D(2026, 3, 14), 200.0)], indice)
        marzo = 12 / (1010 + 200 * 17 / 31)
        self.casi(c.fund, [0.0, 1.0, (1.01 * (1 + marzo) - 1) * 100])
        self.casi(c.index, [0.0, 0.0, 0.0])

    def test_lo_de_antes_del_primer_mes_comun_no_entra(self):
        # La aportación de enero queda antes de la base (febrero): no cuenta en nada.
        valoraciones = [(ENE, 500.0), (FEB, 1000.0), (MAR, 1010.0)]
        c = benchmark.compare(valoraciones, [(D(2026, 1, 20), 500.0)], [(FEB, 1.0), (MAR, 1.0)])
        self.casi(c.fund, [0.0, 1.0])

    def test_un_movimiento_el_dia_de_la_valoracion_es_del_tramo_que_acaba_ese_dia(self):
        # 500 € el 31/03, día de la valoración: entran en feb→mar con peso 0 y
        # no en mar→abr. Feb→mar: (1000 - 500 - 500) / 500 = 0; mar→abr: +1 %.
        valoraciones = [(FEB, 500.0), (MAR, 1000.0), (ABR, 1010.0)]
        indice = [(FEB, 1.0), (MAR, 1.0), (ABR, 1.0)]
        c = benchmark.compare(valoraciones, [(MAR, 500.0)], indice)
        self.casi(c.fund, [0.0, 0.0, 1.0])

    def test_si_el_fondo_se_vacia_la_linea_se_para(self):
        # Marzo: se saca todo el día 10; el tramo aún tiene dinero dentro y da 0 %.
        # Abril: no hay nada dentro, no hay rentabilidad que medir. Desde ahí, vacío.
        valoraciones = [(ENE, 1000.0), (FEB, 1010.0), (MAR, 0.0), (ABR, 0.0), (MAY, 500.0)]
        flujos = [(D(2026, 3, 10), -1010.0), (MAY, 500.0)]
        indice = [(ENE, 1.0), (FEB, 1.0), (MAR, 1.0), (ABR, 1.0), (MAY, 1.0)]
        c = benchmark.compare(valoraciones, flujos, indice)
        self.casi(c.fund, [0.0, 1.0, 1.0, None, None])
        self.assertEqual(c.last_common, MAR)


class _ConFondo(unittest.TestCase):
    def setUp(self):
        self._vaciar()
        with cursor() as cur:
            cur.execute("INSERT INTO accounts(name, type, initial_balance) VALUES ('Fondo', 'investment', 50000)")
            self.fondo = cur.lastrowid
            cur.execute("INSERT INTO accounts(name, type) VALUES ('Banco', 'bank')")
            self.banco = cur.lastrowid
        self.addCleanup(self._vaciar)

    @staticmethod
    def _vaciar():
        with cursor() as cur:
            cur.execute("DELETE FROM account_benchmarks")
            cur.execute("DELETE FROM transactions")
            cur.execute("DELETE FROM accounts")

    @staticmethod
    def filas():
        with cursor() as cur:
            return [(r["date"], r["since_inception_pct"]) for r in cur.execute(
                "SELECT date, since_inception_pct FROM account_benchmarks ORDER BY date")]


class TestGuardarElIndice(_ConFondo):
    def test_se_guarda_con_el_ultimo_dia_de_su_mes(self):
        with cursor() as cur:
            fecha = benchmark.save_index(cur, self.fondo, D(2026, 10, 15), 4.2)
        self.assertEqual(fecha, D(2026, 10, 31))
        self.assertEqual(self.filas(), [("2026-10-31", 4.2)])

    def test_no_guarda_una_cifra_que_no_es_una_rentabilidad(self):
        # El formulario ya la filtra, pero la demo y los rellenos escriben por
        # aquí. Con -100 % o menos, compare() dividiría por cero.
        for pct in (-100.0, -150.0, 1000.0, float("nan"), float("inf")):
            with self.subTest(pct=pct):
                with cursor() as cur:
                    with self.assertRaises(ValueError):
                        benchmark.save_index(cur, self.fondo, D(2026, 10, 31), pct)
        self.assertEqual(self.filas(), [])

    def test_el_mismo_mes_sustituye_la_cifra(self):
        with cursor() as cur:
            benchmark.save_index(cur, self.fondo, D(2026, 10, 31), 4.2)
            benchmark.save_index(cur, self.fondo, D(2026, 10, 2), 4.3)
        self.assertEqual(self.filas(), [("2026-10-31", 4.3)])

    def test_leer_trae_las_del_fondo_en_orden(self):
        with cursor() as cur:
            benchmark.save_index(cur, self.fondo, D(2026, 10, 31), 4.2)
            benchmark.save_index(cur, self.fondo, D(2026, 9, 30), 4.1)
            benchmark.save_index(cur, self.banco, D(2026, 9, 30), 1.0)
            leidas = benchmark.load_index(cur, self.fondo)
        self.assertEqual([(f["date"], f["pct"]) for f in leidas],
                         [(D(2026, 9, 30), 4.1), (D(2026, 10, 31), 4.2)])
        self.assertTrue(all(isinstance(f["id"], int) for f in leidas))

    def test_borrar_quita_solo_esa_y_dice_de_que_mes_era(self):
        with cursor() as cur:
            benchmark.save_index(cur, self.fondo, D(2026, 10, 31), 4.2)
            benchmark.save_index(cur, self.fondo, D(2026, 9, 30), 4.1)
            septiembre = next(f["id"] for f in benchmark.load_index(cur, self.fondo)
                              if f["date"] == D(2026, 9, 30))
            self.assertEqual(benchmark.delete_index(cur, septiembre), D(2026, 9, 30))
        self.assertEqual(self.filas(), [("2026-10-31", 4.2)])

    def test_borrar_una_que_no_existe_no_hace_nada(self):
        with cursor() as cur:
            benchmark.save_index(cur, self.fondo, D(2026, 10, 31), 4.2)
            self.assertIsNone(benchmark.delete_index(cur, 999999))
        self.assertEqual(self.filas(), [("2026-10-31", 4.2)])

    def test_si_se_borra_la_cuenta_se_va_su_indice(self):
        with cursor() as cur:
            benchmark.save_index(cur, self.fondo, D(2026, 10, 31), 4.2)
            cur.execute("DELETE FROM accounts WHERE id = ?", (self.fondo,))
        self.assertEqual(self.filas(), [])


class TestAportadoEnMemoria(_ConFondo):
    """contributed_from() es contributed() sin ir a la base: la gráfica la pide
    una vez por valoración. Este test las ata, fecha a fecha."""

    def test_coincide_con_contributed_en_cada_fecha(self):
        with cursor() as cur:
            for fecha, importe in (("2026-01-10", 300.0), ("2026-03-15", -120.5), ("2026-03-15", 40.25)):
                cur.execute("INSERT INTO transactions(account_id, date, amount, description, hash) "
                            "VALUES (?, ?, ?, 'APORTACION', ?)", (self.fondo, fecha, importe, f"h-{fecha}-{importe}"))
            cur.execute("INSERT INTO transactions(account_id, date, amount, description, hash) "
                        "VALUES (?, '2026-02-01', 999, 'OTRA CUENTA', 'h-otra')", (self.banco,))
            flujos = load_flows(cur, self.fondo)
            for corte in (None, "2025-12-31", "2026-01-10", "2026-02-28", "2026-03-15", "2026-12-31"):
                with self.subTest(corte=corte):
                    en_memoria = contributed_from(50000, flujos, D.fromisoformat(corte) if corte else None)
                    self.assertEqual(en_memoria, contributed(cur, self.fondo, corte))

    def test_los_movimientos_son_solo_los_de_la_cuenta_y_en_orden(self):
        with cursor() as cur:
            for fecha, importe in (("2026-03-15", 40.0), ("2026-01-10", 300.0)):
                cur.execute("INSERT INTO transactions(account_id, date, amount, description, hash) "
                            "VALUES (?, ?, ?, 'APORTACION', ?)", (self.fondo, fecha, importe, f"h-{fecha}"))
            cur.execute("INSERT INTO transactions(account_id, date, amount, description, hash) "
                        "VALUES (?, '2026-02-01', 999, 'OTRA CUENTA', 'h-otra')", (self.banco,))
            self.assertEqual(load_flows(cur, self.fondo), [(D(2026, 1, 10), 300.0), (D(2026, 3, 15), 40.0)])


if __name__ == "__main__":
    unittest.main()
