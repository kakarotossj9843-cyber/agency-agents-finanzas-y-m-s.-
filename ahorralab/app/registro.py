"""Registro rotativo que nunca escribe secretos."""
import logging
import re
import sys
from logging.handlers import RotatingFileHandler

from . import config

_PATRONES = re.compile(r"((?:key|token|secret|code)=)[^&\s\"']+|(Bearer )\S+", re.I)


def limpiar(texto):
    for clave in config.SECRETOS:
        valor = config.get(clave)
        if valor:
            texto = texto.replace(valor, "***")
    return _PATRONES.sub(lambda m: (m.group(1) or m.group(2)) + "***", texto)


class _Formato(logging.Formatter):
    def format(self, record):
        return limpiar(super().format(record))


def configurar():
    log = logging.getLogger("ahorralab")
    if not log.handlers:
        log.setLevel(logging.INFO)
        archivo = RotatingFileHandler(config.datos() / "ahorralab.log", maxBytes=500_000,
                                      backupCount=3, encoding="utf-8")
        archivo.setFormatter(_Formato("%(asctime)s %(levelname)s %(message)s"))
        consola = logging.StreamHandler(sys.stderr)
        consola.setLevel(logging.WARNING)
        consola.setFormatter(_Formato("%(levelname)s: %(message)s"))
        log.addHandler(archivo)
        log.addHandler(consola)
    return log


log = logging.getLogger("ahorralab")
