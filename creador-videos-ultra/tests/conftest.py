"""Las pruebas usan una carpeta de datos temporal y FFmpeg de verdad (sin simulaciones)."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["ULTRA_HOME"] = tempfile.mkdtemp(prefix="ultra-pruebas-")
os.environ["ULTRA_TOKEN"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json  # noqa: E402
import time  # noqa: E402

import pytest  # noqa: E402

from ultra import config, db  # noqa: E402

db.iniciar()


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


@pytest.fixture(scope="session")
def medios(tmp_path_factory):
    d = tmp_path_factory.mktemp("medios")
    ff("-f", "lavfi", "-i", "testsrc2=s=600x900", "-frames:v", 1, d / "alta.png")
    ff("-f", "lavfi", "-i", "testsrc2=s=900x600", "-frames:v", 1, d / "ancha.jpg")
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=1", "-pix_fmt", "yuv420p", d / "clip.mp4")
    ff("-f", "lavfi", "-i", "sine=f=300:d=1.2", d / "tono.wav")
    return d


@pytest.fixture
def hacer_pack(medios, tmp_path):
    """Crea una carpeta de pack con las escenas dadas."""
    def f(escenas, edicion=None, recursos=("alta.png", "ancha.jpg", "clip.mp4", "tono.wav")):
        b = tmp_path / "pack"
        (b / "assets").mkdir(parents=True, exist_ok=True)
        for r in recursos:
            (b / "assets" / r).write_bytes((medios / r).read_bytes())
        (b / "project.json").write_text(json.dumps({"title": "Prueba ñ", "duration_s": 6}))
        (b / "storyboard.json").write_text(json.dumps({"scenes": escenas}))
        (b / "editing_instructions.json").write_text(json.dumps(edicion or {}))
        return b
    return f


@pytest.fixture
def cliente():
    from fastapi.testclient import TestClient

    from ultra import servidor
    with TestClient(servidor.app, base_url="http://127.0.0.1", headers={"X-Ultra": "1"}) as c:
        yield c


def esperar(c, pid, cond=lambda p: not p["en_cola"], t=100):
    fin = time.time() + t
    while time.time() < fin:
        p = c.get(f"/api/producciones/{pid}").json()
        if cond(p):
            return p
        time.sleep(0.05)
    raise AssertionError(f"sin terminar: {p['estado']} {p['detalle']}")
