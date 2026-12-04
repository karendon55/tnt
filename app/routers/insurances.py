"""
Router /seguros — Configuración › Seguros: la prima de cada seguro año a año,
cuánto sube, con qué aseguradora y lo pagado según los recibos.

Aquí solo se lee el formulario y se pinta la página; las reglas y los avisos de
error viven en app/services/insurance.py. Las escrituras leen antes de escribir
(que el seguro exista, que la categoría no sea de otro), así que piden la
transacción inmediata.
"""
from __future__ import annotations

import math
import re
from datetime import date
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.db import cursor
from app.services import insurance
from app.services.categories import category_tree
from app.templating import templates

router = APIRouter()

# Como se teclea una prima: «412,50» o «412.50». Sin separador de miles: el
# campo es numérico y «1.234,50» sería ambiguo.
_IMPORTE = re.compile(r"\d+(?:[.,]\d{1,2})?")


def _volver(*, msg: str = "", err: str = "") -> RedirectResponse:
    """Los avisos viajan en la URL, que queda en el historial: nombran el seguro
    y el año, nunca la prima."""
    qs = urlencode({k: v for k, v in (("msg", msg), ("err", err)) if v})
    return RedirectResponse(f"/seguros?{qs}" if qs else "/seguros", status_code=303)


def _importe(texto: str) -> float:
    """Lo que no sea un importe pasa como NaN y lo rechaza el servicio, con su aviso."""
    limpio = (texto or "").strip()
    return float(limpio.replace(",", ".")) if _IMPORTE.fullmatch(limpio) else math.nan


def _entero(texto: str) -> int:
    """0 no es ni un año ni un seguro: lo rechaza el servicio, con su aviso."""
    limpio = (texto or "").strip()
    return int(limpio) if limpio.isdigit() else 0


def _categoria(texto: str) -> int | None:
    limpio = (texto or "").strip()
    if not limpio:
        return None
    return int(limpio) if limpio.isdigit() else -1      # -1 no existe: el servicio lo dice


@router.get("/seguros", response_class=HTMLResponse)
def insurances_page(request: Request, msg: str = "", err: str = ""):
    hoy = date.today()
    with cursor() as cur:
        tabla = insurance.load(cur, hoy.year)
        arbol = [p for p in category_tree(cur) if p["kind"] == "expense" and p["children"]]
    # Todas, también las de los años que ya no salen en la tabla.
    renovaciones = [
        {"id": c.renewal_id, "seguro": r.name, "anio": anio, "aseguradora": c.insurer,
         "prima": c.premium, "nota": c.note}
        for r in tabla.rows for anio, c in sorted(r.cells.items(), reverse=True) if c.renewal_id
    ]
    return templates.TemplateResponse(
        request, "insurances.html",
        {
            "active": "insurances",
            "tabla": tabla,
            "renovaciones": renovaciones,
            # ¿Hay renovaciones de años que ya no salen en la tabla? El pie lo dice.
            "anteriores": any(v["anio"] < tabla.years[0] for v in renovaciones),
            "arbol": arbol,
            # Qué categoría es de qué seguro, para no ofrecerla a otro.
            "ocupadas": {r.category_id: r.name for r in tabla.rows if r.category_id is not None},
            "aseguradoras": sorted({c.insurer for r in tabla.rows for c in r.cells.values() if c.insurer},
                                   key=str.casefold),
            # En diciembre llegan las cartas de las renovaciones de enero.
            "anio_propuesto": hoy.year + 1 if hoy.month == 12 else hoy.year,
            "anio_actual": hoy.year,
            "anio_min": insurance.YEAR_MIN,
            "anio_max": insurance.max_year(),
            "msg": msg,
            "err": err,
        },
    )


@router.post("/seguros/renovacion")
def renewal_save(insurance_id: str = Form(""), year: str = Form(""), insurer: str = Form(""),
                 premium: str = Form(""), note: str = Form("")):
    anio = _entero(year)
    try:
        with cursor(inmediata=True) as cur:
            nombre = insurance.save_renewal(cur, _entero(insurance_id), anio, insurer, _importe(premium), note)
    except ValueError as e:
        return _volver(err=str(e))
    return _volver(msg=f"Renovación de {anio} de «{nombre}» guardada.")


@router.post("/seguros/renovacion/{renewal_id}/borrar")
def renewal_delete(renewal_id: int):
    with cursor() as cur:
        hecho = insurance.delete_renewal(cur, renewal_id)
    if hecho is None:
        return _volver(err="Esa renovación ya no estaba.")
    nombre, anio = hecho
    return _volver(msg=f"Renovación de {anio} de «{nombre}» borrada.")


@router.post("/seguros/nuevo")
def insurance_create(name: str = Form(""), category_id: str = Form("")):
    try:
        with cursor(inmediata=True) as cur:
            insurance.create_insurance(cur, name, _categoria(category_id))
    except ValueError as e:
        return _volver(err=str(e))
    return _volver(msg=f"Seguro «{name.strip()}» añadido.")


@router.post("/seguros/{insurance_id}/editar")
def insurance_update(insurance_id: int, name: str = Form(""), category_id: str = Form("")):
    try:
        with cursor(inmediata=True) as cur:
            insurance.update_insurance(cur, insurance_id, name, _categoria(category_id))
    except ValueError as e:
        return _volver(err=str(e))
    return _volver(msg=f"Seguro «{name.strip()}» guardado.")


@router.post("/seguros/{insurance_id}/baja")
def insurance_archive(insurance_id: int):
    with cursor() as cur:
        nombre = insurance.set_archived(cur, insurance_id, True)
    if nombre is None:
        return _volver(err="Ese seguro ya no existe.")
    return _volver(msg=f"«{nombre}» dado de baja; su historia se queda.")


@router.post("/seguros/{insurance_id}/alta")
def insurance_restore(insurance_id: int):
    with cursor() as cur:
        nombre = insurance.set_archived(cur, insurance_id, False)
    if nombre is None:
        return _volver(err="Ese seguro ya no existe.")
    return _volver(msg=f"«{nombre}» reactivado.")
