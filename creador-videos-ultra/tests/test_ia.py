import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import esperar

from ultra import conectar, config, ff, ia, pack


@pytest.fixture
def nube(monkeypatch, medios):
    """Servidor HTTP local con la forma de la API de Cloudflare. `limite` = imágenes antes de agotar la cuota."""
    est = {"pedidas": [], "limite": 99, "clave": "clave-de-prueba-1234567890"}

    class M(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _r(self, codigo, d):
            b = json.dumps(d).encode()
            self.send_response(codigo)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _ok(self):
            if self.headers["Authorization"] == f"Bearer {est['clave']}":
                return True
            self._r(401, {"errors": [{"code": 10000, "message": "Authentication error"}]})

        def do_GET(self):
            if self._ok():
                self._r(200, {"success": True, "result": []})

        def do_POST(self):
            cuerpo = self.rfile.read(int(self.headers["Content-Length"])).decode()
            if not self._ok():
                return
            lim = "--" + self.headers["Content-Type"].split("boundary=")[1]
            campos = {p.split('name="')[1].split('"')[0]: p.split("\r\n\r\n", 1)[1][:-2]
                      for p in cuerpo.split(lim) if 'name="' in p}
            if len(est["pedidas"]) >= est["limite"]:
                return self._r(429, {"errors": [{"code": 3036, "message": "you have used up your daily free allocation"}]})
            est["pedidas"].append((self.path, campos))
            f = "alta.png" if int(campos["height"]) > int(campos["width"]) else "ancha.jpg"
            self._r(200, {"result": {"image": base64.b64encode((medios / f).read_bytes()).decode()}, "success": True})

    s = HTTPServer(("127.0.0.1", 0), M)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(ia, "API", f"http://127.0.0.1:{s.server_port}/accounts/")
    monkeypatch.setattr(config, "CF_CUENTA", "a" * 32)
    monkeypatch.setattr(config, "CF_TOKEN", est["clave"])
    yield est
    s.shutdown()


def proyecto(c, n):
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    pid = c.post("/api/proyectos", json={"tema": "Dragones"}).json()["id"]
    d = {"project": {"title": "T"}, "scenes": [{"id": f"s{i}", "duration": 1.2, "visual_prompt": f"A dragon {i}, ñ"}
                                               for i in range(n)]}
    c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps(d)})
    return pid


def test_produccion_con_ia_y_cuota_agotada(nube, cliente):
    c = cliente
    pid = proyecto(c, 2)
    nube["limite"] = 3
    op = {"calidad": "borrador", "imagenes": "ia"}
    p = esperar(c, c.post(f"/api/proyectos/{pid}/producir", json=op).json()["id"])
    assert p["espera"] == "recursos" and "cuota gratuita" in p["detalle"]
    nube["limite"] = 99
    p = esperar(c, c.post(f"/api/proyectos/{pid}/producir", json=op).json()["id"])
    assert p["estado"] == "COMPLETED", p["error"]
    assert len(nube["pedidas"]) == 5  # la escena ya hecha no se vuelve a pagar con cuota
    ruta, campos = nube["pedidas"][0]
    assert ruta.endswith("/ai/run/" + ia.MODELO) and (campos["width"], campos["height"]) == ("1088", "1920")
    assert campos["prompt"].startswith("A dragon 0, ñ")
    assert "inteligencia artificial" in p["resultado"]["creditos"]
    e = c.get(f"/api/proyectos/{pid}").json()["escenas"][0]["archivos"]
    assert set(e) == {"asset_vertical", "asset_horizontal"}
    assert config.CF_TOKEN not in json.dumps(p) + c.get("/api/estado").text


def test_otra_imagen_y_subida_sustituyen(nube, cliente, medios):
    pid = proyecto(cliente, 1)
    for _ in range(2):
        assert cliente.post(f"/api/proyectos/{pid}/escenas/s0/foto?fuente=ia").status_code == 200
    assert nube["pedidas"][0][1]["seed"] != nube["pedidas"][2][1]["seed"]
    cliente.post(f"/api/proyectos/{pid}/assets", params={"nombre": "alta.png", "escena": "s0"},
                 content=(medios / "alta.png").read_bytes())
    assert cliente.get(f"/api/proyectos/{pid}").json()["escenas"][0]["archivos"] == {"asset": "alta.png"}


def test_clave_rechazada_y_sin_conectar(nube, hacer_pack, monkeypatch):
    b = hacer_pack([{"id": "a", "duration": 1}], recursos=())
    e = pack.cargar(b)["escenas"][0]
    for clave, texto in (("mala", "rechaza la clave"), ("", "falta conectar")):
        monkeypatch.setattr(config, "CF_TOKEN", clave)
        with pytest.raises(ia.ErrorIA, match=texto) as x:
            ia.crear(b, e, {}, ["9:16"], "hd", ff.Ejecutor())
        assert x.value.parar
    assert not list((b / "assets").iterdir())


def test_conectar_guarda_solo_si_funciona(nube, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    (tmp_path / ".env").write_text("ULTRA_PUERTO=9000\nULTRA_CF_TOKEN=vieja\n")
    monkeypatch.setattr("builtins.input", lambda _: "B" * 32)
    monkeypatch.setattr(conectar.getpass, "getpass", lambda _: "x" * 40)
    with pytest.raises(ia.ErrorIA):
        conectar.cloudflare()
    assert "vieja" in (tmp_path / ".env").read_text()
    monkeypatch.setattr(conectar.getpass, "getpass", lambda _: nube["clave"])
    conectar.cloudflare()
    assert (tmp_path / ".env").read_text() == f"ULTRA_PUERTO=9000\nULTRA_CF_CUENTA={'b' * 32}\nULTRA_CF_TOKEN={nube['clave']}\n"
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600


def test_tamano_segun_cuota():
    assert ia.tamano(18) == "hd" and ia.tamano(90) == "normal"
