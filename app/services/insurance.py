"""
Seguros año a año: la prima de cada renovación, la subida frente al año
anterior y lo pagado según los recibos.

La prima la teclea el usuario con la carta de renovación, antes de pagarla, que
es cuando se decide cambiar de aseguradora; el año es el de la renovación,
aunque se pague a plazos. Lo pagado sale de la categoría del seguro: el neto de
sus movimientos en el año natural (un recibo devuelto se anula con su
devolución), sin traspasos.

La subida es frente al año inmediatamente anterior. La del total cuenta solo los
seguros con prima los dos años: si no, añadir un seguro parecería una subida y
dar uno de baja, una bajada.

Los avisos de error de este módulo son los que ve el usuario: el router los
enseña tal cual.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from datetime import date

YEAR_MIN = 1990
MAX_NAME = 60        # nombre del seguro y de la aseguradora
MAX_NOTE = 200


def max_year() -> int:
    """El último año que se puede guardar: el siguiente, con un año de margen
    para la carta de renovación que llega antes de tiempo."""
    return date.today().year + 2


@dataclass(frozen=True)
class Cell:
    """Un seguro en un año."""
    premium: float | None
    insurer: str | None
    note: str | None
    renewal_id: int | None
    change_pct: float | None      # frente al año anterior, en % (10.0 es +10 %)
    new_insurer: bool             # otra aseguradora que el año anterior
    paid: float | None            # neto de sus recibos ese año; None si no hay o no tiene categoría


@dataclass(frozen=True)
class Row:
    id: int
    name: str
    category_id: int | None
    archived: bool
    cells: dict[int, Cell]        # solo los años en que hay prima o recibos


@dataclass(frozen=True)
class Total:
    premium: float | None
    change_pct: float | None      # a igualdad de seguros
    paid: float | None


@dataclass(frozen=True)
class Table:
    years: list[int]
    rows: list[Row]               # los de baja, al final
    totals: dict[int, Total]


def _pct(new: float, old: float) -> float | None:
    return (new - old) / old * 100 if old else None


def _same_insurer(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def build_table(insurances: list[dict], renewals: list[dict],
                paid: dict[tuple[int, int], float]) -> Table:
    """La tabla con lo ya leído. `paid` va por (categoría, año). Los años son
    los que tienen alguna prima o algún recibo de un seguro con categoría."""
    by_insurance: dict[int, dict[int, dict]] = {}
    for r in renewals:
        by_insurance.setdefault(r["insurance_id"], {})[r["year"]] = r
    categories = {i["category_id"] for i in insurances if i["category_id"] is not None}
    years = sorted({r["year"] for r in renewals} | {y for c, y in paid if c in categories})

    rows = []
    for ins in sorted(insurances, key=lambda i: (bool(i["archived"]), i["id"])):
        own = by_insurance.get(ins["id"], {})
        cells = {}
        for y in years:
            r, prev = own.get(y), own.get(y - 1)
            p = paid.get((ins["category_id"], y)) if ins["category_id"] is not None else None
            if r is None and p is None:
                continue
            cells[y] = Cell(
                premium=r["premium"] if r else None,
                insurer=r["insurer"] if r else None,
                note=r["note"] if r else None,
                renewal_id=r["id"] if r else None,
                change_pct=_pct(r["premium"], prev["premium"]) if r and prev else None,
                new_insurer=bool(r and prev and not _same_insurer(r["insurer"], prev["insurer"])),
                paid=p,
            )
        rows.append(Row(ins["id"], ins["name"], ins["category_id"], bool(ins["archived"]), cells))

    totals = {}
    for y in years:
        here = [row.cells[y] for row in rows if y in row.cells]
        premiums = [c.premium for c in here if c.premium is not None]
        paids = [c.paid for c in here if c.paid is not None]
        both = [(row.cells[y].premium, row.cells[y - 1].premium) for row in rows
                if y in row.cells and y - 1 in row.cells
                and row.cells[y].premium is not None and row.cells[y - 1].premium is not None]
        totals[y] = Total(
            premium=round(sum(premiums), 2) if premiums else None,
            change_pct=_pct(sum(n for n, _ in both), sum(o for _, o in both)) if both else None,
            paid=round(sum(paids), 2) if paids else None,
        )
    return Table(years, rows, totals)


def paid_by_category_year(cur: sqlite3.Cursor, category_ids: list[int]) -> dict[tuple[int, int], float]:
    """Lo pagado por categoría y año natural, en una consulta: el neto de sus
    movimientos (cargos menos devoluciones), sin traspasos."""
    ids = sorted(set(category_ids))
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {(c, int(y)): round(-total, 2) + 0.0 for c, y, total in cur.execute(
        f"""SELECT category_id, substr(date, 1, 4), SUM(amount) FROM transactions
            WHERE category_id IN ({marks}) AND transfer_id IS NULL
            GROUP BY category_id, substr(date, 1, 4)""", ids)}


def load(cur: sqlite3.Cursor) -> Table:
    """Todo lo de la página en tres consultas, tengas los seguros y años que tengas."""
    insurances = [dict(r) for r in cur.execute("SELECT id, name, category_id, archived FROM insurances")]
    renewals = [dict(r) for r in cur.execute(
        "SELECT id, insurance_id, year, insurer, premium, note FROM insurance_years")]
    paid = paid_by_category_year(cur, [i["category_id"] for i in insurances if i["category_id"] is not None])
    return build_table(insurances, renewals, paid)


def _name_of(cur: sqlite3.Cursor, insurance_id: int) -> str | None:
    row = cur.execute("SELECT name FROM insurances WHERE id = ?", (insurance_id,)).fetchone()
    return row[0] if row else None


def _clean_name(name: str | None) -> str:
    clean = (name or "").strip()
    if not clean:
        raise ValueError("Falta el nombre del seguro.")
    if len(clean) > MAX_NAME:
        raise ValueError(f"El nombre del seguro no puede pasar de {MAX_NAME} letras.")
    return clean


def _check_category(cur: sqlite3.Cursor, category_id: int | None, insurance_id: int | None = None) -> None:
    """Que exista y que no sea ya de otro seguro: lo pagado se contaría dos veces."""
    if category_id is None:
        return
    if cur.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone() is None:
        raise ValueError("Esa categoría no existe.")
    owner = cur.execute("SELECT name FROM insurances WHERE category_id = ? AND id IS NOT ?",
                        (category_id, insurance_id)).fetchone()
    if owner:
        raise ValueError(f"Esa categoría ya es la de «{owner[0]}».")


def create_insurance(cur: sqlite3.Cursor, name: str, category_id: int | None) -> int:
    clean = _clean_name(name)
    _check_category(cur, category_id)
    return cur.execute("INSERT INTO insurances(name, category_id) VALUES (?, ?)", (clean, category_id)).lastrowid


def update_insurance(cur: sqlite3.Cursor, insurance_id: int, name: str, category_id: int | None) -> None:
    clean = _clean_name(name)
    if _name_of(cur, insurance_id) is None:
        raise ValueError("Ese seguro ya no existe.")
    _check_category(cur, category_id, insurance_id)
    cur.execute("UPDATE insurances SET name = ?, category_id = ? WHERE id = ?", (clean, category_id, insurance_id))


def set_archived(cur: sqlite3.Cursor, insurance_id: int, archived: bool) -> str | None:
    """Da de baja o reactiva un seguro, sin tocar su historia. Devuelve su
    nombre, o None si ya no existe."""
    name = _name_of(cur, insurance_id)
    if name is not None:
        cur.execute("UPDATE insurances SET archived = ? WHERE id = ?", (1 if archived else 0, insurance_id))
    return name


def save_renewal(cur: sqlite3.Cursor, insurance_id: int, year: int, insurer: str,
                 premium: float, note: str | None) -> str:
    """Guarda la prima anual de una renovación y devuelve el nombre del seguro.
    El mismo seguro y año la sustituye: es como se corrige."""
    if not YEAR_MIN <= year <= max_year():
        raise ValueError(f"El año tiene que estar entre {YEAR_MIN} y {max_year()}.")
    if not math.isfinite(premium) or premium <= 0:
        raise ValueError("La prima tiene que ser una cantidad mayor que cero.")
    who = (insurer or "").strip()
    if not who:
        raise ValueError("Falta la aseguradora.")
    if len(who) > MAX_NAME:
        raise ValueError(f"La aseguradora no puede pasar de {MAX_NAME} letras.")
    clean_note = (note or "").strip() or None
    if clean_note and len(clean_note) > MAX_NOTE:
        raise ValueError(f"La nota no puede pasar de {MAX_NOTE} letras.")
    name = _name_of(cur, insurance_id)
    if name is None:
        raise ValueError("Ese seguro ya no existe.")
    cur.execute(
        """INSERT INTO insurance_years(insurance_id, year, insurer, premium, note)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(insurance_id, year) DO UPDATE
             SET insurer = excluded.insurer, premium = excluded.premium, note = excluded.note""",
        (insurance_id, year, who, round(premium, 2), clean_note),
    )
    return name


def delete_renewal(cur: sqlite3.Cursor, renewal_id: int) -> tuple[str, int] | None:
    """Borra una renovación y dice de qué seguro y año era; None si ya no estaba."""
    row = cur.execute("""SELECT i.name, y.year FROM insurance_years y
                         JOIN insurances i ON i.id = y.insurance_id WHERE y.id = ?""",
                      (renewal_id,)).fetchone()
    if row is None:
        return None
    cur.execute("DELETE FROM insurance_years WHERE id = ?", (renewal_id,))
    return row[0], row[1]
