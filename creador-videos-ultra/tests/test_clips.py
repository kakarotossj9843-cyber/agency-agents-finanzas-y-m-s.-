import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import esperar

from ultra import clips, conectar, config, db, pack


@pytest.fixture
def google(monkeypatch, medios):
    """Servidor local con la forma de la API de Google. `modos` = respuesta de cada petición de vídeo, en orden."""
    est = {"pedidas": [], "modos": [], "clave": "clave-de-prueba-1234567890", "bajar": True}
    video = (medios / "clip.mp4").read_bytes()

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
            if self.headers["x-goog-api-key"] == est["clave"]:
                return True
            self._r(400, [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}])

        def do_GET(self):
            if not self._ok():
                return
            if ":download" in self.path:
                return self._r(200, video) if est["bajar"] else self._r(500, {})
            self._r(200, {"state": "ACTIVE"})

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self._ok():
                return
            modo = est["modos"].pop(0) if est["modos"] else "uri"
            est["pedidas"].append(d)
            if modo == "corte":
                return self.connection.close()
            if modo == "saldo":
                return self._r(429, {"error": {"message": "quota"}})
            if modo == "filtro":
                return self._r(200, {"status": "failed", "steps": []})
            v = {"type": "video", "mime_type": "video/mp4"}
            v |= {"data": base64.b64encode(video).decode()} if modo == "dentro" else {"uri": "https://x/v1beta/files/abc-1"}
            self._r(200, {"status": "completed", "steps": [{"type": "model_output", "content": [v]}]})

    s = HTTPServer(("127.0.0.1", 0), M)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(clips, "API", f"http://127.0.0.1:{s.server_port}/v1beta/")
    monkeypatch.setattr(clips, "PAUSA", 0.01)
    monkeypatch.setattr(config, "GEMINI_CLAVE", est["clave"])
    monkeypatch.setattr(config, "GEMINI_TOPE", 5.0)
    db.ejecutar("DELETE FROM gastos")
    yield est
    s.shutdown()


def proyecto(c, n=3, **extra):
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    pid = c.post("/api/proyectos", json={"tema": "Dragones"}).json()["id"]
    d = {"project": {"title": "T"}, "scenes": [
        {"id": f"s{i}", "duration": 1.2, "visual_prompt": f"A dragon {i}", "camera": "zoom_in", **extra} for i in range(n)]}
    c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps(d)})
    return pid


def pedir(c, pid, cual="todas", **mas):
    o = c.get(f"/api/proyectos/{pid}/clips?formatos=9:16").json()["opciones"][cual]
    return {"calidad": "borrador", "formatos": ["9:16"], "musica": "ninguna", **mas,
            "clips": {**o, "formatos": ["9:16"], "resolucion": "720p"}}


def test_produccion_con_clips(google, cliente):
    google["modos"] = ["uri", "dentro"]
    pid = proyecto(cliente)
    op = pedir(cliente, pid)
    assert op["clips"]["usd"] == 0.63 and not google["pedidas"]
    p = esperar(cliente, cliente.post(f"/api/proyectos/{pid}/producir", json=op).json()["id"])
    assert p["estado"] == "COMPLETED", p["error"]
    assert [x["response_format"] for x in google["pedidas"]] == [
        {"type": "video", "delivery": "uri", "duration": "3s", "resolution": "720p", "aspect_ratio": "9:16"}] * 3
    assert p["resultado"]["clips_usd"] == 0.63 and "Gemini Omni" in p["resultado"]["creditos"]
    assert clips.gastado_mes() == 0.63
    assert cliente.get(f"/api/proyectos/{pid}/clips?formatos=9:16").json()["opciones"]["todas"]["escenas"] == []


def test_sin_autorizacion_valida_no_se_gasta(google, cliente, monkeypatch):
    pid = proyecto(cliente)
    op = pedir(cliente, pid)
    op["clips"]["usd"] = 0.1
    assert cliente.post(f"/api/proyectos/{pid}/producir", json=op).status_code == 400
    monkeypatch.setattr(config, "GEMINI_TOPE", 0.5)
    r = cliente.post(f"/api/proyectos/{pid}/producir", json=pedir(cliente, pid))
    assert r.status_code == 400 and "tope mensual" in r.json()["detail"]
    r = cliente.post(f"/api/proyectos/{pid}/escenas/s0/clip", json={"formatos": ["9:16"], "resolucion": "720p"})
    assert r.status_code == 400
    assert not google["pedidas"] and clips.gastado_mes() == 0


def test_corte_no_se_repite_ni_al_reanudar(google, cliente):
    google["modos"] = ["corte"]
    pid = proyecto(cliente)
    p = esperar(cliente, cliente.post(f"/api/proyectos/{pid}/producir", json=pedir(cliente, pid)).json()["id"])
    assert p["espera"] == "recursos" and len(google["pedidas"]) == 3  # la escena cortada queda sin imagen
    p = cliente.post(f"/api/producciones/{p['id']}/reanudar").json()
    p = esperar(cliente, p["id"])
    assert p["espera"] == "recursos" and len(google["pedidas"]) == 3
    assert clips.gastado_mes() == 0.63


def test_saldo_agotado_para_y_no_cuenta(google, cliente):
    google["modos"] = ["uri", "saldo"]
    pid = proyecto(cliente)
    p = esperar(cliente, cliente.post(f"/api/proyectos/{pid}/producir", json=pedir(cliente, pid)).json()["id"])
    assert p["espera"] == "recursos" and "saldo" in p["detalle"]
    assert len(google["pedidas"]) == 2 and clips.gastado_mes() == 0.21


def test_lo_pagado_se_descarga_sin_pagar_otra_vez(google, cliente):
    google["bajar"] = False
    pid = proyecto(cliente, 1)
    d = {"formatos": ["9:16"], "resolucion": "720p", "usd": 0.21}
    assert cliente.post(f"/api/proyectos/{pid}/escenas/s0/clip", json=d).status_code == 400
    google["bajar"] = True
    assert cliente.post(f"/api/proyectos/{pid}/escenas/s0/clip", json=d).json() == {"clips": 1}
    assert len(google["pedidas"]) == 1 and clips.gastado_mes() == 0.21


def test_dos_bloqueos_seguidos_detienen(google, cliente):
    google["modos"] = ["filtro"] * 3
    pid = proyecto(cliente)
    p = esperar(cliente, cliente.post(f"/api/proyectos/{pid}/producir", json=pedir(cliente, pid)).json()["id"])
    assert p["espera"] == "recursos" and len(google["pedidas"]) == 2


def test_escenas_clave_y_prompt(hacer_pack):
    e = [{"id": f"s{i}", "duration": 5, "visual_prompt": "Old boat", "camera": "pan_left"} for i in range(9)]
    b = hacer_pack(e)
    c = clips.candidatas(b, pack.cargar(b), ["9:16"])
    assert [x["id"] for x in c["mejores"]] == ["s0", "s3", "s5", "s8"] and len(c["todas"]) == 9
    e[2] |= {"clip": True, "video_prompt": "A boat sails into fog"}
    b = hacer_pack(e)
    p = pack.cargar(b)
    assert [x["id"] for x in clips.candidatas(b, p, ["9:16"])["mejores"]] == ["s2"]
    assert clips.prompt_de(p["escenas"][2], {}).startswith("A boat sails into fog. ")
    assert "slow pan left" in clips.prompt_de(p["escenas"][0], {})


def test_conectar_google(google, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "7,5")
    monkeypatch.setattr("getpass.getpass", lambda _: "otra-clave-que-no-vale-123")
    with pytest.raises(clips.ErrorClip):
        conectar.google()
    assert not (tmp_path / ".env").exists()
    monkeypatch.setattr("getpass.getpass", lambda _: google["clave"])
    conectar.google()
    env = (tmp_path / ".env").read_text()
    assert "ULTRA_GEMINI_TOPE=7.5" in env and google["clave"] in env and google["clave"] not in capsys.readouterr().out
    assert not google["pedidas"]
