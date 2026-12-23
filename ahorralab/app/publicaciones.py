"""Calendario editorial, aprobación y cola de publicaciones."""
from datetime import timedelta

from . import config, db, guiones

TERMINADAS = ("publicada", "cancelada")


def _hueco():
    """Primer día con sitio, a la hora de publicación configurada."""
    hora = config.get("HORA_PUBLICACION")
    por_dia = max(1, int(config.numero("PIEZAS_POR_DIA")))
    ocupados = {f["d"]: f["n"] for f in db.filas(
        "SELECT substr(programada,1,10) d, COUNT(DISTINCT pieza_id) n FROM publicaciones"
        " WHERE estado!='cancelada' GROUP BY d")}
    dia = config.ahora()
    if dia.strftime("%H:%M") >= hora:
        dia += timedelta(days=1)
    while ocupados.get(dia.strftime("%Y-%m-%d"), 0) >= por_dia:
        dia += timedelta(days=1)
    return f"{dia:%Y-%m-%d} {hora}"


def programar(pieza_id):
    if db.fila("SELECT 1 FROM publicaciones WHERE pieza_id=?", pieza_id):
        return
    fecha = _hueco()
    for p in config.plataformas():
        db.ejecutar("INSERT INTO publicaciones (pieza_id,plataforma,programada,actualizado) VALUES (?,?,?,?)",
                    pieza_id, p, fecha, config.marca())


def aprobar(pieza_id):
    """Solo se llama por una acción de la persona. Prepara los textos; no publica."""
    pieza = db.fila("SELECT * FROM piezas WHERE id=?", pieza_id)
    if not pieza or pieza["estado"] != "por_aprobar":
        raise ValueError("Esa pieza no está esperando aprobación")
    carpeta = config.salida() / pieza["carpeta"]
    if not (carpeta / "video.mp4").is_file():
        raise ValueError("Falta el vídeo de esa pieza: vuelve a generarlo")
    programar(pieza_id)
    pubs = db.filas("SELECT * FROM publicaciones WHERE pieza_id=? AND estado='pendiente'", pieza_id)
    for p in pubs:
        (carpeta / f"texto_{p['plataforma']}.txt").write_text(
            guiones.texto_publicacion(pieza, p["plataforma"]), encoding="utf-8")
    vencida = any(p["programada"] < config.marca()[:16] for p in pubs)
    fecha = _hueco() if vencida else None
    with db.abrir() as con:
        con.execute("UPDATE piezas SET estado='aprobada' WHERE id=?", (pieza_id,))
        con.execute("UPDATE publicaciones SET estado='lista', programada=COALESCE(?,programada), actualizado=?"
                    " WHERE pieza_id=? AND estado='pendiente'", (fecha, config.marca(), pieza_id))


def rechazar(pieza_id):
    with db.abrir() as con:
        if not con.execute("UPDATE piezas SET estado='rechazada' WHERE id=? AND estado IN ('guion','por_aprobar')",
                           (pieza_id,)).rowcount:
            raise ValueError("Esa pieza no se puede rechazar")
        con.execute("UPDATE publicaciones SET estado='cancelada', actualizado=? WHERE pieza_id=? AND estado='pendiente'",
                    (config.marca(), pieza_id))


def marcar_publicada(pub_id, url=""):
    url = url.strip()
    if url and not url.startswith("https://"):
        raise ValueError("El enlace debe empezar por https://")
    if not db.ejecutar("UPDATE publicaciones SET estado='publicada', url=CASE WHEN ?='' THEN url ELSE ? END, actualizado=?"
                       " WHERE id=? AND estado IN ('lista','subiendo','subida_privada')",
                       url, url, config.marca(), pub_id)[1]:
        raise ValueError("Esa publicación no está lista: aprueba antes la pieza")


def cola():
    return db.filas("""SELECT p.*, z.titulo, z.carpeta, z.estado pieza_estado FROM publicaciones p
        JOIN piezas z ON z.id=p.pieza_id WHERE p.estado!='cancelada'
        ORDER BY p.estado='publicada', p.programada, p.pieza_id, p.plataforma LIMIT 200""")
