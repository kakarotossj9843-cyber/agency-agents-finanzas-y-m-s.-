"""Subida con la API oficial de YouTube. Siempre en privado y con confirmación expresa."""
import base64
import hashlib
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from . import config, db
from .red import ErrorRed, pedir, pedir_json
from .registro import log

AMBITO = "https://www.googleapis.com/auth/youtube.upload"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SUBIDA = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"


def _archivo():
    return config.datos() / "youtube_token.json"


def conectado():
    return _archivo().exists()


def _guardar(token):
    fd = os.open(_archivo(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(token, f)


def _formulario(datos):
    return pedir_json(TOKEN_URL, urlencode(datos).encode(), {"Content-Type": "application/x-www-form-urlencoded"})


def autorizar():
    """Flujo oficial para apps de escritorio: loopback con PKCE. La persona acepta en su navegador."""
    cliente, secreto = config.exigir("YOUTUBE_CLIENT_ID"), config.exigir("YOUTUBE_CLIENT_SECRET")
    verificador, estado, recibido = secrets.token_urlsafe(64), secrets.token_urlsafe(24), {}

    class Retorno(BaseHTTPRequestHandler):
        def do_GET(self):
            q = {c: v[0] for c, v in parse_qs(urlsplit(self.path).query).items()}
            if secrets.compare_digest(q.get("state", "").encode(), estado.encode()):
                recibido.update(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo. Vuelve a Termux.".encode())

        def log_message(self, *a):
            pass

    with HTTPServer(("127.0.0.1", 0), Retorno) as servidor:
        servidor.timeout = 5
        retorno = f"http://127.0.0.1:{servidor.server_port}"
        reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": cliente, "redirect_uri": retorno, "response_type": "code", "scope": AMBITO, "state": estado,
            "code_challenge": reto, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})
        print("Abre este enlace en el navegador del teléfono y acepta:\n\n" + url + "\n")
        webbrowser.open(url)
        limite = time.time() + 300
        while not recibido and time.time() < limite:
            servidor.handle_request()
    if "code" not in recibido:
        raise RuntimeError("No se completó la autorización: " + recibido.get("error", "se agotó el tiempo"))
    token = _formulario({"client_id": cliente, "client_secret": secreto, "code": recibido["code"],
                         "code_verifier": verificador, "grant_type": "authorization_code", "redirect_uri": retorno})
    if "refresh_token" not in token:
        raise RuntimeError("Google no devolvió un permiso permanente; vuelve a autorizar")
    _guardar({"refresh_token": token["refresh_token"]})


def _acceso():
    if not conectado():
        raise config.ErrorConfig("Primero conecta tu canal: python -m app.main youtube-conectar")
    try:
        return _formulario({"client_id": config.exigir("YOUTUBE_CLIENT_ID"),
                            "client_secret": config.exigir("YOUTUBE_CLIENT_SECRET"),
                            "refresh_token": json.loads(_archivo().read_text())["refresh_token"],
                            "grant_type": "refresh_token"})["access_token"]
    except ErrorRed as e:
        if e.codigo in (400, 401):
            raise RuntimeError("El permiso de YouTube caducó: ejecuta youtube-conectar otra vez") from None
        raise


def subir(pub_id):
    """La llamada equivale a la confirmación de la persona para este vídeo concreto."""
    if config.get("PERMITIR_SUBIDAS") != "1":
        raise config.ErrorConfig("Las subidas están apagadas. Para permitirlas pon PERMITIR_SUBIDAS=1 en .env")
    pub = db.fila("""SELECT p.*, z.titulo, z.carpeta FROM publicaciones p JOIN piezas z ON z.id=p.pieza_id
                     WHERE p.id=? AND p.plataforma='youtube' AND p.estado='lista' AND z.estado='aprobada'""", pub_id)
    if not pub:
        raise ValueError("Esa publicación no es de YouTube o no está aprobada")
    carpeta = config.salida() / pub["carpeta"]
    video = (carpeta / "video.mp4").read_bytes()
    texto = (carpeta / "texto_youtube.txt").read_text(encoding="utf-8")
    acceso = _acceso()
    # Reserva atómica: dos pulsaciones no suben el vídeo dos veces.
    if not db.ejecutar("UPDATE publicaciones SET estado='subiendo', actualizado=? WHERE id=? AND estado='lista'",
                       config.marca(), pub_id)[1]:
        raise ValueError("Esa publicación ya se está subiendo")
    try:
        _, cab = pedir(SUBIDA, {
            "snippet": {"title": pub["titulo"].translate({60: None, 62: None})[:100],
                        "description": texto.translate({60: None, 62: None})[:4900],
                        "categoryId": "26", "defaultLanguage": "es"},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
        }, {"Authorization": f"Bearer {acceso}", "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(len(video))})
        destino = cab["Location"]
        if not destino:
            raise RuntimeError("YouTube no devolvió la dirección de subida")
    except Exception:
        # Aún no se ha enviado el vídeo: es seguro volver a la cola.
        db.ejecutar("UPDATE publicaciones SET estado='lista' WHERE id=?", pub_id)
        raise
    try:
        r = pedir_json(destino, video, {"Authorization": f"Bearer {acceso}", "Content-Type": "video/mp4"},
                       "PUT", espera=900, intentos=1)
        url = f"https://youtu.be/{r['id']}"
    except Exception as e:
        if isinstance(e, ErrorRed) and e.codigo and e.codigo < 500:
            db.ejecutar("UPDATE publicaciones SET estado='lista' WHERE id=?", pub_id)
            raise
        log.error("Subida %s sin confirmar: %s", pub_id, e)
        raise RuntimeError("No sé si la subida terminó. Mira YouTube Studio antes de reintentar; si no está, "
                           "usa «Volver a la cola»") from None
    db.ejecutar("UPDATE publicaciones SET estado='subida_privada', url=?, actualizado=? WHERE id=?",
                url, config.marca(), pub_id)
    return url


def devolver_a_cola(pub_id):
    if not db.ejecutar("UPDATE publicaciones SET estado='lista' WHERE id=? AND estado='subiendo'", pub_id)[1]:
        raise ValueError("Esa publicación no está a medio subir")
