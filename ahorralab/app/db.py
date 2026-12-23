"""Base de datos SQLite."""
import sqlite3
from contextlib import contextmanager

from . import config

ESQUEMA = """
CREATE TABLE IF NOT EXISTS productos (
  id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, programa TEXT NOT NULL DEFAULT '',
  enlace TEXT NOT NULL, param_subid TEXT NOT NULL DEFAULT '',
  precio REAL, comision_pct REAL, precio_fecha TEXT,
  beneficios TEXT NOT NULL DEFAULT '', imagen TEXT NOT NULL DEFAULT '',
  activo INTEGER NOT NULL DEFAULT 1, creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS temas (
  id INTEGER PRIMARY KEY, titulo TEXT NOT NULL UNIQUE, puntos TEXT NOT NULL DEFAULT '',
  fuente TEXT NOT NULL, detalle TEXT NOT NULL DEFAULT '', producto_id INTEGER REFERENCES productos(id),
  estado TEXT NOT NULL DEFAULT 'sugerido' CHECK (estado IN ('sugerido','listo','usado','descartado')),
  creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS piezas (
  id INTEGER PRIMARY KEY, tema_id INTEGER REFERENCES temas(id), producto_id INTEGER REFERENCES productos(id),
  titulo TEXT NOT NULL, guion TEXT NOT NULL, avisos TEXT NOT NULL DEFAULT '',
  carpeta TEXT NOT NULL DEFAULT '', duracion REAL,
  estado TEXT NOT NULL DEFAULT 'guion' CHECK (estado IN ('guion','por_aprobar','aprobada','rechazada')),
  creado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS publicaciones (
  id INTEGER PRIMARY KEY, pieza_id INTEGER NOT NULL REFERENCES piezas(id), plataforma TEXT NOT NULL,
  programada TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente'
    CHECK (estado IN ('pendiente','lista','subiendo','subida_privada','publicada','cancelada')),
  url TEXT NOT NULL DEFAULT '', actualizado TEXT NOT NULL, UNIQUE (pieza_id, plataforma));
CREATE TABLE IF NOT EXISTS clics (
  id INTEGER PRIMARY KEY, producto_id INTEGER NOT NULL REFERENCES productos(id),
  pieza_id INTEGER REFERENCES piezas(id), fecha TEXT NOT NULL,
  cantidad INTEGER NOT NULL CHECK (cantidad > 0), fuente TEXT NOT NULL, referencia TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS ventas (
  id INTEGER PRIMARY KEY, producto_id INTEGER NOT NULL REFERENCES productos(id),
  pieza_id INTEGER REFERENCES piezas(id), fecha TEXT NOT NULL,
  monto REAL NOT NULL CHECK (monto >= 0), comision REAL NOT NULL CHECK (comision >= 0),
  estado TEXT NOT NULL CHECK (estado IN ('pendiente','confirmada','pagada','cancelada')),
  fuente TEXT NOT NULL, referencia TEXT NOT NULL, UNIQUE (fuente, referencia));
CREATE TABLE IF NOT EXISTS gastos (
  id INTEGER PRIMARY KEY, fecha TEXT NOT NULL, concepto TEXT NOT NULL,
  monto REAL NOT NULL CHECK (monto >= 0), categoria TEXT NOT NULL DEFAULT 'general');
CREATE TABLE IF NOT EXISTS consumo (
  id INTEGER PRIMARY KEY, fecha TEXT NOT NULL, servicio TEXT NOT NULL, unidades INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tareas (
  id INTEGER PRIMARY KEY, tipo TEXT NOT NULL, dato TEXT NOT NULL DEFAULT '',
  estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente','en_proceso','hecha','fallida')),
  intentos INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
  creado TEXT NOT NULL, actualizado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""


def ruta():
    return config.datos() / "ahorralab.db"


@contextmanager
def abrir():
    """Una conexión por operación: confirma al salir y deshace si hay error."""
    con = sqlite3.connect(ruta(), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def iniciar():
    with abrir() as con:
        con.executescript(ESQUEMA)


def filas(sql, *args):
    with abrir() as con:
        return con.execute(sql, args).fetchall()


def fila(sql, *args):
    with abrir() as con:
        return con.execute(sql, args).fetchone()


def ejecutar(sql, *args):
    """Devuelve (último id, filas afectadas)."""
    with abrir() as con:
        cur = con.execute(sql, args)
        return cur.lastrowid, cur.rowcount


def ajuste(clave, valor=None):
    if valor is None:
        f = fila("SELECT valor FROM ajustes WHERE clave=?", clave)
        return f["valor"] if f else ""
    ejecutar("INSERT INTO ajustes VALUES (?,?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
             clave, valor)
    return valor
