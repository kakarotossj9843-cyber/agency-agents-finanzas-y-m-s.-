import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import esperar

from ultra import config, eleven, ff, pack, profundidad, tresd


def escena(**k):
    return {"visual_prompt": "", "narration": "", "on_screen_text": "", **k}


@pytest.mark.parametrize("texto,tipo,extra", [
    ("Un barco arrastra su ancla y rompe el cable submarino de noche", "fondo_marino", {"ancla": True, "hora": "noche"}),
    ("A cargo ship in a storm on the open ocean", "oceano", {"tormenta": True}),
    ("Las calles de la ciudad quedaron inundadas", "ciudad", {"inundada": True}),
    ("Snow over the Andes mountains", "montanas", {"nieve": True}),
    ("Dunas del desierto de Sechura", "desierto", {}),
    ("Una playa con palmeras", "playa", {}),
    ("Tres consejos para ahorrar", "particulas", {})])
def test_propone_mundo(texto, tipo, extra):
    assert tresd.proponer(escena(visual_prompt=texto)) == {"type": tipo, **extra}


def test_parametros_del_paquete_se_filtran():
    t, p = tresd.mundo({"world3d": {"type": "Globo", "hora": "nunca", "lugares": [[-5.2, -80.6], [999, 0], "x"],
                                    "rutas": [[[0, 0], [10, 10]], [[1, 1]]], "color": "red", "malo": "<script>"}})
    assert t == "globo" and p == {"lugares": [[-5.2, -80.6]], "rutas": [[[0.0, 0.0], [10.0, 10.0]]]}
    assert tresd.mundo({"world3d": "nada"}) == (None, {}) and tresd.mundo({}) == (None, {})


def _jpegs(n, medida):
    ff.Ejecutor().ffmpeg(["-f", "lavfi", "-i", f"testsrc2=s={medida}:r=30", "-frames:v", n, "-f", "mjpeg",
                              config.TMP / "t.mjpeg"], [config.TMP / "t.mjpeg"])
    d = (config.TMP / "t.mjpeg").read_bytes()
    return [b"\xff\xd8\xff" + x for x in d.split(b"\xff\xd8\xff")[1:]]


def test_del_plan_al_video(cliente):
    c = cliente
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    pid = c.post("/api/proyectos", json={"tema": "Cables"}).json()["id"]
    d = {"project": {"title": "T"}, "scenes": [
        {"id": "s0", "duration": 1.2, "world3d": {"type": "globo"}, "camera": "zoom_in"},
        {"id": "s1", "duration": 1, "narration": "El barco cruza el mar."}]}
    c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps(d)})
    op = {"calidad": "borrador", "formatos": ["9:16", "16:9"]}
    plan = c.post(f"/api/proyectos/{pid}/3d/plan", json=op).json()
    assert [(k["escena"], k["lado"], k["tipo"]) for k in plan["clips"]] == [
        ("s0", "vertical", "globo"), ("s0", "horizontal", "globo"), ("s1", "vertical", "oceano"),
        ("s1", "horizontal", "oceano")]
    for k in plan["clips"]:
        fs = _jpegs(k["n"], f"{k['w']}x{k['h']}")
        q = {"escena": k["escena"], "lado": k["lado"]}
        u = f"/api/proyectos/{pid}/3d/cuadros"
        assert c.post(u, params={**q, "desde": 0, "n": 10}, content=b"".join(fs[:10])).status_code == 200
        assert c.post(u, params={**q, "desde": 11, "n": 1}, content=fs[11]).status_code == 400
        fin = {**q, "total": k["n"], "fps": plan["fps"]}
        assert c.post(f"/api/proyectos/{pid}/3d/cerrar", json=fin).status_code == 400
        assert c.post(u, params={**q, "desde": 10, "n": k["n"] - 10}, content=b"".join(fs[10:])).status_code == 200
        r = c.post(f"/api/proyectos/{pid}/3d/cerrar", json=fin)
        assert r.status_code == 200, r.text
    assert c.post(f"/api/proyectos/{pid}/3d/plan", json=op).json()["clips"] == []
    p = esperar(c, c.post(f"/api/proyectos/{pid}/producir", json=op).json()["id"])
    assert p["estado"] == "COMPLETED", p["error"]
    assert "NASA" in p["resultado"]["creditos"]
    uno = c.post(f"/api/proyectos/{pid}/3d/plan", json={**op, "escena": "s1", "tipo": "ciudad"}).json()["clips"]
    assert [k["tipo"] for k in uno] == ["ciudad"] * 2


def test_animar_la_propia_foto_y_deshacerlo(cliente, medios, monkeypatch):
    c = cliente
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    pid = c.post("/api/proyectos", json={"tema": "Pato"}).json()["id"]
    c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps({"project": {"title": "Pato"}, "scenes": [
        {"id": "s1", "duration": 1, "camera": "zoom_in"}, {"id": "s2", "duration": 1, "world3d": {"type": "globo"}}]})})
    base = config.PROYECTOS / pid / "pack"
    (base / "assets").mkdir(exist_ok=True)
    (base / "assets" / "pato.png").write_bytes((medios / "alta.png").read_bytes())
    pack.fijar(base, "s1", {"asset": "assets/pato.png"})
    op, u = {"calidad": "borrador", "formatos": ["9:16", "16:9"]}, f"/api/proyectos/{pid}/3d/"
    r = c.post(u + "fotos", json=op)  # sin el modelo se explica qué hacer
    assert r.status_code == 400 and "instalar.sh" in r.json()["detail"]
    monkeypatch.setattr(profundidad, "motivo", lambda: None)
    assert c.post(u + "fotos", json={**op, "escena": "s2"}).status_code == 400
    clips = c.post(u + "fotos", json=op).json()["clips"]
    assert [(k["escena"], k["lado"], k["tambien"], k["tipo"]) for k in clips] == [("s1", "vertical", ["horizontal"], "foto")]
    k = clips[0]
    assert c.get(k["params"]["foto"]).content[:3] == b"\xff\xd8\xff"
    fs = _jpegs(k["n"], f"{k['w']}x{k['h']}")
    assert c.post(u + "cuadros", params={"escena": "s1", "lado": "vertical", "desde": 0, "n": k["n"]},
                  content=b"".join(fs)).status_code == 200
    r = c.post(u + "cerrar", json={"escena": "s1", "lado": "vertical", "total": k["n"], "fps": 30, "foto": True,
                                   "tambien": k["tambien"]})
    assert r.status_code == 200, r.text

    def s1():
        return c.get(f"/api/proyectos/{pid}").json()["escenas"][0]
    assert s1()["foto"] == {"vertical": "animada", "horizontal": "animada"}
    assert s1()["archivos"]["asset_horizontal"].endswith("s1_3dfoto1_vertical.mp4")
    assert c.post(u + "fotos", json=op).json()["clips"] == []
    assert len(c.post(u + "fotos", json={**op, "escena": "s1"}).json()["clips"]) == 1  # se rehace desde la foto original
    assert c.post(u + "quitar", json={"escena": "s1"}).status_code == 200
    assert s1()["foto"]["vertical"] == "quieta" and s1()["archivos"]["asset_vertical"] == "pato.png"


def test_rutas_y_archivos_protegidos(cliente):
    pid = cliente.post("/api/ejemplo").json()["id"]
    for q in ({"escena": "../x", "lado": "vertical"}, {"escena": "s01", "lado": "../../x"}):
        assert cliente.post(f"/api/proyectos/{pid}/3d/cuadros", params={**q, "desde": 0, "n": 1},
                            content=b"\xff\xd8\xff").status_code == 400
    assert cliente.get("/3d/mundos.js").status_code == 200
    assert cliente.get("/3d/..%2findex.html").status_code == 404


@pytest.fixture
def once(monkeypatch, medios):
    """Servidor local con la forma de la API de ElevenLabs."""
    est = {"textos": [], "codigo": 200}

    class M(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _r(self, codigo, b):
            self.send_response(codigo)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._r(200, json.dumps({"voices": [{"name": "Roberto", "voice_id": "id1"}]}).encode())

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if est["codigo"] != 200:
                return self._r(401, json.dumps({"detail": {"status": "quota_exceeded", "message": "x"}}).encode())
            assert self.headers["xi-api-key"] == "k" * 30 and "/text-to-speech/id1?" in self.path
            est["textos"].append(d["text"])
            self._r(200, (medios / "tono.wav").read_bytes())

    s = HTTPServer(("127.0.0.1", 0), M)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(eleven, "API", f"http://127.0.0.1:{s.server_port}/")
    monkeypatch.setattr(config, "ELEVEN_CLAVE", "k" * 30)
    yield est
    s.shutdown()


def test_elevenlabs_solo_si_se_elige_y_sin_pagar_dos_veces(once, cliente, tmp_path):
    from ultra import db, voz
    assert not eleven.conectada()
    eleven.actualizar_voces()
    assert voz.elegir({**config.AJUSTES})[0] != "elevenlabs"
    cliente.put("/api/ajustes", json={"voz_proveedor": "elevenlabs", "voz_nombre": "Roberto"})
    e = {"narration": "Hola a todos. Empezamos ya."}
    for _ in range(2):
        r = voz.locutar(tmp_path, e, db.ajustes(), tmp_path, ff.Ejecutor())
        for f in tmp_path.glob("*.json"):
            f.unlink()  # aunque se pierda la mezcla, la frase pagada se conserva
    assert len(r["frases"]) == 2 and once["textos"] == ["Hola a todos.", "Empezamos ya."]
    once["codigo"] = 401
    with pytest.raises(eleven.ErrorEleven, match="créditos"):
        voz.locutar(tmp_path, {"narration": "Otra frase."}, db.ajustes(), tmp_path, ff.Ejecutor())
    assert "k" * 30 not in cliente.get("/api/estado").text
