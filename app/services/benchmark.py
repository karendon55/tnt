"""
El fondo frente a su índice de referencia.

El informe de la entidad da la rentabilidad del índice «desde el inicio» (desde
que se abrió la cuenta) hasta el último mes publicado, que suele ser el anterior
al del informe. TNT la guarda con el último día de ese mes (`account_benchmarks`)
y la del fondo la calcula con sus valoraciones y movimientos: no se teclea.

La del fondo se pondera por tiempo, como la de la entidad. En cada tramo entre
dos valoraciones, lo ganado sin contar lo aportado, sobre lo que había al
empezar más cada movimiento por los días que estuvo dentro (Dietz modificado);
y los tramos se encadenan. Así una aportación no cuenta como rentabilidad.

Las dos se miden desde el primer mes en que hay de las dos cosas. La del índice
se lleva a ese mes dividiendo (1 + la de cada mes) entre (1 + la de ese primero).
"""
from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

# Como viene en el informe o como se teclea: «4,2», «+4,2 %», «-0,3». Un solo
# separador decimal: «1.234,5» no es una rentabilidad de índice, es una errata.
_PORCENTAJE = re.compile(r"[+-]?\d+(?:[.,]\d+)?")


def month_end(day: date) -> date:
    """El último día del mes de `day`."""
    siguiente = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return siguiente - timedelta(days=1)


def parse_pct(texto: str) -> float:
    """«4,2», «+4,2 %», «−0,3» → número. ValueError si no es una rentabilidad:
    vacío, otra cosa que un número con un separador, o fuera de (-100, 1000).
    Con -100 % se ha perdido todo y no se puede medir desde ahí; 1000 % en un
    índice de referencia es una errata."""
    limpio = texto.strip().replace("−", "-")
    if limpio.endswith("%"):
        limpio = limpio[:-1].rstrip()
    if not _PORCENTAJE.fullmatch(limpio):
        raise ValueError(f"no es un porcentaje: {texto!r}")
    valor = float(limpio.replace(",", "."))
    if not math.isfinite(valor) or not -100 < valor < 1000:
        raise ValueError(f"fuera de rango: {texto!r}")
    return valor


def save_index(cur: sqlite3.Cursor, account_id: int, month: date, pct: float) -> date:
    """Guarda la cifra del índice de ese mes, con su último día, y lo devuelve.
    Si ya había una para ese mes, la sustituye: es como se corrige una mal
    tecleada.

    Comprueba la cifra aunque el formulario ya lo haga: la base de
    demostración y los rellenos escriben por aquí, y con -100 % o menos
    `compare` dividiría por cero."""
    if not math.isfinite(pct) or not -100 < pct < 1000:
        raise ValueError(f"no es una rentabilidad de índice: {pct!r}")
    fin = month_end(month)
    cur.execute(
        """INSERT INTO account_benchmarks(account_id, date, since_inception_pct)
           VALUES (?, ?, ?)
           ON CONFLICT(account_id, date) DO UPDATE
             SET since_inception_pct = excluded.since_inception_pct""",
        (account_id, fin.isoformat(), pct),
    )
    return fin


def delete_index(cur: sqlite3.Cursor, index_id: int) -> date | None:
    """Borra una cifra del índice y dice de qué mes era; None si ya no estaba."""
    row = cur.execute("SELECT date FROM account_benchmarks WHERE id = ?", (index_id,)).fetchone()
    if row is None:
        return None
    cur.execute("DELETE FROM account_benchmarks WHERE id = ?", (index_id,))
    return date.fromisoformat(row[0])


def load_index(cur: sqlite3.Cursor, account_id: int) -> list[dict]:
    """Las cifras del índice de un fondo, de la más antigua a la más reciente."""
    return [{"id": i, "date": date.fromisoformat(d), "pct": p} for i, d, p in cur.execute(
        "SELECT id, date, since_inception_pct FROM account_benchmarks "
        "WHERE account_id = ? ORDER BY date", (account_id,))]


@dataclass(frozen=True)
class Comparison:
    """Fondo e índice mes a mes, en % desde `base` (1.5 es +1,5 %). None donde
    falta el dato de ese mes."""
    months: list[date]             # últimos días de mes, de `base` al último con algo
    fund: list[float | None]
    index: list[float | None]
    base: date
    last_common: date              # el último mes con las dos cifras
    fund_at_last_common: float
    index_at_last_common: float


def compare(valuations: list[tuple[date, float]], flows: list[tuple[date, float]],
            index: list[tuple[date, float]]) -> Comparison | None:
    """La rentabilidad del fondo y la del índice desde el primer mes con las
    dos cosas. None si no hay al menos dos meses con las dos cifras: con uno
    solo, las dos valen 0 y no hay nada que comparar.

    El mes de una valoración es el de su fecha, y si hay varias en un mes vale
    la última: el índice va a fin de mes y la valoración puede ser del último
    día hábil. Si un tramo no tiene dinero dentro (el fondo se vació), no hay
    rentabilidad que medir y la línea del fondo se para ahí."""
    fondo: dict[date, tuple[date, float]] = {}
    for dia, valor in sorted(valuations):
        fondo[month_end(dia)] = (dia, valor)
    indice = {month_end(dia): pct for dia, pct in index}
    comunes = sorted(fondo.keys() & indice.keys())
    if len(comunes) < 2:
        return None
    base = comunes[0]

    acumulado = {base: 1.0}
    puntos = [m for m in sorted(fondo) if m >= base]
    for m0, m1 in zip(puntos, puntos[1:]):
        tramo = _dietz(fondo[m0], fondo[m1], flows)
        if tramo is None:
            break
        acumulado[m1] = acumulado[m0] * (1 + tramo)

    meses = _meses(base, max(max(fondo), max(indice)))
    en_base = 1 + indice[base] / 100
    fund = [(acumulado[m] - 1) * 100 if m in acumulado else None for m in meses]
    idx = [((1 + indice[m] / 100) / en_base - 1) * 100 if m in indice else None for m in meses]
    con_las_dos = [i for i in range(len(meses)) if fund[i] is not None and idx[i] is not None]
    if len(con_las_dos) < 2:
        return None
    ultimo = con_las_dos[-1]
    return Comparison(meses, fund, idx, base, meses[ultimo], fund[ultimo], idx[ultimo])


def _dietz(inicio: tuple[date, float], fin: tuple[date, float],
           flows: list[tuple[date, float]]) -> float | None:
    """Rentabilidad del tramo que va de la valoración `inicio` a la `fin`.

    Entran los movimientos posteriores a `inicio` hasta `fin` incluido: uno del
    mismo día que `fin` pesa 0 (la valoración ya lo lleva dentro) y uno del día
    de `inicio` es del tramo anterior. None si el denominador no es positivo:
    no había dinero dentro."""
    (d0, v0), (d1, v1) = inicio, fin
    dias = (d1 - d0).days
    dentro = [(d, importe) for d, importe in flows if d0 < d <= d1]
    neto = sum(importe for _, importe in dentro)
    capital = v0 + sum(importe * (d1 - d).days / dias for d, importe in dentro)
    if capital <= 0:
        return None
    return (v1 - v0 - neto) / capital


def _meses(desde: date, hasta: date) -> list[date]:
    """Los últimos días de mes de `desde` a `hasta`, los dos incluidos."""
    meses, mes = [], desde
    while mes <= hasta:
        meses.append(mes)
        mes = month_end(mes + timedelta(days=1))
    return meses
