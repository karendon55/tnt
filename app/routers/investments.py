"""
Router /inversiones — el valor de los fondos y planes, aparte del saldo.

Vivía dentro de /cuentas, que había crecido hasta 495 líneas mezclando cinco
cosas. Una cuenta de inversión sigue siendo una cuenta y aparece en Cuentas
con su saldo; lo que se mudó aquí es la gestión de su *valor*: lo aportado, lo
que vale hoy según el último informe y la diferencia entre ambos.

Con cada valoración se puede guardar la cifra del índice de referencia que da
el mismo informe, y la gráfica tiene una segunda vista con el fondo frente a
él (app/services/benchmark.py).

Las URLs de las valoraciones no cambian (/cuentas/{id}/valoracion y
/cuentas/valoracion/{id}/borrar): solo se ha mudado el código.
"""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import date, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.db import cursor
from app.services import benchmark
from app.services.analytics import MONTHS_ES, prev_month_range
from app.services.balances import INVESTMENT_TYPE, contributed_from, load_flows
from app.templating import templates

router = APIRouter()


def _volver(*, msg: str = "", err: str = "") -> RedirectResponse:
    """A /inversiones, que es donde viven las valoraciones desde la
    reestructuración de menús. Antes se volvía a /cuentas."""
    qs = urlencode({k: v for k, v in (("msg", msg), ("err", err)) if v})
    return RedirectResponse(f"/inversiones?{qs}" if qs else "/inversiones", status_code=303)


def _etiqueta(dia: date) -> str:
    """El eje de las gráficas: «oct 26»."""
    return f"{MONTHS_ES[dia.month][:3]} {dia:%y}"


def _mes(dia: date) -> str:
    """En los avisos y en el texto de la página: «octubre de 2026»."""
    return f"{MONTHS_ES[dia.month]} de {dia.year}"


def _redondo(v: float | None) -> float | None:
    return None if v is None else round(v, 4)


def _fondo(cur: sqlite3.Cursor, cuenta: sqlite3.Row) -> dict:
    """Todo lo de un fondo con tres consultas: valoraciones, movimientos e
    índice. Antes la gráfica pedía lo aportado una vez por valoración."""
    vals = [dict(v) for v in cur.execute(
        """SELECT id, date, value, note FROM account_valuations
           WHERE account_id = ? ORDER BY date DESC, id DESC""", (cuenta["id"],))]
    flujos = load_flows(cur, cuenta["id"])
    indice = benchmark.load_index(cur, cuenta["id"])

    inicial = cuenta["initial_balance"]
    puesto = contributed_from(inicial, flujos)
    valor = vals[0]["value"] if vals else None          # la última, como last_valuation()
    gain = round(valor - puesto, 2) if valor is not None else None
    # Serie del valor: lo declarado frente a lo aportado en esa misma fecha. El
    # hueco entre ambas líneas es la rentabilidad.
    serie = [(date.fromisoformat(v["date"]), v["value"]) for v in reversed(vals)]
    comparacion = benchmark.compare(serie, flujos, [(i["date"], i["pct"]) for i in indice])
    grafica = {
        "valor": {
            "labels": [_etiqueta(d) for d, _ in serie],
            "value": [v for _, v in serie],
            "contributed": [contributed_from(inicial, flujos, d) for d, _ in serie],
        },
        "indice": None if comparacion is None else {
            "labels": [_etiqueta(m) for m in comparacion.months],
            "fund": [_redondo(v) for v in comparacion.fund],
            "index": [_redondo(v) for v in comparacion.index],
        },
    }
    return {
        "id": cuenta["id"], "name": cuenta["name"], "bank": cuenta["bank"],
        "investment": {
            "contributed": puesto,
            "value": valor,
            "gain": gain,
            "gain_pct": (round(gain / puesto * 100, 2)
                         if gain is not None and puesto else None),
            "valuations": vals,
            "index": [{"id": i["id"], "mes": _mes(i["date"]), "pct": i["pct"]}
                      for i in reversed(indice)],
            "chart_json": json.dumps(grafica, ensure_ascii=False),
            "has_chart": len(serie) >= 2,
            "comparison": None if comparacion is None else {
                "desde": _mes(comparacion.base),
                "hasta": _mes(comparacion.last_common),
                "fondo": comparacion.fund_at_last_common,
                "indice": comparacion.index_at_last_common,
            },
        },
    }


@router.get("/inversiones", response_class=HTMLResponse)
def investments_list(request: Request, msg: str = "", err: str = ""):
    with cursor() as cur:
        rows = cur.execute(
            "SELECT id, name, bank, initial_balance FROM accounts "
            "WHERE type = ? AND archived = 0 ORDER BY name", (INVESTMENT_TYPE,),
        ).fetchall()
        inv_accs = [_fondo(cur, r) for r in rows]

    # El informe llega con el mes ya cerrado: el de septiembre, a primeros de
    # octubre. Proponer hoy guardaba la valoración en el mes siguiente, y la
    # curva enseñaba cada subida un mes tarde. El índice va un mes por detrás.
    inicio_mes, fin_mes = prev_month_range()
    return templates.TemplateResponse(
        request, "investments.html",
        {
            "active": "investments",
            "inv_accs": inv_accs,
            "fecha_valoracion": fin_mes,
            "fecha_indice": (date.fromisoformat(inicio_mes) - timedelta(days=1)).isoformat(),
            "msg": msg,
            "err": err,
        },
    )


@router.post("/cuentas/{account_id}/valoracion")
def valuation_create(
    account_id: int,
    # El campo del formulario se llama "date", pero como parámetro taparía al
    # tipo date de este módulo, que hace falta para validarlo.
    fecha: str = Form(..., alias="date"),
    value: float = Form(...),
    note: str = Form(""),
    index_pct: str = Form(""),
    index_date: str = Form(""),
):
    """Registra el valor que la entidad declara para una cuenta de inversión y,
    si viene, la cifra de su índice de referencia.

    Si ya hay una valoración con esa fecha se sustituye, para poder corregir
    una cifra mal tecleada sin tener que borrarla antes; lo mismo con el
    índice de un mes. Si algo no vale no se guarda nada, tampoco la
    valoración: guardar media cosa obliga a adivinar qué entró.
    """
    # Las fechas se comparan como texto ISO al buscar la valoración vigente:
    # una basura como «ayer» o «2026-13-01» rompería la curva de saldos.
    try:
        dia = date.fromisoformat(fecha.strip())
    except ValueError:
        return _volver(err="La fecha del informe no es válida.")
    if not math.isfinite(value) or value < 0:
        return _volver(err="El valor tiene que ser una cantidad igual o mayor que cero.")

    indice: tuple[date, float] | None = None
    if index_pct.strip():
        try:
            pct = benchmark.parse_pct(index_pct)
        except ValueError:
            return _volver(err="La cifra del índice tiene que ser un porcentaje como 4,2, "
                               "mayor que -100 % y menor que 1.000 %.")
        if not index_date.strip():
            return _volver(err="Falta el mes del índice.")
        try:
            mes = benchmark.month_end(date.fromisoformat(index_date.strip()))
        except ValueError:
            return _volver(err="El mes del índice no es una fecha válida.")
        # El informe no puede traer el índice de un mes que aún no ha cerrado.
        if mes > benchmark.month_end(dia):
            return _volver(err="El índice no puede ser de un mes posterior al del informe.")
        indice = (mes, pct)

    with cursor() as cur:
        cur.execute(
            """INSERT INTO account_valuations(account_id, date, value, note)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(account_id, date) DO UPDATE
                 SET value = excluded.value, note = excluded.note""",
            (account_id, dia.isoformat(), value, note.strip() or None),
        )
        if indice:
            benchmark.save_index(cur, account_id, *indice)
    # Decir la fecha guardada es lo que faltaba para notar una equivocada. Las
    # cifras no: el aviso viaja en la URL y quedaría en el historial del
    # navegador, que puede sincronizarse fuera. Ya se ven en la página.
    guardada = f"Valoración del {dia.strftime('%d/%m/%Y')}"
    if indice:
        return _volver(msg=f"{guardada} e índice de {_mes(indice[0])} guardados.")
    return _volver(msg=f"{guardada} guardada.")


@router.post("/cuentas/valoracion/{valuation_id}/borrar")
def valuation_delete(valuation_id: int):
    with cursor() as cur:
        cur.execute("DELETE FROM account_valuations WHERE id = ?", (valuation_id,))
    return _volver(msg="Valoración borrada.")


@router.post("/inversiones/indice/{index_id}/borrar")
def index_delete(index_id: int):
    """Quita una cifra del índice; la valoración de ese mes, si la hay, no se toca."""
    with cursor() as cur:
        mes = benchmark.delete_index(cur, index_id)
    if mes is None:
        return _volver(err="Esa cifra del índice ya no estaba.")
    return _volver(msg=f"Cifra del índice de {_mes(mes)} borrada.")
