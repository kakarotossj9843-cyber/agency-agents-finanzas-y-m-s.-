"""Peticiones HTTP con reintentos, solo con la biblioteca estándar."""
import json
import time
import urllib.error
import urllib.request

from .registro import limpiar


class ErrorRed(Exception):
    def __init__(self, mensaje, codigo=None):
        super().__init__(limpiar(mensaje))
        self.codigo = codigo


def pedir(url, datos=None, cabeceras=None, metodo=None, espera=90, intentos=3):
    """Devuelve (cuerpo, cabeceras). Reintenta 429, 5xx y cortes de conexión."""
    cab = {"User-Agent": "ahorralab-engine", **(cabeceras or {})}
    if isinstance(datos, (dict, list)):
        datos = json.dumps(datos).encode()
        cab["Content-Type"] = "application/json"
    for n in range(intentos):
        try:
            sol = urllib.request.Request(url, data=datos, headers=cab, method=metodo)
            with urllib.request.urlopen(sol, timeout=espera) as r:
                return r.read(), r.headers
        except urllib.error.HTTPError as e:
            detalle = e.read(600).decode("utf-8", "replace")
            error = ErrorRed(f"HTTP {e.code} en {url.split('?')[0]}: {detalle}", e.code)
            if e.code != 429 and e.code < 500:
                raise error from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            error = ErrorRed(f"Sin conexión con {url.split('?')[0]}: {e}")
        if n < intentos - 1:
            time.sleep(2 ** n * 2)
    raise error


def pedir_json(*args, **kw):
    cuerpo, _ = pedir(*args, **kw)
    return json.loads(cuerpo)
