import json
import urllib.parse

import pytest
from conftest import esperar

from ultra import ff, imagenes, pack


def pagina(n, titulo, lic="CC BY-SA 4.0", mime="image/jpeg", w=3000, h=2000):
    return {"index": n, "title": f"File:{titulo}", "imageinfo": [{
        "mime": mime, "width": w, "height": h, "thumburl": f"https://upload.wikimedia.org/{urllib.parse.quote(titulo)}",
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{titulo}",
        "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a href='x'>Ana &amp; Luis</a>"}}}]}


@pytest.fixture
def commons(monkeypatch, medios):
    """Sustituye solo la red: respuestas con la forma real de la API de Commons."""
    pedidas = []
    fotos = [pagina(1, "nd.jpg", "CC BY-ND 4.0"), pagina(2, "mapa.png", mime="image/png"), pagina(3, "mini.jpg", w=500), pagina(7, "Stamp of Peru.jpg"),
             pagina(4, "uno.jpg"), pagina(5, "rota.jpg", "CC0"), pagina(6, "dos.jpg", "Public domain")]

    def pedir(url, ej, limite, intentos=4):
        pedidas.append(url)
        if url.startswith(imagenes.API):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["gsrsearch"][0]
            return json.dumps({"query": {"pages": {str(p["index"]): p for p in fotos}}} if "Piura" in q else {}).encode()
        return b"esto no es una foto" if "rota" in url else (medios / "ancha.jpg").read_bytes()
    monkeypatch.setattr(imagenes, "_pedir", pedir)
    return pedidas


def test_elige_licencia_libre_y_no_repite(commons, hacer_pack):
    b = hacer_pack([{"id": "a", "duration": 1, "search_query": "Piura flood"}, {"id": "b", "duration": 1}], recursos=())
    (b / "project.json").write_text('{"title":"T","topic":"Inundaciones de Piura"}')
    p, ej = pack.cargar(b), ff.Ejecutor()
    f = imagenes.conseguir(b, p["escenas"][0], p["proyecto"], ej)
    assert (f["titulo"], f["autor"], f["busqueda"]) == ("uno.jpg", "Ana & Luis", "Piura flood")
    assert imagenes.conseguir(b, p["escenas"][1], p["proyecto"], ej)["titulo"] == "dos.jpg"
    assert imagenes.conseguir(b, p["escenas"][1], p["proyecto"], ej) is None
    assert not pack.validar(b)["faltan"]
    t = imagenes.texto_creditos(b, pack.cargar(b)["escenas"])
    assert "uno.jpg, de Ana & Luis (CC BY-SA 4.0)" in t and "dos.jpg" in t


def test_error_de_la_api_no_es_cero_resultados(monkeypatch):
    monkeypatch.setattr(imagenes, "_pedir", lambda *a, **k: b'{"error":{"code":"cirrussearch-too-busy-error"}}')
    ej = ff.Ejecutor()
    monkeypatch.setattr(ej.cancelado, "wait", lambda t: False)
    with pytest.raises(imagenes.SinRed):
        imagenes.buscar("x", ej)


def test_consultas_sin_palabras_de_estilo():
    e = {"visual_prompt": "Plano cinematográfico de un río desbordado, 4k", "on_screen_text": "", "search_query": ""}
    q = imagenes.consultas(e, {"topic": "Crear un documental sobre las inundaciones de Piura"})
    assert q == ["río desbordado", "inundaciones Piura"]


def test_produccion_con_fotos_automaticas(commons, cliente):
    c = cliente
    c.put("/api/ajustes", json={"voz_proveedor": "ninguna"})
    pid = c.post("/api/proyectos", json={"tema": "Inundaciones de Piura"}).json()["id"]
    d = {"project": {"title": "T", "topic": "Piura"}, "scenes": [{"id": "s01", "duration": 1.5}, {"id": "s02", "duration": 1.5}]}
    c.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps(d)})
    op = {"calidad": "borrador", "formatos": ["9:16"]}
    x = c.post(f"/api/proyectos/{pid}/producir", json=op).json()
    assert esperar(c, x["id"])["espera"] == "recursos" and not commons  # sin elegirlo no sale nada a la red
    p = esperar(c, c.post(f"/api/proyectos/{pid}/producir", json={**op, "imagenes": "fotos"}).json()["id"])
    assert p["estado"] == "COMPLETED", p["error"]
    assert "Ana & Luis" in c.get(f"/api/producciones/{p['id']}/archivo/creditos.txt").text
    assert c.post(f"/api/proyectos/{pid}/escenas/s01/foto").status_code == 400


def test_sin_conexion_queda_en_espera(cliente, monkeypatch):
    def caida(*a, **k):
        raise imagenes.SinRed("no hay conexión")
    monkeypatch.setattr(imagenes, "_pedir", caida)
    pid = cliente.post("/api/proyectos", json={"tema": "Piura"}).json()["id"]
    d = {"project": {"title": "T", "topic": "Piura"}, "scenes": [{"id": "s01", "duration": 1}]}
    cliente.post(f"/api/proyectos/{pid}/pack-texto", json={"texto": json.dumps(d)})
    p = esperar(cliente, cliente.post(f"/api/proyectos/{pid}/producir", json={"imagenes": "fotos"}).json()["id"])
    assert (p["estado"], p["espera"]) == ("CREATIVE_READY", "recursos")
    assert any("no hay conexión" in e["texto"] for e in p["eventos"])
