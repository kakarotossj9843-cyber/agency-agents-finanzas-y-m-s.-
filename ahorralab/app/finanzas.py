"""Ingresos, gastos y rendimiento."""
from . import config, db
from .afiliados import _fecha, _numero


def registrar_gasto(concepto, monto, fecha=""):
    if not concepto.strip():
        raise ValueError("Falta el concepto del gasto")
    monto = _numero(monto, "El monto")
    if monto is None:
        raise ValueError("Falta el monto")
    db.ejecutar("INSERT INTO gastos (fecha,concepto,monto) VALUES (?,?,?)", _fecha(fecha), concepto.strip(), monto)


def resumen(mes=None):
    mes = mes or config.ahora().strftime("%Y-%m")
    v = db.fila("""SELECT
        COALESCE(SUM(CASE WHEN estado IN ('confirmada','pagada') THEN comision END),0) confirmada,
        COALESCE(SUM(CASE WHEN estado='pendiente' THEN comision END),0) pendiente,
        COALESCE(SUM(estado!='cancelada'),0) ventas FROM ventas WHERE fecha LIKE ?""", mes + "%")
    gastos = db.fila("SELECT COALESCE(SUM(monto),0) t FROM gastos WHERE fecha LIKE ?", mes + "%")["t"]
    clics = db.fila("SELECT COALESCE(SUM(cantidad),0) t FROM clics WHERE fecha LIKE ?", mes + "%")["t"]
    total = db.fila("SELECT COALESCE(SUM(monto),0) t FROM gastos")["t"]
    return {"mes": mes, "confirmada": v["confirmada"], "pendiente": v["pendiente"], "ventas": v["ventas"],
            "gastos": gastos, "neto": v["confirmada"] - gastos, "clics": clics,
            "conversion": v["ventas"] / clics * 100 if clics else None,
            "capital_restante": config.numero("CAPITAL_SOLES") - total, "meta": config.numero("META_MENSUAL_SOLES")}


def por_producto():
    return db.filas("""SELECT p.id, p.nombre, p.programa,
        (SELECT COALESCE(SUM(cantidad),0) FROM clics WHERE producto_id=p.id) clics,
        (SELECT COUNT(*) FROM ventas WHERE producto_id=p.id AND estado!='cancelada') ventas,
        (SELECT COALESCE(SUM(comision),0) FROM ventas WHERE producto_id=p.id AND estado IN ('confirmada','pagada')) comision
        FROM productos p ORDER BY comision DESC, clics DESC, p.id""")


def por_pieza():
    return db.filas("""SELECT z.id, z.titulo,
        (SELECT COALESCE(SUM(cantidad),0) FROM clics WHERE pieza_id=z.id) clics,
        (SELECT COALESCE(SUM(comision),0) FROM ventas WHERE pieza_id=z.id AND estado IN ('confirmada','pagada')) comision
        FROM piezas z WHERE clics>0 OR comision>0 ORDER BY comision DESC, clics DESC LIMIT 20""")
