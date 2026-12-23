"""Copias de seguridad de la base de datos (nunca incluyen .env)."""
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from . import config, db
from .registro import log

CONSERVAR = 14


def _comprobar(ruta):
    try:
        with closing(sqlite3.connect(ruta)) as con:
            sana = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            return sana and bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='piezas'").fetchone())
    except sqlite3.DatabaseError:
        return False


def crear():
    carpeta = config.datos() / "copias"
    carpeta.mkdir(exist_ok=True)
    destino = carpeta / f"ahorralab-{config.ahora():%Y%m%d-%H%M%S-%f}.db"
    with closing(sqlite3.connect(db.ruta())) as origen, closing(sqlite3.connect(destino)) as copia:
        origen.backup(copia)
    if not _comprobar(destino):
        destino.unlink()
        raise RuntimeError("La copia de seguridad salió dañada y se descartó")
    for vieja in sorted(carpeta.glob("ahorralab-*.db"))[:-CONSERVAR]:
        vieja.unlink()
    externa = config.get("COPIA_EXTERNA")
    if externa:
        try:
            Path(externa).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(destino, Path(externa) / "ahorralab-ultima.db")
        except OSError as e:
            log.warning("No se pudo guardar la copia externa: %s", e)
    log.info("Copia creada: %s", destino.name)
    return destino


def diaria():
    hoy = config.ahora().strftime("%Y%m%d")
    if not list((config.datos() / "copias").glob(f"ahorralab-{hoy}-*.db")):
        crear()


def restaurar(ruta):
    ruta = Path(ruta).expanduser()
    if not ruta.is_file() or not _comprobar(ruta):
        raise ValueError("Ese archivo no es una copia válida de AHORRALAB")
    # Se carga antes de copiar la actual: la rotación podría borrar la elegida.
    with closing(sqlite3.connect(":memory:")) as memoria:
        with closing(sqlite3.connect(ruta)) as origen:
            origen.backup(memoria)
        previa = crear()
        with closing(sqlite3.connect(db.ruta())) as destino:
            memoria.backup(destino)
    db.iniciar()
    return previa
