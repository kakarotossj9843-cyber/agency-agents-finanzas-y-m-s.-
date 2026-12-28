"""Clips de vídeo con IA de Google (Gemini Omni Flash). GASTA dinero de la cuenta del usuario.

Nunca se usa solo: cada gasto lleva una autorización con su máximo, hay un tope mensual y todo queda apuntado en la tabla
`gastos`. Una petición sin respuesta clara cuenta como gastada y no se repite. Sale del dispositivo la descripción
visual de las escenas elegidas.
"""
import base64
import http.client
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import config, db, ff, ia, pack

API = "https://generativelanguage.googleapis.com/v1beta/"
MODELO = "gemini-omni-1.2-flash"
PRECIO = {"720p": 0.07, "1080p": 0.105}  # dólares por segundo; 1080p es el mismo clip ampliado por Google
MEJORES = 4
PAUSA = 5
CAMARA = {
    "static": "locked-off camera", "zoom_in": "slow push in", "zoom_out": "slow pull back", "pan_left": "slow pan left",
    "pan_right": "slow pan right", "pan_up": "slow tilt up", "pan_down": "slow tilt down",
    "ken_burns": "gentle drifting camera"}
_uno = threading.Lock()


class ErrorClip(Exception):
    """`parar`: no tiene sentido seguir con más escenas. `cobro`: puede que Google lo haya cobrado."""

    def __init__(self, texto, parar=False, cobro=False):
        super().__init__(texto)
        self.parar, self.cobro = parar, cobro


def conectada():
    return bool(config.GEMINI_CLAVE)


def _pedir(ruta, cuerpo=None, espera=60, maximo=50_000_000):
    req = urllib.request.Request(API + ruta, data=json.dumps(cuerpo).encode() if cuerpo else None, headers={
        "x-goog-api-key": config.GEMINI_CLAVE, "Content-Type": "application/json", "User-Agent": "CreadorVideosUltra/0.6"})
    try:
        with urllib.request.urlopen(req, timeout=espera) as r:
            return r.read(maximo)
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read(100_000))
            err = pack._dicc(pack._dicc(d[0] if isinstance(d, list) else d).get("error"))
        except (ValueError, IndexError, OSError):
            err = {}
        t = str(err.get("message", ""))[:250]
        if e.code in (401, 403) or "API key" in t:
            raise ErrorClip(f"Google rechaza la clave o tu cuenta no tiene el pago activado ({e.code}: {t})", True) from None
        if e.code == 429:
            raise ErrorClip(f"Google no acepta más peticiones: revisa el saldo y el límite de tu cuenta ({t})", True) from None
        raise ErrorClip(f"Google respondió con un error ({e.code}: {t})", e.code == 404, e.code >= 500) from None
    except urllib.error.URLError as e:  # no llegó a enviarse
        raise ErrorClip(f"no hay conexión con Google ({e.reason})") from None
    except (OSError, http.client.HTTPException) as e:
        raise ErrorClip(f"se cortó la conexión con Google ({e})", False, True) from None


def verificar():
    """Comprueba la clave y el acceso al modelo sin generar nada."""
    _pedir("models/" + MODELO)


# --- cuentas ---
def segundos(e):
    """Duración del clip. Si la voz alarga la escena, el montaje ralentiza un poco el clip."""
    return min(10, max(3, math.ceil(max(e["duration"], len(e["narration"].split()) / 2.3))))


def precio(escenas, formatos, resolucion):
    return round(sum(segundos(e) for e in escenas) * len(formatos) * PRECIO[resolucion], 2)


def gastado_mes():
    t = time.localtime()
    return round(db.fila("SELECT COALESCE(SUM(usd),0) AS x FROM gastos WHERE creado>=?",
                         time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1)))["x"], 3)


def gastado(autorizacion):
    return round(db.fila("SELECT COALESCE(SUM(usd),0) AS x FROM gastos WHERE autorizacion=?", autorizacion)["x"], 3)


def candidatas(base, p, formatos):
    """Escenas sin clip propio: todas, y las que más lo aprovechan (las que marca el paquete o, si no, un reparto)."""
    libres = [e for e in p["escenas"] if any(
        (r := pack.visual(base, e, f)) is None or r.suffix.lower() not in config.CLIPS for f in formatos)]
    marcadas = [e for e in libres if e.get("clip") is True]
    if not marcadas and libres:
        n = min(MEJORES, len(libres))
        marcadas = [libres[round(i * (len(libres) - 1) / max(1, n - 1))] for i in range(n)]
    return {"mejores": marcadas[:MEJORES], "todas": libres}


def presupuesto(base, formatos, resolucion):
    p = pack.cargar(base)
    c = candidatas(base, p, formatos)
    return {"opciones": {k: {"escenas": [e["id"] for e in v], "usd": precio(v, formatos, resolucion)} for k, v in c.items()},
            "por_escena": {e["id"]: precio([e], formatos, resolucion) for e in p["escenas"]},
            "gastado_mes": gastado_mes(), "tope": config.GEMINI_TOPE}


def autorizar(base, d):
    """Valida lo que el usuario aprobó: escenas, formatos, resolución y el precio exacto que vio."""
    d = pack._dicc(d)
    ids, formatos, res = d.get("escenas"), d.get("formatos"), d.get("resolucion")
    if not (isinstance(ids, list) and ids and isinstance(formatos, list) and formatos and res in PRECIO
            and all(f in config.FORMATOS for f in formatos)):
        raise ValueError("Petición de clips no válida")
    if not conectada():
        raise ErrorClip("Falta conectar Google: ejecuta conectar_google.sh", True)
    escenas = [e for e in pack.cargar(base)["escenas"] if e["id"] in ids]
    formatos = [f for f in config.FORMATOS if f in formatos]
    usd = precio(escenas, formatos, res)
    if len(escenas) != len(set(ids)) or abs(usd - pack._numero(d.get("usd"), -1)) > 0.001:
        raise ValueError("El precio ha cambiado; vuelve a abrir el proyecto y confírmalo")
    if gastado_mes() + usd > config.GEMINI_TOPE + 1e-6:
        raise ErrorClip(f"Costaría {usd:.2f} $ y superaría tu tope mensual de {config.GEMINI_TOPE:.2f} $ "
                        f"(este mes van {gastado_mes():.2f} $). Para cambiarlo, ejecuta conectar_google.sh", True)
    return {"escenas": [e["id"] for e in escenas], "formatos": formatos, "resolucion": res, "usd": usd,
            "autorizacion": uuid.uuid4().hex}


# --- creación ---
def prompt_de(escena, edicion):
    """Descripción para generar el clip; sirve igual para pegarla en Google Flow."""
    base = pack._texto(escena.get("video_prompt"))
    if not base:
        base = escena["visual_prompt"] or ". ".join(x for x in (escena["on_screen_text"], escena["narration"]) if x)
        base = f"{base.rstrip('. ')}. Natural, realistic motion in the scene, {CAMARA.get(escena['camera'], 'slow push in')}"
    look = pack._texto(edicion.get("look")).lower()
    estilo = ia.ESTILO.get(look, ia.ESTILO["cinematografico"]).replace("film still", "film look").replace("photograph", "footage")
    return (f"{base[:1600].rstrip('. ')}. {estilo}. Single continuous shot, no "
            "scene cuts. No dialogue, no music, no on-screen text, no letters, no logos.")


def _descargar(uri, ej):
    m = re.search(r"files/([\w-]+)", uri)
    if not m:
        raise ErrorClip("Google devolvió una dirección de vídeo desconocida", cobro=True)
    for _ in range(90):
        try:
            est = json.loads(_pedir(f"files/{m[1]}")).get("state")
        except ErrorClip as e:
            if e.parar:
                raise
            est = None
        if est == "ACTIVE":
            return _pedir(f"files/{m[1]}:download?alt=media", espera=180, maximo=300_000_000)
        if est == "FAILED":
            raise ErrorClip("Google no pudo preparar el vídeo", cobro=True)
        if ej.cancelado.wait(PAUSA):
            ej.comprobar()
    raise ErrorClip("el vídeo tarda demasiado en estar listo; vuelve a intentarlo y se descargará sin pagar otra vez", cobro=True)


def _video(d):
    for paso in d.get("steps") or []:
        for c in pack._dicc(paso).get("content") or []:
            if pack._dicc(c).get("type") == "video" and (c.get("data") or c.get("uri")):
                return c
    err = (d.get("errors") or [{}])[0]
    raise ErrorClip(f"Google no devolvió ningún vídeo, quizá por sus filtros ({err.get('message') or d.get('status')})"[:300],
                    cobro=True)


def _crear_uno(pid, base, escena, prompt, formato, aut, ej):
    """Paga y guarda un clip. Si ya se pagó y solo faltó bajarlo, lo descarga sin volver a pagar."""
    lado, res = config.FORMATOS[formato][0], aut["resolucion"]
    s = segundos(escena)
    usd = s * PRECIO[res]
    previo = db.fila("SELECT * FROM gastos WHERE proyecto=? AND escena=? AND lado=? AND estado='creado' AND prompt=? "
                     "AND creado>? ORDER BY n DESC LIMIT 1", pid, escena["id"], lado, prompt, time.time() - 40 * 3600)
    if previo:
        n, video = previo["n"], {"uri": previo["uri"]}
    else:
        if gastado(aut["autorizacion"]) + usd > aut["usd"] + 0.006:
            raise ErrorClip("se alcanzó el gasto que autorizaste; para repetirlo hace falta una autorización nueva")
        if gastado_mes() + usd > config.GEMINI_TOPE + 1e-6:
            raise ErrorClip(f"se alcanzó tu tope mensual de {config.GEMINI_TOPE:.2f} $", True)
        n = db.insertar("INSERT INTO gastos(autorizacion,proyecto,escena,lado,prompt,usd,estado,creado) VALUES(?,?,?,?,?,?,"
                        "'enviado',?)", aut["autorizacion"], pid, escena["id"], lado, prompt, usd, time.time())
        try:
            d = json.loads(_pedir("interactions", {
                "model": MODELO, "input": prompt, "store": False,
                "response_format": {"type": "video", "delivery": "uri", "duration": f"{s}s", "resolution": res,
                                    "aspect_ratio": formato}}, espera=600, maximo=300_000_000))
            video = _video(d)
        except (ErrorClip, ValueError) as e:
            cobro = getattr(e, "cobro", True)
            db.ejecutar("UPDATE gastos SET estado=?, usd=? WHERE n=?", "dudoso" if cobro else "rechazado",
                        usd if cobro else 0, n)
            raise e if isinstance(e, ErrorClip) else ErrorClip("respuesta incomprensible de Google", cobro=True) from None
        if video.get("uri"):
            db.ejecutar("UPDATE gastos SET estado='creado', uri=? WHERE n=?", video["uri"], n)
    datos = base64.b64decode(video["data"]) if video.get("data") else _descargar(video["uri"], ej)
    k = 1
    while any((base / "assets").glob(f"{escena['id']}_clipia{k}_*")):
        k += 1
    nombre = f"{escena['id']}_clipia{k}_{lado}.mp4"
    tmp = config.TMP / f"{uuid.uuid4().hex}.mp4"
    try:
        tmp.write_bytes(datos)
        ff.verificar(tmp)
        os.replace(tmp, base / "assets" / nombre)
    except ff.ErrorFF:
        raise ErrorClip("el vídeo recibido está dañado", cobro=True) from None
    finally:
        tmp.unlink(missing_ok=True)
    pack.asignar_varios(base, escena["id"], {f"asset_{lado}": nombre})
    db.ejecutar("UPDATE gastos SET estado='hecho', archivo=? WHERE n=?", nombre, n)


def crear(pid, base, aut, ej, avisar=lambda n, total: None):
    """Crea los clips autorizados que falten. Devuelve (hechos, [(escena, problema)])."""
    base = Path(base)
    (base / "assets").mkdir(exist_ok=True)
    p = pack.cargar(base)
    trabajos = [(e, f) for e in p["escenas"] if e["id"] in aut["escenas"] for f in aut["formatos"]]
    hechos, fallos, seguidos = 0, [], 0
    if not _uno.acquire(blocking=False):
        raise ErrorClip("ya se están creando otros clips; espera a que terminen", True)
    try:
        for i, (e, f) in enumerate(trabajos, 1):
            lado = config.FORMATOS[f][0]
            listo = db.fila("SELECT archivo FROM gastos WHERE autorizacion=? AND escena=? AND lado=? AND estado='hecho'",
                            aut["autorizacion"], e["id"], lado)
            if listo:
                hechos += 1
                continue
            ej.comprobar()
            avisar(i, len(trabajos))
            try:
                _crear_uno(pid, base, e, prompt_de(e, p["edicion"]), f, aut, ej)
                hechos, seguidos = hechos + 1, 0
            except ErrorClip as x:
                if x.parar:
                    raise
                fallos.append((e["id"], str(x)))
                seguidos += 1
                if seguidos == 2:
                    raise ErrorClip(f"dos clips seguidos han fallado y se detiene para no gastar más: {x}", True) from None
    finally:
        _uno.release()
    return hechos, fallos
