"""Cola de trabajo con reintentos y recuperación tras un cierre inesperado."""
import fcntl
import time
from contextlib import contextmanager

from . import config, copias, db, guiones, ia, investigacion, publicaciones, video
from .registro import limpiar, log

MAX_INTENTOS = 3
MAX_POR_APROBAR = 7


class Ocupado(Exception):
    pass


@contextmanager
def _exclusivo():
    with open(config.datos() / "motor.lock", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Ocupado("Ya hay un proceso produciendo; espera a que termine") from None
        yield


def encolar(tipo, dato=""):
    """No duplica una tarea idéntica que siga pendiente."""
    dato = str(dato)
    with db.abrir() as con:
        con.execute("INSERT INTO tareas (tipo,dato,creado,actualizado) SELECT ?,?,?,? WHERE NOT EXISTS"
                    " (SELECT 1 FROM tareas WHERE tipo=? AND dato=? AND estado='pendiente')",
                    (tipo, dato, config.marca(), config.marca(), tipo, dato))


def _guion(dato):
    encolar("video", guiones.crear_pieza(int(dato)))


def _video(dato):
    video.producir(int(dato))
    publicaciones.programar(int(dato))


def _lote(dato):
    """Elige temas listos sin acumular más vídeos de los que se pueden revisar."""
    copias.diaria()
    investigacion.cargar_banco()
    pendientes = db.fila("SELECT COUNT(*) n FROM piezas WHERE estado IN ('guion','por_aprobar')")["n"]
    hueco = MAX_POR_APROBAR - pendientes
    if hueco <= 0:
        log.warning("Hay %s vídeos sin aprobar: no se producen más hasta que los revises", pendientes)
        return
    cantidad = min(int(dato), hueco)
    sql = "SELECT id FROM temas WHERE estado='listo' ORDER BY producto_id IS NULL, id LIMIT ?"
    temas = db.filas(sql, cantidad)
    if len(temas) < cantidad and ia.activa():
        investigacion.investigar()
        temas = db.filas(sql, cantidad)
    if not temas:
        raise ValueError("No quedan temas listos: agrega temas con puntos o configura una IA")
    for t in temas:
        encolar("guion", t["id"])


def _investigar(_):
    log.info("Investigación: %s", investigacion.investigar())


ACCIONES = {"guion": _guion, "video": _video, "lote": _lote, "investigar": _investigar, "copia": lambda _: copias.crear()}


def procesar():
    """Vacía la cola. Devuelve (hechas, lista de errores)."""
    hechas, errores, vistas = 0, [], set()
    with _exclusivo():
        # Con el candado tomado, «en_proceso» solo puede ser un cierre inesperado.
        n = db.ejecutar("UPDATE tareas SET estado=CASE WHEN intentos>=? THEN 'fallida' ELSE 'pendiente' END,"
                        " error='Se interrumpió' WHERE estado='en_proceso'", MAX_INTENTOS)[1]
        if n:
            log.warning("Se recuperaron %s tareas interrumpidas", n)
        while True:
            t = next((t for t in db.filas("SELECT * FROM tareas WHERE estado='pendiente' ORDER BY id")
                      if t["id"] not in vistas), None)
            if not t:
                return hechas, errores
            vistas.add(t["id"])
            db.ejecutar("UPDATE tareas SET estado='en_proceso', intentos=intentos+1, actualizado=? WHERE id=?",
                        config.marca(), t["id"])
            try:
                ACCIONES[t["tipo"]](t["dato"])
            except Exception as e:
                # Un dato incorrecto no se arregla reintentando; un corte de red, sí.
                definitivo = isinstance(e, (ValueError, config.ErrorConfig, ia.ErrorIA)) or t["intentos"] + 1 >= MAX_INTENTOS
                db.ejecutar("UPDATE tareas SET estado=?, error=?, actualizado=? WHERE id=?",
                            "fallida" if definitivo else "pendiente", limpiar(str(e))[:500], config.marca(), t["id"])
                log.error("Tarea %s (%s %s): %s", t["id"], t["tipo"], t["dato"], e, exc_info=not definitivo)
                errores.append(limpiar(f"{t['tipo']} {t['dato']}: {e}"))
            else:
                db.ejecutar("UPDATE tareas SET estado='hecha', error='', actualizado=? WHERE id=?",
                            config.marca(), t["id"])
                hechas += 1


def reintentar(tarea_id):
    db.ejecutar("UPDATE tareas SET estado='pendiente', intentos=0 WHERE id=? AND estado='fallida'", tarea_id)


def servicio(parar):
    """Bucle del panel: atiende la cola y lanza el lote diario una vez al día."""
    ultimo_intento = 0.0
    while not parar.is_set():
        try:
            ahora = config.ahora()
            hoy = ahora.strftime("%Y-%m-%d")
            if ahora.strftime("%H:%M") >= config.get("HORA_CICLO") and db.ajuste("ultimo_ciclo") != hoy:
                encolar("lote", int(config.numero("PIEZAS_POR_DIA")))
                db.ajuste("ultimo_ciclo", hoy)
            nuevas = db.fila("SELECT COUNT(*) n FROM tareas WHERE estado='pendiente' AND intentos=0")["n"]
            # Las que fallaron se reintentan cada 10 minutos, no en bucle.
            if nuevas or time.time() - ultimo_intento > 600:
                ultimo_intento = time.time()
                procesar()
        except Ocupado:
            pass
        except Exception:
            log.exception("Fallo en el servicio; se sigue ejecutando")
        parar.wait(3)
