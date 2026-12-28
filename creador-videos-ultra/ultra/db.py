"""SQLite: proyectos, producciones, eventos y ajustes. Una conexión por operación (seguro entre hilos)."""
import json
import sqlite3
import time
from contextlib import contextmanager

from . import config

ESTADOS = ["RECEIVED", "VALIDATING", "CREATIVE_READY", "ASSETS_READY", "EDITING", "RENDERING", "QUALITY_CHECK",
           "COMPLETED", "FAILED"]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS proyectos(
  id TEXT PRIMARY KEY, titulo TEXT NOT NULL, tema TEXT NOT NULL, duracion INTEGER NOT NULL,
  creado REAL NOT NULL, actualizado REAL NOT NULL, archivado INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS producciones(
  id TEXT PRIMARY KEY, proyecto TEXT NOT NULL REFERENCES proyectos(id), estado TEXT NOT NULL,
  en_cola INTEGER NOT NULL DEFAULT 0, espera TEXT, detalle TEXT NOT NULL DEFAULT '',
  progreso REAL NOT NULL DEFAULT 0, intentos INTEGER NOT NULL DEFAULT 0, error TEXT,
  opciones TEXT NOT NULL DEFAULT '{}', resultado TEXT NOT NULL DEFAULT '{}',
  creado REAL NOT NULL, actualizado REAL NOT NULL, terminado REAL);
CREATE TABLE IF NOT EXISTS eventos(
  n INTEGER PRIMARY KEY, produccion TEXT NOT NULL, t REAL NOT NULL, nivel TEXT NOT NULL, texto TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ev ON eventos(produccion, n);
CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gastos(
  n INTEGER PRIMARY KEY, autorizacion TEXT NOT NULL, proyecto TEXT NOT NULL, escena TEXT NOT NULL, lado TEXT NOT NULL,
  prompt TEXT NOT NULL, usd REAL NOT NULL, estado TEXT NOT NULL, uri TEXT, archivo TEXT, creado REAL NOT NULL);
"""


@contextmanager
def abrir():
    c = sqlite3.connect(config.DB, timeout=20)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()


def iniciar():
    config.preparar()
    with abrir() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(ESQUEMA)


def filas(sql, *args):
    with abrir() as c:
        return [dict(r) for r in c.execute(sql, args)]


def fila(sql, *args):
    r = filas(sql, *args)
    return r[0] if r else None


def ejecutar(sql, *args):
    with abrir() as c:
        return c.execute(sql, args).rowcount


def insertar(sql, *args):
    with abrir() as c:
        return c.execute(sql, args).lastrowid


def produccion(pid):
    p = fila("SELECT * FROM producciones WHERE id=?", pid)
    if p:
        p["opciones"], p["resultado"] = json.loads(p["opciones"]), json.loads(p["resultado"])
    return p


def actualizar(pid, **campos):
    for k in ("opciones", "resultado"):
        if k in campos:
            campos[k] = json.dumps(campos[k], ensure_ascii=False)
    campos["actualizado"] = time.time()
    ejecutar(f"UPDATE producciones SET {','.join(k + '=?' for k in campos)} WHERE id=?", *campos.values(), pid)


def evento(pid, texto, nivel="info"):
    ejecutar("INSERT INTO eventos(produccion,t,nivel,texto) VALUES(?,?,?,?)", pid, time.time(), nivel, texto[:2000])


def ajustes():
    a = dict(config.AJUSTES)
    a.update({r["clave"]: json.loads(r["valor"]) for r in filas("SELECT * FROM ajustes") if r["clave"] in a})
    return a


def guardar_ajustes(nuevos):
    with abrir() as c:
        for k, v in nuevos.items():
            c.execute("INSERT OR REPLACE INTO ajustes VALUES(?,?)", (k, json.dumps(v)))
