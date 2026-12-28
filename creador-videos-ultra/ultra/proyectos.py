"""Gestor de proyectos: crear, duplicar, archivar, recuperar, importar y exportar."""
import re
import shutil
import time
import uuid
from pathlib import Path

from . import clips, config, db, pack, tresd


class NoExiste(Exception):
    pass


class Ocupado(Exception):
    pass


def carpeta(pid):
    if not re.fullmatch(r"[0-9a-f]{12}", pid or ""):
        raise NoExiste("Proyecto no válido")
    return config.PROYECTOS / pid


def titulo_de(tema):
    t = re.sub(r"^\s*(crea(r|me)?|haz(me)?|genera(r|me)?|quiero)\s+(un|una|el|la)?\s*"
               r"(vídeo|video|documental|corto|reel)?\s*(sobre|de|acerca de)?\s*", "", tema, flags=re.I).strip()
    t = t or tema.strip()
    return (t[:1].upper() + t[1:])[:80]


def obtener(pid):
    carpeta(pid)
    p = db.fila("SELECT * FROM proyectos WHERE id=?", pid)
    if not p:
        raise NoExiste("El proyecto no existe")
    return p


def crear(tema, duracion=60, titulo=None):
    tema = re.sub(r"\s+", " ", tema).strip()[:500]
    if not tema:
        raise ValueError("Escribe un tema")
    duracion = min(600, max(10, int(duracion)))
    pid, t = uuid.uuid4().hex[:12], time.time()
    for d in ("pack/assets", "historial", "trabajo", "exportaciones"):
        (carpeta(pid) / d).mkdir(parents=True)
    db.ejecutar("INSERT INTO proyectos VALUES(?,?,?,?,?,?,0)", pid, titulo or titulo_de(tema), tema, duracion, t, t)
    return obtener(pid)


def tocar(pid):
    db.ejecutar("UPDATE proyectos SET actualizado=? WHERE id=?", time.time(), pid)


def libre(pid):
    """Impide cambiar los materiales mientras se está produciendo con ellos."""
    if db.fila("SELECT id FROM producciones WHERE proyecto=? AND en_cola=1", pid):
        raise Ocupado("Hay una producción en marcha; detenla antes de cambiar los materiales")


def _tras_importar(pid):
    p = pack.cargar(carpeta(pid) / "pack")["proyecto"]
    (carpeta(pid) / "pack" / "assets").mkdir(exist_ok=True)
    titulo = pack._texto(p.get("title"))[:80] or obtener(pid)["titulo"]
    dur = int(pack._numero(p.get("duration_s"), 0)) or obtener(pid)["duracion"]
    db.ejecutar("UPDATE proyectos SET titulo=?, duracion=?, actualizado=? WHERE id=?", titulo, dur, time.time(), pid)


def importar_zip(pid, ruta):
    libre(pid)
    c = carpeta(pid)
    pack.importar_zip(ruta, c / "pack", c / "historial", c / "entrante")
    _tras_importar(pid)


def importar_json(pid, texto):
    libre(pid)
    c = carpeta(pid)
    pack.importar_json(pack.extraer_json(texto), c / "pack", c / "historial", c / "entrante")
    _tras_importar(pid)


def nuevo_desde_zip(ruta):
    p = crear("Paquete importado")
    try:
        importar_zip(p["id"], ruta)
    except Exception:
        db.ejecutar("DELETE FROM proyectos WHERE id=?", p["id"])
        shutil.rmtree(carpeta(p["id"]), ignore_errors=True)
        raise
    d = pack.cargar(carpeta(p["id"]) / "pack")["proyecto"]
    db.ejecutar("UPDATE proyectos SET tema=? WHERE id=?", pack._texto(d.get("topic") or d.get("title")) or
                "Paquete importado", p["id"])
    return obtener(p["id"])


def duplicar(pid):
    o = obtener(pid)
    n = crear(o["tema"], o["duracion"], f"{o['titulo'][:70]} (copia)")
    shutil.copytree(carpeta(pid) / "pack", carpeta(n["id"]) / "pack", dirs_exist_ok=True)
    return n


def archivar(pid, si=True):
    obtener(pid)
    if si:
        libre(pid)
    db.ejecutar("UPDATE proyectos SET archivado=? WHERE id=?", int(si), pid)


def nombre_libre(dir_, nombre):
    """Nombre que no pisa ningún archivo existente."""
    n = pack.nombre_seguro(nombre)
    base, ext = Path(n).stem, Path(n).suffix.lower()
    k, r = 1, base + ext
    while (dir_ / r).exists():
        k += 1
        r = f"{base}_{k}{ext}"
    return r


def guardar_asset(pid, tmp, nombre, escena=None, campo="asset"):
    libre(pid)
    if Path(nombre).suffix.lower() not in config.IMAGENES | config.CLIPS | config.AUDIOS:
        raise ValueError("Tipo de archivo no admitido")
    base = carpeta(pid) / "pack"
    (base / "assets").mkdir(parents=True, exist_ok=True)
    n = nombre_libre(base / "assets", nombre)
    shutil.move(tmp, base / "assets" / n)
    if escena:
        try:
            pack.asignar_asset(base, escena, campo, n)
        except Exception:
            (base / "assets" / n).unlink(missing_ok=True)
            raise
    tocar(pid)
    return n


def ficha(pid):
    """Proyecto con su validación, escenas y producciones."""
    p = obtener(pid)
    base = carpeta(pid) / "pack"
    p["tiene_pack"] = (base / "storyboard.json").is_file()
    p["escenas"], p["informe"] = [], None
    if p["tiene_pack"]:
        p["informe"] = pack.validar(base, sondear=False)
        try:
            contenido = pack.cargar(base)
            for e in contenido["escenas"]:
                rutas = {c: pack.ruta_asset(base, e.get(c)) for c in ("asset", "asset_vertical", "asset_horizontal")}
                p["escenas"].append({
                    "mundo": tresd.mundo(e)[0] or tresd.proponer(e)["type"],
                    "foto": {v[0]: ("animada" if a else "quieta") if r else "" for f, v in config.FORMATOS.items()
                             for r, a in [tresd.foto_de(base, e, f)]},
                    "prompt_video": clips.prompt_de(e, contenido["edicion"]), "clip_s": clips.segundos(e),
                    **{k: e[k] for k in ("id", "duration", "narration", "on_screen_text", "visual_prompt", "camera",
                                         "transition")},
                    "archivos": {k: r.relative_to((base / "assets").resolve()).as_posix() for k, r in rutas.items() if r}})
        except pack.ErrorPack:
            pass
    p["producciones"] = [db.produccion(x["id"]) for x in
                         db.filas("SELECT id FROM producciones WHERE proyecto=? ORDER BY creado DESC LIMIT 20", pid)]
    return p
