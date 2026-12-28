"""Mueve al sujeto de una foto con IA en Spaces públicos de Hugging Face, gratis: LTX-2.5 y, si falla, Wan 2.2.

Solo se usa si el usuario conecta su cuenta (conectar_huggingface.sh) y lo pide. Una cuenta gratuita tiene unos cinco
minutos de cálculo al día y, al agotarlos, da error: nunca cobra. Sale del dispositivo la foto recortada y su descripción.
"""
import http.client
import json
import os
import threading
import urllib.error
import urllib.request
import uuid

from . import clips, config, db, ff, pack, proyectos, render, tresd

CUENTA = "https://huggingface.co/api/whoami-v2"
MEDIDAS = {"9:16": (576, 1024), "16:9": (1024, 576)}
MAXIMO = 5.0  # segundos por clip; en escenas más largas el montaje lo ralentiza
NEGATIVO = ("blurry, low quality, jpeg artifacts, static, still picture, subtitles, text, watermark, deformed, disfigured, "
            "extra limbs, fused fingers, scene cut")


def _ltx(foto, prompt, w, h, segundos, semilla):
    return [prompt, foto, h, w, segundos, semilla, "conv", False, False, False]


def _wan(foto, prompt, w, h, segundos, semilla):
    return [foto, prompt, 4, NEGATIVO, segundos, 1, 1, semilla, False, None]


SERVICIOS = [("https://upsampler-ltx-2-5.hf.space/gradio_api/", _ltx),
             ("https://upsampler-wan-2-2-14b-image-to-video.hf.space/gradio_api/", _wan)]
_tareas, _cerrojo, _uno = {}, threading.Lock(), threading.Lock()


class ErrorMover(Exception):
    """`parar`: es la cuenta la que falla, así que no sirve probar otro servicio ni otra escena."""

    def __init__(self, texto, parar=False):
        super().__init__(texto)
        self.parar = parar


def conectada():
    return bool(config.HF_TOKEN)


def _abrir(url, cuerpo=None, tipo="application/json", espera=60):
    req = urllib.request.Request(url, data=cuerpo, headers={
        "User-Agent": "CreadorVideosUltra/0.9", **({"Authorization": f"Bearer {config.HF_TOKEN}"} if config.HF_TOKEN else {}),
        **({"Content-Type": tipo} if cuerpo else {})})
    try:
        return urllib.request.urlopen(req, timeout=espera)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ErrorMover("Hugging Face rechaza la clave; ejecuta otra vez conectar_huggingface.sh", True) from None
        if e.code == 429:
            raise ErrorMover("Hugging Face pide esperar antes de seguir; prueba más tarde", True) from None
        raise ErrorMover(f"el servicio gratuito no está disponible ahora ({e.code}); prueba más tarde") from None
    except (OSError, http.client.HTTPException) as e:
        raise ErrorMover(f"no hay conexión con Hugging Face ({e})") from None


def verificar():
    """Comprueba la clave sin gastar cuota."""
    _abrir(CUENTA).close()


def _subir(url, foto):
    b = uuid.uuid4().hex
    cuerpo = (f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="foto.jpg"\r\n'
              "Content-Type: image/jpeg\r\n\r\n").encode() + foto.read_bytes() + f"\r\n--{b}--\r\n".encode()
    with _abrir(url + "upload", cuerpo, f"multipart/form-data; boundary={b}") as r:
        return json.loads(r.read(100_000))[0]


def _fallo(datos):
    try:
        d = json.loads(datos)
    except ValueError:
        d = datos
    t = str((d.get("error") or d.get("message") or "") if isinstance(d, dict) else d or "")[:250]
    if "quota" in t.lower():
        return ErrorMover("se agotó tu cálculo gratuito de hoy en Hugging Face; vuelve 24 horas después del primer clip. "
                          "Lo ya creado se conserva", True)
    return ErrorMover(f"el servicio gratuito no pudo crear el clip ({t})" if t else
                      "el servicio gratuito no pudo crear el clip y no explica por qué; quizá agotaste el cálculo de hoy")


def _generar(foto, prompt, medidas, segundos, semilla, ej):
    """Devuelve los bytes del MP4 creado por el primer servicio que funcione."""
    for n, (url, datos) in enumerate(SERVICIOS, 1):
        try:
            return _pedir(url, datos, foto, prompt, medidas, segundos, semilla, ej)
        except ErrorMover as x:
            if x.parar or n == len(SERVICIOS):
                raise


def _pedir(url, datos, foto, prompt, medidas, segundos, semilla, ej):
    try:
        imagen = {"path": _subir(url, foto), "meta": {"_type": "gradio.FileData"}}
        cuerpo = {"data": datos(imagen, prompt, *medidas, segundos, semilla)}
        with _abrir(url + "call/generate_video", json.dumps(cuerpo).encode()) as r:
            evento = json.loads(r.read(100_000))["event_id"]
        tipo = ""
        with _abrir(f"{url}call/generate_video/{evento}", espera=180) as r:  # manda un latido cada pocos segundos
            for linea in r:
                ej.comprobar()
                clave, _, valor = linea.decode("utf-8", "replace").strip().partition(": ")
                if clave == "event":
                    tipo = valor
                elif clave == "data" and tipo == "error":
                    raise _fallo(valor)
                elif clave == "data" and tipo == "complete":
                    v = json.loads(valor)[0]
                    ruta = (v.get("video") or v)["path"]
                    break
            else:
                raise ErrorMover("se cortó la conexión mientras se creaba el clip")
        with _abrir(url + "file=" + urllib.request.quote(ruta), espera=120) as r:
            return r.read(100_000_000)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise ErrorMover("el servicio gratuito cambió y ya no responde como se esperaba; actualiza el programa") from None
    except (OSError, http.client.HTTPException) as e:
        raise ErrorMover(f"se cortó la conexión con Hugging Face ({e})") from None


def _movida(e, lado):
    return "_mov" in str(e.get(f"asset_{lado}"))


def pendientes(base, p, formatos, escena=None):
    """[(escena, foto original, formato del clip, lados que cubre)]. Con `escena` se rehace aunque ya se mueva."""
    r = []
    for e in p["escenas"]:
        if escena and e["id"] != escena:
            continue
        grupos = {}
        for f in formatos:
            lado = config.FORMATOS[f][0]
            foto = tresd.foto_de(base, e, f)[0]
            if foto and (escena or not _movida(e, lado)):
                grupos.setdefault((foto, tresd.formato_foto(foto, f)), []).append(lado)
        r += [(e, foto, f, lados) for (foto, f), lados in grupos.items()]
    return r


def _crear(base, p, e, foto, formato, lados, fps, ej):
    w, h = MEDIDAS[formato]
    (fx, fy), _ = render._foco(e["editing"])
    k = 1
    while any((base / "assets").glob(f"{e['id']}_mov{k}_*")):
        k += 1
    nombre = f"{e['id']}_mov{k}_{lados[0]}.mp4"
    jpg, crudo, final = (config.TMP / f"{uuid.uuid4().hex}{x}" for x in (".jpg", ".mp4", ".mp4"))
    try:
        ej.ffmpeg(["-i", foto, "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
                   f"crop={w}:{h}:(iw-{w})*{fx}:(ih-{h})*{fy}", "-frames:v", 1, "-q:v", 2, jpg], [jpg])
        crudo.write_bytes(_generar(jpg, clips.prompt_de(e, p["edicion"]), (w, h), min(MAXIMO, clips.segundos(e)), 1000 + k, ej))
        ff.verificar(crudo)
        filtro = f"scale={w}:{h}"
        if ff.sondear(crudo)["video"]["fps"] < 20:  # Wan entrega 16 por segundo: se calculan los intermedios
            filtro += f",minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1"
        ej.ffmpeg(["-i", crudo, "-an", "-vf", filtro, "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, "-pix_fmt", "yuv420p", final], [final])
        os.replace(final, base / "assets" / nombre)
    except ff.ErrorFF:
        raise ErrorMover("el clip recibido está dañado") from None
    finally:
        for x in (jpg, crudo, final):
            x.unlink(missing_ok=True)
    tresd.colocar(base, e["id"], nombre, lados)


def _trabajar(pid, est, trabajos, p, fps, ej):
    base, seguidos = proyectos.carpeta(pid) / "pack", 0
    try:
        with _uno:
            for i, t in enumerate(trabajos, 1):
                ej.comprobar()
                est.update(actual=i, escena=t[0]["id"])
                try:
                    _crear(base, p, *t, fps, ej)
                    est["hechos"] += 1
                    seguidos = 0
                except ErrorMover as x:
                    est["error"] = f"Escena {t[0]['id']}: {x}"
                    seguidos += 1
                    if x.parar or seguidos == 2:
                        break
        proyectos.tocar(pid)
    except ff.Cancelado:
        est["error"] = "Detenido. Los clips terminados se conservan."
    except Exception as x:  # noqa: BLE001 - el panel debe enterarse de cualquier fallo
        est["error"] = f"Fallo inesperado: {x}"[:300]
    finally:
        est["activo"] = False


def iniciar(pid, formatos, escena=None):
    """Crea los clips en segundo plano, de uno en uno; `estado` cuenta cómo va."""
    if not conectada():
        raise ErrorMover("Falta conectar Hugging Face: ejecuta conectar_huggingface.sh", True)
    proyectos.libre(pid)
    base = proyectos.carpeta(pid) / "pack"
    p = pack.cargar(base)
    trabajos = pendientes(base, p, [f for f in config.FORMATOS if f in formatos], escena)
    if not trabajos:
        raise ValueError("No hay ninguna foto que mover. Sube o busca una primero.")
    with _cerrojo:
        if estado(pid)["activo"]:
            raise proyectos.Ocupado("Ya se están creando clips de este proyecto")
        ej = ff.Ejecutor()
        est = {"activo": True, "total": len(trabajos), "actual": 1, "hechos": 0, "escena": trabajos[0][0]["id"], "error": None}
        _tareas[pid] = (est, ej)
    threading.Thread(target=_trabajar, args=(pid, est, trabajos, p, int(db.ajustes()["fps"]), ej), daemon=True).start()
    return est


def estado(pid):
    return _tareas[pid][0] if pid in _tareas else {"activo": False}


def detener(pid):
    if pid in _tareas:
        _tareas[pid][1].cancelar()
