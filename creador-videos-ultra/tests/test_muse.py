"""Clips de pago con Muse, contra un servidor local con la forma de la API de Meta. No gasta nada."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ultra import clips, conectar, config, db, imagenes, pack


@pytest.fixture
def meta(monkeypatch, medios):
    est = {"pedidas": [], "estados": [], "codigo": 200, "clave": "LLM|123456|clave-de-prueba"}

    class M(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _r(self, codigo, d):
            b = d if isinstance(d, bytes) else json.dumps(d).encode()
            self.send_response(codigo)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _ok(self):
            if self.headers["Authorization"] == f"Bearer {est['clave']}":
                return True
            self._r(401, {"error": {"message": "invalid key", "code": None}})

        def do_GET(self):
            if not self._ok():
                return
            if self.path.endswith("/content"):
                return self._r(200, (medios / "clip.mp4").read_bytes())
            if "limit=1" in self.path:
                return self._r(200, {"data": []})
            e = est["estados"].pop(0) if est["estados"] else "completed"
            self._r(200, {"id": "video_1", "status": e,
                          **({"error": {"code": "content_policy_violation", "message": "blocked"}} if e == "failed" else {})})

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self._ok():
                return
            if est["codigo"] != 200:
                return self._r(est["codigo"], {"error": {"message": "x", "code": "billing_not_configured"}})
            est["pedidas"].append(d)
            self._r(200, {"id": "video_1", "status": "queued"})

    s = HTTPServer(("127.0.0.1", 0), M)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(clips, "API_MUSE", f"http://127.0.0.1:{s.server_port}/v1/")
    monkeypatch.setattr(clips, "PAUSA", 0.01)
    monkeypatch.setattr(config, "META_CLAVE", est["clave"])
    monkeypatch.setattr(config, "META_TOPE", 1.0)
    db.ejecutar("DELETE FROM gastos")
    yield est
    s.shutdown()


@pytest.fixture
def pid(cliente, medios):
    pid = cliente.post("/api/proyectos", json={"tema": "Pato"}).json()["id"]
    cliente.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps({"project": {"title": "Pato"}, "scenes": [
        {"id": "s1", "duration": 2, "video_prompt": "A duck swims"}, {"id": "s2", "duration": 6, "visual_prompt": "Sea"}]})})
    base = config.PROYECTOS / pid / "pack"
    (base / "assets").mkdir(exist_ok=True)
    (base / "assets" / "pato.jpg").write_bytes((medios / "ancha.jpg").read_bytes())
    pack.fijar(base, "s1", {"asset": "assets/pato.jpg"})
    return pid


def _clip(c, pid, escena, usd):
    return c.post(f"/api/proyectos/{pid}/escenas/{escena}/clip", json={"formatos": ["9:16"], "resolucion": "720p", "usd": usd})


def test_mueve_la_foto_con_el_precio_a_la_vista(meta, cliente, pid):
    meta["estados"] = ["queued", "in_progress"]
    o = cliente.get(f"/api/proyectos/{pid}/clips?formatos=9:16").json()
    assert o["por_escena"] == {"s1": 0.32, "s2": 0.48} and o["segundos"]["s1"] == 4 and not meta["pedidas"]
    assert _clip(cliente, pid, "s1", 0.1).status_code == 400 and not meta["pedidas"]  # otro precio no autoriza
    assert _clip(cliente, pid, "s1", 0.32).json() == {"clips": 1}
    d = meta["pedidas"][0]
    assert (d["model"], d["duration"], d["ratio"], d["resolution"]) == ("muse-video-2.0", 4, "9:16", "720p")
    assert d["reference_images"][0]["image_url"].startswith("data:image/jpeg;base64,/9j/") and "@Image1" in d["prompt"]
    e = cliente.get(f"/api/proyectos/{pid}").json()["escenas"][0]
    assert e["archivos"]["asset_vertical"] == "s1_clipmuse1_vertical.mp4" and e["foto"]["vertical"] == "animada"
    base = config.PROYECTOS / pid / "pack"
    assert "Meta Muse Video" in imagenes.texto_creditos(base, pack.cargar(base)["escenas"])
    assert _clip(cliente, pid, "s2", 0.48).status_code == 200 and "reference_images" not in meta["pedidas"][1]
    assert clips.gastado_mes() == 0.8
    r = _clip(cliente, pid, "s2", 0.48)
    assert r.status_code == 400 and "conectar_muse.sh" in r.json()["detail"] and len(meta["pedidas"]) == 2  # tope


def test_fallido_no_se_queda_atascado(meta, cliente, pid):
    meta["estados"] = ["failed"]
    assert "blocked" in _clip(cliente, pid, "s1", 0.32).json()["detail"]
    assert clips.gastado_mes() == 0.32
    assert _clip(cliente, pid, "s1", 0.32).status_code == 200 and len(meta["pedidas"]) == 2


def test_sin_metodo_de_pago_se_explica_y_no_cuenta(meta, cliente, pid):
    meta["codigo"] = 402
    assert "pago activado" in _clip(cliente, pid, "s1", 0.32).json()["detail"] and clips.gastado_mes() == 0


def test_conectar_muse(meta, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr("getpass.getpass", lambda _: "otra-clave-que-no-vale-123")
    with pytest.raises(clips.ErrorClip):
        conectar.muse()
    assert not (tmp_path / ".env").exists()
    monkeypatch.setattr("getpass.getpass", lambda _: meta["clave"])
    conectar.muse()
    env = (tmp_path / ".env").read_text()
    assert f"ULTRA_META_CLAVE={meta['clave']}" in env and "ULTRA_META_TOPE=5" in env
    assert meta["clave"] not in capsys.readouterr().out and not meta["pedidas"]
