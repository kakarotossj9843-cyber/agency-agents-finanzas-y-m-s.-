"""API y panel web. Por defecto solo escucha en el propio teléfono (127.0.0.1)."""
import fcntl
import hmac
import os
import shutil
import tempfile
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import __version__, clips, config, db, eleven, ff, ia, imagenes, mover, pack, profundidad, proyectos, tresd, voz
from .orquestador import Orquestador

LOCALES = {"127.0.0.1", "localhost", "::1", "[::1]"}
MAX_SUBIDA = 1_500_000_000
orq = None


@asynccontextmanager
async def vida(app):
    global orq
    if config.HOST not in LOCALES and len(config.TOKEN) < 16:
        raise RuntimeError("Para abrir el panel a la red define ULTRA_TOKEN con 16 caracteres o más")
    db.iniciar()
    cerrojo = open(config.HOME / "ultra.lock", "w")
    try:
        fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise RuntimeError("Creador de Vídeos Ultra ya está abierto en otra ventana") from None
    for x in config.TMP.iterdir():
        x.unlink() if x.is_file() else shutil.rmtree(x, ignore_errors=True)
    orq = Orquestador()
    orq.arrancar()
    yield
    await run_in_threadpool(orq.apagar)
    cerrojo.close()


app = FastAPI(title="Creador de Vídeos Ultra", version=__version__, lifespan=vida, docs_url=None, redoc_url=None)


@app.middleware("http")
async def proteger(req: Request, seguir):
    anfitrion = req.headers.get("host", "").rsplit(":", 1)[0]
    if not config.TOKEN and anfitrion not in LOCALES:  # frena el «DNS rebinding»
        return JSONResponse({"detail": "Acceso solo desde este dispositivo"}, 403)
    if config.TOKEN:
        dado = req.query_params.get("token")
        if dado and req.url.path == "/" and hmac.compare_digest(dado.encode(), config.TOKEN.encode()):
            r = RedirectResponse("/", 303)
            r.set_cookie("ultra_token", dado, httponly=True, samesite="strict", max_age=30 * 86400)
            return r
        if not hmac.compare_digest(req.cookies.get("ultra_token", "").encode(), config.TOKEN.encode()):
            return JSONResponse({"detail": "Abre el panel con ?token=TU_CLAVE"}, 401)
    if req.method not in ("GET", "HEAD") and req.headers.get("x-ultra") != "1":  # frena peticiones de otras webs
        return JSONResponse({"detail": "Petición no permitida"}, 403)
    return await seguir(req)


def _error(codigo):
    async def f(_, e):
        return JSONResponse({"detail": str(e)}, codigo)
    return f


app.add_exception_handler(proyectos.NoExiste, _error(404))
app.add_exception_handler(proyectos.Ocupado, _error(409))
for _c in (clips.ErrorClip, eleven.ErrorEleven, ia.ErrorIA, imagenes.SinRed, mover.ErrorMover, pack.ErrorPack, profundidad.ErrorFoto, voz.ErrorVoz, ff.ErrorFF, ValueError):
    app.add_exception_handler(_c, _error(400))


async def recibir(req, sufijo):
    """Guarda el cuerpo en disco por trozos: un clip grande nunca se carga en RAM."""
    fd, ruta = tempfile.mkstemp(suffix=sufijo, dir=config.TMP)
    total = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for t in req.stream():
                total += len(t)
                if total > MAX_SUBIDA:
                    raise ValueError("El archivo supera 1,5 GB")
                f.write(t)
        if not total:
            raise ValueError("El archivo está vacío")
        return Path(ruta)
    except BaseException:
        Path(ruta).unlink(missing_ok=True)
        raise


def archivo_en(carpeta, nombre):
    raiz = Path(carpeta).resolve()
    r = (raiz / nombre).resolve()
    if raiz not in r.parents or not r.is_file():
        raise HTTPException(404, "Archivo no encontrado")
    return r


@app.get("/", response_class=HTMLResponse)
def inicio():
    return HTMLResponse((Path(__file__).parent / "web" / "index.html").read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "Content-Security-Policy":
                                 "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' "
                                 "'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"})


@app.get("/3d/{nombre}")
def motor_3d(nombre: str):
    return FileResponse(archivo_en(Path(__file__).parent / "web" / "3d", nombre), headers={"Cache-Control": "no-cache"})


# --- sistema ---
_filtros = None


def _herramientas():
    global _filtros
    if _filtros is None:
        try:
            ej = ff.Ejecutor()
            v = ej.correr([config.FFMPEG, "-version"])[0].decode().split()[2]
            f = ej.correr([config.FFMPEG, "-hide_banner", "-filters"])[0].decode()
            c = ej.correr([config.FFMPEG, "-hide_banner", "-encoders"])[0].decode()
            falta = [x for x in ("perspective", "xfade", "ass", "sidechaincompress", "loudnorm", "blackdetect")
                     if f" {x} " not in f] + ([] if "libx264" in c else ["libx264"])
            _filtros = {"ffmpeg": v, "faltan": falta}
        except (OSError, ff.ErrorFF):
            return {"ffmpeg": None, "faltan": ["ffmpeg"]}
    return _filtros


@app.get("/api/estado")
def estado():
    mem = {}
    try:
        for l in Path("/proc/meminfo").read_text().splitlines():
            k, v = l.split(":")
            mem[k] = int(v.split()[0]) // 1024
    except (OSError, ValueError):
        pass
    d = shutil.disk_usage(config.HOME)
    return {"version": __version__, **_herramientas(), "ram_mb": mem.get("MemTotal"),
            "ram_libre_mb": mem.get("MemAvailable"), "disco_libre_gb": round(d.free / 1e9, 1),
            "disco_total_gb": round(d.total / 1e9, 1), "nucleos": os.cpu_count(), "datos": str(config.HOME),
            "tareas_max": config.MAX_TAREAS, "voces": voz.proveedores(db.ajustes()),
            "ia": ia.conectada(), "mover": mover.conectada(), "clips": {"conectada": clips.conectada(), "nombre": clips.nombre(), "resoluciones": list(clips.precios()), "gastado_mes": clips.gastado_mes(),
                                            "tope": clips.tope()}, "voz_motivo": voz.motivo_robotica(), "puente_chatgpt": "manual"}


@app.get("/api/ajustes")
def ver_ajustes():
    return db.ajustes()


def _limpiar_opciones(d, extra=()):
    """Valida ajustes u opciones de producción; ignora lo desconocido."""
    r = {}
    for k, v in d.items():
        if k == "calidad" and v in config.CALIDADES:
            r[k] = v
        elif k == "fps" and v in (24, 25, 30):
            r[k] = v
        elif k == "formatos" and isinstance(v, list) and v and all(x in config.FORMATOS for x in v):
            r[k] = v
        elif k == "duracion" and isinstance(v, int) and 10 <= v <= 600:
            r[k] = v
        elif k == "voz_proveedor" and v in ("auto", "kokoro", "piper", "espeak", "edge", "elevenlabs", "ninguna"):
            r[k] = v
        elif k == "voz_nombre" and isinstance(v, str) and len(v) < 80:
            r[k] = v
        elif k == "voz_velocidad" and isinstance(v, (int, float)) and 0.6 <= v <= 1.6:
            r[k] = float(v)
        elif k in ("permitir_voz_online", "borrador") and isinstance(v, bool) and (k in config.AJUSTES or k in extra):
            r[k] = v
        elif k == "musica" and k in extra and (v is None or isinstance(v, str)):
            r[k] = v
        elif k == "imagenes" and k in extra and v in (None, "fotos", "ia"):
            r[k] = v
        elif k in config.AJUSTES or k in extra:
            raise ValueError(f"Valor no válido para {k}")
    return r


@app.put("/api/ajustes")
def cambiar_ajustes(d: dict = Body(...)):
    db.guardar_ajustes(_limpiar_opciones(d))
    return db.ajustes()


# --- proyectos ---
@app.get("/api/proyectos")
def listar(archivados: bool = False):
    return db.filas("""SELECT p.*, (SELECT estado FROM producciones x WHERE x.proyecto=p.id ORDER BY creado DESC LIMIT 1)
        estado FROM proyectos p WHERE archivado=? ORDER BY actualizado DESC""", int(archivados))


@app.post("/api/proyectos")
def crear(d: dict = Body(...)):
    return proyectos.crear(str(d.get("tema", "")), d.get("duracion") or db.ajustes()["duracion"])


@app.post("/api/importar")
async def importar_nuevo(req: Request):
    f = await recibir(req, ".zip")
    try:
        return await run_in_threadpool(proyectos.nuevo_desde_zip, f)
    finally:
        f.unlink(missing_ok=True)


@app.post("/api/ejemplo")
def ejemplo():
    return proyectos.nuevo_desde_zip(config.RAIZ / "ejemplos" / "demo_pack.zip")


@app.get("/api/proyectos/{pid}")
def ver(pid: str):
    return proyectos.ficha(pid)


@app.get("/api/proyectos/{pid}/encargo")
def ver_encargo(pid: str, flow: bool = False):
    p = proyectos.obtener(pid)
    return {"texto": pack.encargo(p["tema"], p["duracion"], p["titulo"], flow)}


@app.post("/api/proyectos/{pid}/duplicar")
def duplicar(pid: str):
    return proyectos.duplicar(pid)


@app.post("/api/proyectos/{pid}/archivar")
def archivar(pid: str, d: dict = Body(...)):
    proyectos.archivar(pid, bool(d.get("archivar", True)))
    return proyectos.obtener(pid)


@app.post("/api/proyectos/{pid}/pack")
async def subir_pack(pid: str, req: Request):
    proyectos.obtener(pid)
    f = await recibir(req, ".zip")
    try:
        await run_in_threadpool(proyectos.importar_zip, pid, f)
    finally:
        f.unlink(missing_ok=True)
    return await run_in_threadpool(proyectos.ficha, pid)


@app.post("/api/proyectos/{pid}/pack-texto")
def pegar_pack(pid: str, d: dict = Body(...)):
    proyectos.obtener(pid)
    proyectos.importar_json(pid, str(d.get("texto", "")))
    return proyectos.ficha(pid)


@app.post("/api/proyectos/{pid}/assets")
async def subir_asset(pid: str, req: Request, nombre: str, escena: str = "", campo: str = "asset"):
    proyectos.obtener(pid)
    if campo not in ("asset", "asset_vertical", "asset_horizontal", "foreground", "narration_audio"):
        raise ValueError("Campo no válido")
    f = await recibir(req, Path(pack.nombre_seguro(nombre)).suffix.lower())
    try:
        await run_in_threadpool(ff.verificar, f)
        n = await run_in_threadpool(proyectos.guardar_asset, pid, f, nombre, escena or None, campo)
    finally:
        f.unlink(missing_ok=True)
    return {"archivo": n}


@app.post("/api/proyectos/{pid}/escenas/{escena}/foto")
def otra_foto(pid: str, escena: str, fuente: str = "fotos"):
    """Consigue una imagen distinta para una escena: foto libre o IA."""
    proyectos.obtener(pid)
    proyectos.libre(pid)
    base = proyectos.carpeta(pid) / "pack"
    p = pack.cargar(base)
    e = next((x for x in p["escenas"] if x["id"] == escena), None)
    if not e:
        raise proyectos.NoExiste("La escena no existe")
    if fuente == "ia":
        n = ia.crear(base, e, p["edicion"], list(config.FORMATOS), "hd", ff.Ejecutor())
        proyectos.tocar(pid)
        return {"archivos": n, "autor": "IA"}
    f = imagenes.conseguir(base, e, p["proyecto"], ff.Ejecutor())
    if not f:
        raise ValueError("No hay más fotos libres para esta escena. Sube una tuya.")
    proyectos.tocar(pid)
    return f


@app.get("/api/proyectos/{pid}/assets/{nombre:path}")
def ver_asset(pid: str, nombre: str):
    return FileResponse(archivo_en(proyectos.carpeta(pid) / "pack" / "assets", nombre))


@app.post("/api/proyectos/{pid}/3d/plan")
def plan_3d(pid: str, d: dict = Body(...)):
    """Clips 3D por dibujar: los que faltan o, si se indica, los de una escena concreta."""
    op = _limpiar_opciones({k: d[k] for k in ("calidad", "formatos") if k in d})
    tipo = d.get("tipo") or None
    if tipo and tipo not in tresd.MUNDOS:
        raise ValueError("Ese mundo 3D no existe")
    a = {**db.ajustes(), **op}
    return tresd.plan(pid, a["calidad"], a["formatos"], ff.Ejecutor(), d.get("escena") or None, tipo, d.get("excluir") or ())


@app.post("/api/proyectos/{pid}/3d/fotos")
def plan_fotos(pid: str, d: dict = Body(...)):
    """Fotos por animar: todas las que siguen quietas o, si se indica, la de una escena."""
    a = {**db.ajustes(), **_limpiar_opciones({k: d[k] for k in ("calidad", "formatos") if k in d})}
    return tresd.plan_fotos(pid, a["calidad"], a["formatos"], ff.Ejecutor(), d.get("escena") or None)


@app.get("/api/proyectos/{pid}/3d/foto/{escena}/{lado}/{que}")
def foto_3d(pid: str, escena: str, lado: str, que: str):
    """La foto original de una escena o su mapa de profundidad."""
    proyectos.obtener(pid)
    return FileResponse(tresd.archivo_foto(pid, escena, lado, que, ff.Ejecutor()), headers={"Cache-Control": "no-cache"})


@app.post("/api/proyectos/{pid}/mover")
def mover_fotos(pid: str, d: dict = Body(...)):
    """Crea gratis clips en los que se mueve el sujeto: de una escena o de todas las que tienen foto."""
    proyectos.obtener(pid)
    return mover.iniciar(pid, _limpiar_opciones({"formatos": d.get("formatos")})["formatos"], d.get("escena") or None)


@app.get("/api/proyectos/{pid}/mover")
def estado_mover(pid: str):
    return mover.estado(pid)


@app.post("/api/proyectos/{pid}/mover/detener")
def detener_mover(pid: str):
    mover.detener(pid)
    return {"ok": True}


@app.post("/api/proyectos/{pid}/3d/cuadros")
async def cuadros_3d(pid: str, req: Request, escena: str, lado: str, desde: int, n: int):
    datos = bytearray()
    async for t in req.stream():
        datos += t
        if len(datos) > 60_000_000:
            raise ValueError("Demasiados datos en un solo envío")
    await run_in_threadpool(tresd.anadir, pid, escena, lado, desde, n, bytes(datos))
    return {"recibidos": desde + n}


@app.post("/api/proyectos/{pid}/3d/cerrar")
def cerrar_3d(pid: str, d: dict = Body(...)):
    return {"archivo": tresd.cerrar(pid, str(d.get("escena")), str(d.get("lado")), int(d.get("total") or 0),
                                    int(d.get("fps") or 0), ff.Ejecutor(), bool(d.get("foto")), d.get("tambien") or ())}


@app.post("/api/proyectos/{pid}/3d/quitar")
def quitar_3d(pid: str, d: dict = Body(...)):
    tresd.quitar(pid, str(d.get("escena")))
    return {"ok": True}


def _zip_temporal(escribir, nombre):
    fd, ruta = tempfile.mkstemp(suffix=".zip", dir=config.TMP)
    os.close(fd)
    try:
        escribir(ruta)
    except BaseException:
        os.unlink(ruta)
        raise
    return FileResponse(ruta, filename=nombre, media_type="application/zip",
                        background=BackgroundTask(os.unlink, ruta))


@app.get("/api/proyectos/{pid}/exportar")
def exportar(pid: str):
    p = proyectos.obtener(pid)
    base = proyectos.carpeta(pid) / "pack"
    if not (base / "project.json").is_file():
        raise ValueError("El proyecto aún no tiene paquete creativo")
    return _zip_temporal(lambda r: pack.exportar_zip(base, r), f"pack_{pack.nombre_seguro(p['titulo'])}.zip")


# --- producciones ---
@app.post("/api/proyectos/{pid}/producir")
def producir(pid: str, d: dict = Body(default={})):
    op, c = _limpiar_opciones(d, ("borrador", "musica", "imagenes")), d.get("clips")
    if c:
        proyectos.libre(pid)
        op["clips"] = clips.autorizar(proyectos.carpeta(pid) / "pack", c)
    return orq.lanzar(pid, op)


@app.post("/api/producciones/{pid}/reanudar")
def reanudar(pid: str):
    """Sigue con las mismas opciones: también con el gasto en clips que ya se autorizó, sin ampliarlo."""
    p = db.produccion(pid)
    if not p:
        raise proyectos.NoExiste("La producción no existe")
    return orq.lanzar(p["proyecto"], p["opciones"])


@app.get("/api/proyectos/{pid}/clips")
def presupuesto_clips(pid: str, formatos: str, resolucion: str = "720p"):
    """Lo que costarían los clips con IA. No gasta nada."""
    proyectos.obtener(pid)
    f = [x for x in config.FORMATOS if x in formatos.split(",")]
    if not f or resolucion not in clips.precios():
        raise ValueError("Elige al menos un formato")
    return clips.presupuesto(proyectos.carpeta(pid) / "pack", f, resolucion)


@app.post("/api/proyectos/{pid}/escenas/{escena}/clip")
def crear_clip(pid: str, escena: str, d: dict = Body(...)):
    """Crea (y cobra) el clip de una sola escena, con el precio que el usuario acaba de aprobar."""
    proyectos.obtener(pid)
    proyectos.libre(pid)
    base = proyectos.carpeta(pid) / "pack"
    n, fallos = clips.crear(pid, base, clips.autorizar(base, {**d, "escenas": [escena]}), ff.Ejecutor())
    proyectos.tocar(pid)
    if fallos:
        raise clips.ErrorClip("No se creó el clip: " + fallos[0][1])
    return {"clips": n}


@app.post("/api/producciones/{pid}/detener")
def detener(pid: str):
    p = orq.detener(pid)
    if not p:
        raise proyectos.NoExiste("La producción no existe")
    return p


@app.get("/api/producciones")
def listar_producciones(limite: int = 60):
    ids = db.filas("SELECT x.id, p.titulo FROM producciones x JOIN proyectos p ON p.id=x.proyecto "
                   "ORDER BY x.en_cola DESC, x.creado DESC LIMIT ?", max(1, min(500, limite)))
    return [{**db.produccion(x["id"]), "titulo": x["titulo"]} for x in ids]


@app.get("/api/producciones/{pid}")
def ver_produccion(pid: str):
    p = db.produccion(pid)
    if not p:
        raise proyectos.NoExiste("La producción no existe")
    p["titulo"] = proyectos.obtener(p["proyecto"])["titulo"]
    p["eventos"] = db.filas("SELECT t,nivel,texto FROM eventos WHERE produccion=? ORDER BY n DESC LIMIT 80", pid)
    return p


def _destino(pid):
    p = db.produccion(pid)
    if not p:
        raise proyectos.NoExiste("La producción no existe")
    return proyectos.carpeta(p["proyecto"]) / "exportaciones" / pid


@app.get("/api/producciones/{pid}/archivo/{nombre}")
def archivo(pid: str, nombre: str, descargar: bool = False):
    r = archivo_en(_destino(pid), nombre)
    return FileResponse(r, filename=r.name if descargar else None)


@app.get("/api/producciones/{pid}/devolucion")
def devolucion(pid: str):
    """ZIP ligero para ChatGPT: informe, subtítulos y láminas de fotogramas (sin los vídeos)."""
    d = _destino(pid)
    fs = [f for f in sorted(d.glob("*")) if f.suffix in (".md", ".json", ".srt", ".jpg", ".txt")] if d.is_dir() else []
    if not fs:
        raise ValueError("Esta producción aún no tiene informe")

    def escribir(r):
        with zipfile.ZipFile(r, "w", zipfile.ZIP_DEFLATED) as z:
            for f in fs:
                z.write(f, f.name)
    return _zip_temporal(escribir, f"revision_{pid}.zip")


# --- biblioteca ---
@app.get("/api/biblioteca")
def biblioteca():
    def tipo(f):
        e = f.suffix.lower()
        return "imagen" if e in config.IMAGENES else "clip" if e in config.CLIPS else "audio"
    return [{"nombre": f.name, "tipo": tipo(f), "mb": round(f.stat().st_size / 1e6, 2)}
            for f in sorted(config.BIBLIOTECA.iterdir()) if f.is_file()]


@app.post("/api/biblioteca")
async def subir_biblioteca(req: Request, nombre: str):
    ext = Path(pack.nombre_seguro(nombre)).suffix.lower()
    if ext not in config.IMAGENES | config.CLIPS | config.AUDIOS:
        raise ValueError("Tipo de archivo no admitido")
    f = await recibir(req, ext)
    try:
        await run_in_threadpool(ff.verificar, f)
        n = proyectos.nombre_libre(config.BIBLIOTECA, nombre)
        shutil.move(f, config.BIBLIOTECA / n)
    finally:
        f.unlink(missing_ok=True)
    return {"nombre": n}


@app.get("/api/biblioteca/{nombre}")
def ver_biblioteca(nombre: str):
    return FileResponse(archivo_en(config.BIBLIOTECA, nombre))


@app.post("/api/biblioteca/{nombre}/usar")
def usar_biblioteca(nombre: str, d: dict = Body(...)):
    o = archivo_en(config.BIBLIOTECA, nombre)
    pid = str(d.get("proyecto", ""))
    proyectos.obtener(pid)
    copia = config.TMP / f"copia_{os.urandom(4).hex()}{o.suffix}"
    shutil.copyfile(o, copia)
    try:
        return {"archivo": proyectos.guardar_asset(pid, copia, nombre, str(d.get("escena") or "") or None)}
    finally:
        copia.unlink(missing_ok=True)


def main():
    import uvicorn
    uvicorn.run(app, host=config.HOST, port=config.PUERTO, log_level="warning", timeout_graceful_shutdown=3)
