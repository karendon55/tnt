"""Genera una base de datos de demostración con datos inventados.

Uso:  TNT_DB=$PWD/data/tnt-demo.db .venv/bin/python scripts_demo.py

No lee nada de la base real: el esquema lo crea la propia app (init_db) y las
filas se generan aquí. Sirve para probar el comportamiento de la interfaz
—categorizar, borrar, filtrar— sin tocar dinero de verdad.
"""
import os, random, hashlib, datetime, sys

if not os.environ.get("TNT_DB"):
    sys.exit("Define TNT_DB antes de ejecutar, o crearás la base real.")

# Para encontrar app/ al lanzarlo como `python scripts/make_demo_db.py` desde la raíz.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import DB_PATH
from app.db import init_db, cursor as db_cursor

init_db()
random.seed(20260908)

CUENTAS = [
    ("Cuenta corriente", "Banco Demo", "ES0000000000000000000001", "bank", 1200.0),
    ("Cuenta de ahorro", "Banco Demo", "ES0000000000000000000002", "bank", 8000.0),
    ("Tarjeta", "Otro Banco", "ES0000000000000000000003", "bank", 0.0),
]
GASTOS = [
    ("Supermercado Ejemplo", "Alimentación", (-90, -8)),
    ("Gasolinera Ejemplo", "Vehículo y transporte", (-70, -30)),
    ("Cafetería Ejemplo", "Ocio y viajes", (-25, -3)),
    ("Tienda Ejemplo", "Compras", (-60, -5)),
    ("Farmacia Ejemplo", "Educación y salud", (-40, -4)),
    ("Recibo de la luz", "Hogar", (-120, -45)),
    ("Recibo del agua", "Hogar", (-40, -18)),
    ("Transporte público", "Vehículo y transporte", (-30, -10)),
]
INGRESOS = [("Nómina", "Nómina y otras prestaciones", (1600, 2100)),
            ("Devolución", "Ingresos varios", (5, 60))]

with db_cursor() as cur:
    if cur.execute("select count(*) from transactions").fetchone()[0]:
        sys.exit(f"{DB_PATH} ya tiene movimientos; borra el fichero si quieres regenerarla.")

    cats = {n: i for i, n in cur.execute("select id, name from categories")}
    for nombre, banco, iban, tipo, saldo in CUENTAS:
        cur.execute("insert into accounts(name,bank,iban,type,initial_balance) values(?,?,?,?,?)",
                    (nombre, banco, iban, tipo, saldo))
    ids = [r[0] for r in cur.execute("select id from accounts")]

    hoy = datetime.date(2026, 8, 31)
    n = 0
    for dia in range(240):                       # ocho meses
        f = hoy - datetime.timedelta(days=dia)
        movs = [random.choice(GASTOS) for _ in range(random.randint(0, 4))]
        if f.day == 1:
            movs.append(INGRESOS[0])
        if random.random() < .05:
            movs.append(INGRESOS[1])
        for desc, cat, (lo, hi) in movs:
            imp = round(random.uniform(lo, hi), 2)
            cuenta = random.choice(ids)
            h = hashlib.sha256(f"{f}{desc}{imp}{cuenta}{n}".encode()).hexdigest()
            # una de cada seis se queda sin categoría, para poder probar el
            # flujo de categorizar a mano
            cid = None if n % 6 == 0 else cats.get(cat)
            cur.execute(
                "insert into transactions(account_id,date,amount,description,category_id,hash,imported_at)"
                " values(?,?,?,?,?,?,?)",
                (cuenta, f.isoformat(), imp, desc, cid, h, datetime.datetime.now().isoformat(timespec="seconds")))
            n += 1

    # Un fondo con el informe de cada mes: su valor, dos aportaciones desde la
    # cuenta de ahorro (traspasos enlazados) y la cifra del índice de
    # referencia, que va un mes por detrás y con un decimal, como en los
    # informes. Se crea después de los movimientos al azar para que ninguno
    # caiga en él. Así Inversiones y su vista «Frente al índice» tienen algo
    # que enseñar sin datos de nadie.
    from app.services.benchmark import month_end, save_index

    cur.execute("insert into accounts(name,bank,type,initial_balance) values(?,?,?,?)",
                ("Fondo indexado", "Gestora Demo", "investment", 20000.0))
    fondo, ahorro = cur.lastrowid, ids[1]
    traspaso = cats.get("Traspaso entre cuentas")
    aportaciones = {datetime.date(2025, 11, 14): 500.0, datetime.date(2026, 3, 20): 300.0}
    for dia, importe in aportaciones.items():
        sale = cur.execute(
            "insert into transactions(account_id,date,amount,description,category_id,hash) values(?,?,?,?,?,?)",
            (ahorro, dia.isoformat(), -importe, "Aportación al fondo", traspaso, f"demo-fondo-sale-{dia}")).lastrowid
        entra = cur.execute(
            "insert into transactions(account_id,date,amount,description,category_id,hash) values(?,?,?,?,?,?)",
            (fondo, dia.isoformat(), importe, "Aportación al fondo", traspaso, f"demo-fondo-entra-{dia}")).lastrowid
        cur.execute("update transactions set transfer_id=? where id=?", (entra, sale))
        cur.execute("update transactions set transfer_id=? where id=?", (sale, entra))

    # Rentabilidad de cada mes, en %: el fondo rinde un poco menos los meses en
    # que cobra la comisión trimestral (enero, abril, julio, octubre).
    # De septiembre de 2025 a agosto de 2026.
    del_fondo = [0.21, 0.08, 0.22, 0.19, 0.07, 0.24, 0.20, 0.06, 0.23, 0.21, 0.07, 0.18]
    del_indice = [0.19, 0.20, 0.18, 0.21, 0.20, 0.19, 0.20, 0.18, 0.21, 0.19, 0.20]
    mes, valor, acumulado = datetime.date(2025, 8, 31), 20310.0, 3.1
    for i in range(13):
        if i:
            siguiente = month_end(mes + datetime.timedelta(days=1))
            valor = valor * (1 + del_fondo[i - 1] / 100) + sum(
                a for d, a in aportaciones.items() if mes < d <= siguiente)
            mes = siguiente
        cur.execute("insert into account_valuations(account_id,date,value,note) values(?,?,?,?)",
                    (fondo, mes.isoformat(), round(valor, 2), "Informe mensual (demo)"))
        if i < 12:                         # el de agosto de 2026 aún no se ha publicado
            if i:
                acumulado = (1 + acumulado / 100) * (1 + del_indice[i - 1] / 100) * 100 - 100
            save_index(cur, fondo, mes, round(acumulado, 1))

print(f"Base de demostración lista: {DB_PATH}")
print(f"  {n} movimientos inventados, {len(CUENTAS)} cuentas y un fondo, del "
      f"{(hoy - datetime.timedelta(days=239)):%d/%m/%Y} al {hoy:%d/%m/%Y}")
