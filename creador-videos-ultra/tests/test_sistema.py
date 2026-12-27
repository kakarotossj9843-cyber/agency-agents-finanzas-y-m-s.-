import json

from conftest import esperar

from ultra import config, db, proyectos

RAPIDO = {"calidad": "borrador", "formatos": ["9:16"]}


def pegar(c, pid, escenas):
    d = {"project": {"title": "T", "duration_s": 3}, "storyboard": {"scenes": escenas}}
    r = c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps(d)})
    assert r.status_code == 200, r.text
    return r.json()


def subir(c, pid, medios, n, escena):
    r = c.post(f"/api/proyectos/{pid}/assets", params={"nombre": n, "escena": escena}, content=(medios / n).read_bytes())
    assert r.status_code == 200, r.text


def test_del_tema_al_video(cliente, medios):
    c = cliente
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    p = c.post("/api/proyectos", json={"tema": "Crear un documental sobre las inundaciones de Piura"}).json()
    pid = p["id"]
    assert p["titulo"] == "Las inundaciones de Piura" and p["duracion"] == 60
    assert "inundaciones de Piura" in c.get(f"/api/proyectos/{pid}/encargo").json()["texto"]

    x = c.post(f"/api/proyectos/{pid}/producir", json=RAPIDO).json()
    x = esperar(c, x["id"])
    assert (x["estado"], x["espera"]) == ("RECEIVED", "pack")

    pegar(c, pid, [{"id": "s01", "duration": 1.5, "narration": "Hola."}, {"id": "s02", "duration": 1.5}])
    y = c.post(f"/api/proyectos/{pid}/producir", json=RAPIDO).json()
    assert y["id"] == x["id"]
    y = esperar(c, y["id"])
    assert (y["estado"], y["espera"]) == ("CREATIVE_READY", "recursos") and "s02" in y["detalle"]

    subir(c, pid, medios, "alta.png", "s01")
    subir(c, pid, medios, "clip.mp4", "s02")
    y = esperar(c, c.post(f"/api/proyectos/{pid}/producir", json=RAPIDO).json()["id"])
    assert y["estado"] == "COMPLETED", y["error"]
    v = y["resultado"]["videos"]["9:16"]["archivo"]
    r = c.get(f"/api/producciones/{y['id']}/archivo/{v}", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100
    assert c.get(f"/api/producciones/{y['id']}/devolucion").content[:2] == b"PK"
    estados = [e["texto"].split(":")[0] for e in reversed(y["eventos"])]
    assert [e for e in estados if e in db.ESTADOS][-7:] == ["VALIDATING", "CREATIVE_READY", "ASSETS_READY", "EDITING",
                                                          "RENDERING", "QUALITY_CHECK", "COMPLETED"]
    assert [q.name for q in (proyectos.carpeta(pid) / "trabajo").iterdir()] == ["voz"]

    # exportar e importar como proyecto nuevo, duplicar y archivar
    z = c.get(f"/api/proyectos/{pid}/exportar").content
    n = c.post("/api/importar", content=z).json()
    assert len(c.get(f"/api/proyectos/{n['id']}").json()["escenas"][0]["archivos"]) == 1
    d = c.post(f"/api/proyectos/{pid}/duplicar").json()
    c.post(f"/api/proyectos/{d['id']}/archivar", json={"archivar": True})
    assert d["id"] not in [q["id"] for q in c.get("/api/proyectos").json()]
    assert d["id"] in [q["id"] for q in c.get("/api/proyectos?archivados=true").json()]


def test_detener_reanudar_y_bloqueo(cliente, medios):
    c = cliente
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    pid = c.post("/api/proyectos", json={"tema": "Parar"}).json()["id"]
    pegar(c, pid, [{"id": f"s{i}", "duration": 4} for i in range(6)])
    op = {**RAPIDO, "borrador": True}
    x = c.post(f"/api/proyectos/{pid}/producir", json=op).json()
    esperar(c, x["id"], lambda p: p["estado"] == "RENDERING" and p["progreso"] > 0.25)
    assert c.post(f"/api/proyectos/{pid}/producir", json=op).status_code == 409
    assert c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": "{}"}).status_code == 409
    c.post(f"/api/producciones/{x['id']}/detener")
    p = c.get(f"/api/producciones/{x['id']}").json()
    assert p["espera"] == "usuario" and not p["en_cola"]
    y = c.post(f"/api/proyectos/{pid}/producir", json=op).json()
    assert y["id"] == x["id"]
    assert esperar(c, y["id"])["estado"] == "COMPLETED"


def test_recupera_tras_cierre(medios):
    from fastapi.testclient import TestClient

    from ultra import servidor
    with TestClient(servidor.app, base_url="http://127.0.0.1", headers={"X-Ultra": "1"}) as c:
        pid = c.post("/api/proyectos", json={"tema": "Cierre"}).json()["id"]
        pegar(c, pid, [{"id": f"s{i}", "duration": 4} for i in range(5)])
        x = c.post(f"/api/proyectos/{pid}/producir", json={**RAPIDO, "borrador": True}).json()
        esperar(c, x["id"], lambda p: p["estado"] == "RENDERING")
    assert db.produccion(x["id"])["en_cola"] == 1
    with TestClient(servidor.app, base_url="http://127.0.0.1", headers={"X-Ultra": "1"}) as c:
        p = esperar(c, x["id"])
        assert p["estado"] == "COMPLETED" and any("reinició" in e["texto"] for e in p["eventos"])


def test_paquete_erroneo_falla_con_explicacion(cliente):
    pid = cliente.post("/api/proyectos", json={"tema": "Mal"}).json()["id"]
    pegar(cliente, pid, [{"id": "a"}])
    p = esperar(cliente, cliente.post(f"/api/proyectos/{pid}/producir", json=RAPIDO).json()["id"])
    assert p["estado"] == "FAILED" and "necesita duración" in p["error"]


def test_seguridad(cliente, monkeypatch):
    c = cliente
    assert c.post("/api/proyectos", json={"tema": "x"}, headers={"X-Ultra": "0"}).status_code == 403
    assert c.get("/api/proyectos", headers={"Host": "malo.example"}).status_code == 403
    assert c.get("/api/biblioteca/..%2fultra.db").status_code == 404
    pid = c.post("/api/proyectos", json={"tema": "x"}).json()["id"]
    assert c.get(f"/api/proyectos/{pid}/assets/..%2f..%2f..%2f..%2fultra.db").status_code == 404
    assert c.get("/api/proyectos/../../x").status_code == 404
    assert c.post("/api/biblioteca?nombre=x.sh", content=b"x").status_code == 400
    assert c.post("/api/biblioteca?nombre=x.png", content=b"no es imagen").status_code == 400
    assert c.put("/api/ajustes", json={"calidad": "8k"}).status_code == 400
    monkeypatch.setattr(config, "TOKEN", "clave-larga-de-prueba")
    assert c.get("/api/proyectos").status_code == 401
    assert c.get("/?token=clave-larga-de-prueba").status_code == 200
    assert c.get("/api/proyectos").status_code == 200
