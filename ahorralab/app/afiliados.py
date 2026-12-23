"""Productos afiliados, enlaces, clics y ventas."""
import csv
import hashlib
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import config, db

ESTADOS = ("pendiente", "confirmada", "pagada", "cancelada")


def _numero(valor, nombre, maximo=None):
    if valor in (None, ""):
        return None
    try:
        n = float(str(valor).replace("S/", "").replace(" ", "").replace(",", "."))
    except ValueError:
        raise ValueError(f"{nombre} debe ser un número, por ejemplo 59.90") from None
    if not 0 <= n < (maximo or 1e9):
        raise ValueError(f"{nombre} está fuera de rango")
    return n


def _fecha(valor):
    valor = (valor or "").strip()
    if not valor:
        return config.ahora().strftime("%Y-%m-%d")
    try:
        return datetime.strptime(valor[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Fecha no válida: {valor}. Usa AAAA-MM-DD") from None


def obtener(producto_id):
    p = db.fila("SELECT * FROM productos WHERE id=?", producto_id)
    if not p:
        raise ValueError(f"No existe el producto {producto_id}")
    return p


def agregar(nombre, enlace, programa="", precio=None, comision_pct=None, beneficios="", imagen="", param_subid=""):
    nombre, enlace = nombre.strip(), enlace.strip()
    partes = urlsplit(enlace)
    if not nombre:
        raise ValueError("Falta el nombre del producto")
    if partes.scheme != "https" or not partes.netloc:
        raise ValueError("El enlace debe empezar por https://")
    if imagen and not Path(imagen).expanduser().is_file():
        raise ValueError("No encuentro esa imagen en el teléfono")
    if param_subid and not re.fullmatch(r"[\w-]{1,30}", param_subid):
        raise ValueError("El parámetro de seguimiento solo admite letras, números y guiones")
    precio = _numero(precio, "El precio")
    return db.ejecutar(
        "INSERT INTO productos (nombre,programa,enlace,param_subid,precio,comision_pct,precio_fecha,beneficios,imagen,creado)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)", nombre, programa.strip(), enlace, param_subid, precio,
        _numero(comision_pct, "La comisión", 100.0001), _fecha("") if precio is not None else None,
        beneficios.strip(), str(Path(imagen).expanduser()) if imagen else "", config.marca())[0]


def enlace(producto, pieza_id):
    """Añade el identificador del vídeo si el programa del producto admite uno."""
    if not producto["param_subid"]:
        return producto["enlace"]
    u = urlsplit(producto["enlace"])
    consulta = [(c, v) for c, v in parse_qsl(u.query, keep_blank_values=True) if c != producto["param_subid"]]
    consulta.append((producto["param_subid"], f"pieza{pieza_id}"))
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(consulta), u.fragment))


def _pieza(valor):
    m = re.fullmatch(r"(?:pieza)?(\d+)", str(valor or "").strip())
    return int(m.group(1)) if m and db.fila("SELECT 1 FROM piezas WHERE id=?", int(m.group(1))) else None


def registrar_venta(producto_id, monto, comision, referencia, fuente="manual", estado="pendiente", fecha="", pieza=""):
    """La referencia es el n.º de pedido del programa: evita duplicados y permite verificar."""
    if not str(referencia or "").strip():
        raise ValueError("Falta el número de pedido o transacción del programa")
    if estado not in ESTADOS:
        raise ValueError("Estado no válido: usa " + ", ".join(ESTADOS))
    monto, comision = _numero(monto, "El monto"), _numero(comision, "La comisión")
    if monto is None or comision is None:
        raise ValueError("Faltan el monto o la comisión")
    obtener(producto_id)
    db.ejecutar(
        "INSERT INTO ventas (producto_id,pieza_id,fecha,monto,comision,estado,fuente,referencia) VALUES (?,?,?,?,?,?,?,?)"
        " ON CONFLICT(fuente,referencia) DO UPDATE SET estado=excluded.estado, monto=excluded.monto,"
        " comision=excluded.comision", producto_id, _pieza(pieza), _fecha(fecha), monto, comision, estado,
        fuente, str(referencia).strip())


def registrar_clics(producto_id, cantidad, fecha="", fuente="manual", pieza=""):
    """Un total por producto, vídeo, día y fuente: repetirlo lo actualiza, no lo suma."""
    try:
        cantidad = int(cantidad)
    except (TypeError, ValueError):
        raise ValueError("La cantidad de clics debe ser un número entero") from None
    if cantidad < 1:
        raise ValueError("La cantidad de clics debe ser mayor que cero")
    obtener(producto_id)
    fecha, pieza_id = _fecha(fecha), _pieza(pieza)
    clave = hashlib.sha256(f"{producto_id}|{pieza_id}|{fecha}|{fuente}".encode()).hexdigest()
    db.ejecutar("INSERT INTO clics (producto_id,pieza_id,fecha,cantidad,fuente,referencia) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(referencia) DO UPDATE SET cantidad=excluded.cantidad",
                producto_id, pieza_id, fecha, cantidad, fuente, clave)


def importar(tipo, ruta):
    """CSV del programa de afiliados.
    ventas: producto_id,fecha,monto,comision,estado,referencia[,pieza]
    clics:  producto_id,fecha,cantidad[,pieza]
    Devuelve (importadas, errores)."""
    ruta = Path(ruta).expanduser()
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        muestra = f.readline()
        f.seek(0)
        lector = csv.DictReader(f, delimiter=";" if muestra.count(";") > muestra.count(",") else ",")
        faltan = ({"producto_id", "fecha", "monto", "comision", "estado", "referencia"} if tipo == "ventas"
                  else {"producto_id", "fecha", "cantidad"}) - set(lector.fieldnames or [])
        if faltan:
            raise ValueError("Al CSV le faltan columnas: " + ", ".join(sorted(faltan)))
        bien, errores = 0, []
        for n, r in enumerate(lector, 2):
            try:
                producto = obtener(r["producto_id"])
                fuente = "csv:" + (producto["programa"] or f"producto{producto['id']}")
                if tipo == "ventas":
                    registrar_venta(producto["id"], r["monto"], r["comision"], r["referencia"], fuente,
                                    (r["estado"] or "").strip().lower(), r["fecha"], r.get("pieza"))
                else:
                    registrar_clics(producto["id"], r["cantidad"], r["fecha"], fuente, r.get("pieza"))
                bien += 1
            except ValueError as e:
                errores.append(f"Línea {n}: {e}")
    return bien, errores
