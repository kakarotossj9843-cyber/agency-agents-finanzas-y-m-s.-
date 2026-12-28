"""Clips gratuitos de Hugging Face contra un servidor local con la forma de la API de Gradio."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ultra import config, imagenes, mover, pack


@pytest.fixture
def espacio(monkeypatch, medios):
    est = {"pedidos": [], "error": None}

    class M(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _r(self, b):
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            assert self.headers["Authorization"] == "Bearer hf_prueba"
            if "/file=" in self.path:
                return self._r((medios / "clip.mp4").read_bytes())
            if est["error"] is not None:
                return self._r(f"event: error\ndata: {est['error']}\n\n".encode())
            self._r(b'event: heartbeat\ndata: null\n\nevent: complete\ndata: [{"video": {"path": "/tmp/a b.mp4"}}, 7]\n\n')

        def do_POST(self):
            b = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.endswith("/upload"):
                assert b"\xff\xd8\xff" in b
                return self._r(b'["/tmp/foto.jpg"]')
            est["pedidos"].append(json.loads(b)["data"])
            self._r(b'{"event_id": "e1"}')

    s = HTTPServer(("127.0.0.1", 0), M)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    vivo = f"http://127.0.0.1:{s.server_port}/gradio_api/"
    # el primer servicio está caído: tiene que usar el segundo
    monkeypatch.setattr(mover, "SERVICIOS", [("http://127.0.0.1:9/", mover._ltx), (vivo, mover._wan)])
    monkeypatch.setattr(config, "HF_TOKEN", "hf_prueba")
    yield est
    s.shutdown()


@pytest.fixture
def proyecto(cliente, medios):
    pid = cliente.post("/api/proyectos", json={"tema": "Pato"}).json()["id"]
    cliente.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps({"project": {"title": "Pato"}, "scenes": [
        {"id": f"s{i}", "duration": 4, "video_prompt": "A duck swims"} for i in (1, 2, 3)]})})
    base = config.PROYECTOS / pid / "pack"
    (base / "assets").mkdir(exist_ok=True)
    (base / "assets" / "pato.jpg").write_bytes((medios / "ancha.jpg").read_bytes())
    for i in (1, 2, 3):
        pack.fijar(base, f"s{i}", {"asset": "assets/pato.jpg"})
    return pid


def _mover(c, pid, **d):
    r = c.post(f"/api/proyectos/{pid}/mover", json={"formatos": ["9:16"], **d})
    assert r.status_code == 200, r.text
    for _ in range(300):
        e = c.get(f"/api/proyectos/{pid}/mover").json()
        if not e["activo"]:
            return e
        time.sleep(0.1)
    raise AssertionError("no termina")


def test_mueve_la_foto_y_se_puede_deshacer(cliente, espacio, proyecto):
    c, pid = cliente, proyecto
    assert _mover(c, pid, escena="s1")["hechos"] == 1
    foto, prompt, *_, segundos, _, _, _, _, _ = espacio["pedidos"][0]
    assert foto["path"] == "/tmp/foto.jpg" and prompt.startswith("A duck swims") and segundos == 4
    e = c.get(f"/api/proyectos/{pid}").json()["escenas"][0]
    assert e["archivos"]["asset_vertical"] == "s1_mov1_vertical.mp4" and e["foto"]["vertical"] == "animada"
    base = config.PROYECTOS / pid / "pack"
    assert "fotos animadas con inteligencia artificial" in imagenes.texto_creditos(base, pack.cargar(base)["escenas"])
    assert _mover(c, pid)["hechos"] == 2  # «todas» no repite la que ya se mueve
    c.post(f"/api/proyectos/{pid}/3d/quitar", json={"escena": "s1"})
    assert c.get(f"/api/proyectos/{pid}").json()["escenas"][0]["archivos"]["asset_vertical"] == "pato.jpg"


def test_cuota_agotada_para_y_lo_explica(cliente, espacio, proyecto):
    espacio["error"] = json.dumps({"error": "You have exceeded your free ZeroGPU quota (46s requested vs. 3s left)."})
    e = _mover(cliente, proyecto)
    assert e["hechos"] == 0 and len(espacio["pedidos"]) == 1 and "se agotó tu cálculo gratuito" in e["error"]
    espacio["error"] = "null"  # así responden los servicios que ocultan el motivo
    assert "no explica por qué" in _mover(cliente, proyecto)["error"]


def test_sin_cuenta_no_envia_nada(cliente, proyecto):
    r = cliente.post(f"/api/proyectos/{proyecto}/mover", json={"formatos": ["9:16"]})
    assert r.status_code == 400 and "conectar_huggingface.sh" in r.json()["detail"]
