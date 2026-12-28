import io
import json
import zipfile

import pytest

from ultra import pack


def zip_de(ruta, archivos):
    with zipfile.ZipFile(ruta, "w") as z:
        for n, d in archivos.items():
            z.writestr(n, d)
    return ruta


BASE = {"project.json": '{"title":"T"}', "storyboard.json": '{"scenes":[{"id":"s01","duration":3}]}'}


def importar(tmp, archivos):
    pack.importar_zip(zip_de(tmp / "a.zip", archivos), tmp / "d", tmp / "h", tmp / "t")
    return tmp / "d"


def test_zip_con_carpeta_raiz_y_basura(tmp_path):
    d = importar(tmp_path, {**{f"mi pack/{k}": v for k, v in BASE.items()}, "mi pack/assets/Foto ñ 1.png": b"x",
                            "mi pack/virus.sh": "x", "__MACOSX/project.json": "x"})
    assert sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file()) == [
        "assets/Foto_n_1.png", "project.json", "storyboard.json"]
    assert pack.ruta_asset(d, "assets/Foto ñ 1.png")


@pytest.mark.parametrize("malo", ["../fuera.png", "/etc/x.png", "assets/../../x.png"])
def test_zip_no_escapa(tmp_path, malo):
    with pytest.raises(pack.ErrorPack):
        importar(tmp_path, {**BASE, malo: b"x"})
    assert not (tmp_path / "d").exists()


def test_zip_danado(tmp_path):
    (tmp_path / "a.zip").write_bytes(b"PK no")
    with pytest.raises(pack.ErrorPack):
        pack.importar_zip(tmp_path / "a.zip", tmp_path / "d", tmp_path / "h", tmp_path / "t")


def test_reimportar_conserva_el_original(tmp_path):
    importar(tmp_path, {**BASE, "assets/a.png": b"1"})
    importar(tmp_path, {**BASE, "assets/a.png": b"2"})
    assert (tmp_path / "h/v1/assets/a.png").read_bytes() == b"1"
    assert (tmp_path / "d/assets/a.png").read_bytes() == b"2"


def test_pack_malo_no_toca_el_actual(tmp_path):
    importar(tmp_path, BASE)
    with pytest.raises(pack.ErrorPack):
        importar(tmp_path, {"project.json": "{}", "storyboard.json": "{roto"})
    assert (tmp_path / "d/project.json").read_text() == BASE["project.json"]


def test_json_pegado_de_chatgpt(tmp_path):
    texto = 'Aquí tienes:\n```json\n{"project":{"title":"X"},"storyboard":{"scenes":[{"duration":2,"narracion":"Hola"}]},' \
            '"research":{"a":1},"narration":"Hola"}\n```\nAhora las imágenes.'
    pack.importar_json(pack.extraer_json(texto), tmp_path / "d", tmp_path / "h", tmp_path / "t")
    e = pack.cargar(tmp_path / "d")["escenas"][0]
    assert (e["id"], e["narration"]) == ("s01", "Hola")


@pytest.mark.parametrize("t", ["", "sin json", "{cortado", "[1]"])
def test_json_pegado_invalido(t):
    with pytest.raises(pack.ErrorPack):
        pack.extraer_json(t)


def test_encargo_es_importable(tmp_path):
    d = pack.extraer_json(pack.encargo("Inundaciones", 60))
    pack.importar_json(d, tmp_path / "d", tmp_path / "h", tmp_path / "t")
    r = pack.validar(tmp_path / "d")
    assert not r["errores"] and [f["escena"] for f in r["faltan"]] == ["s01"]


def test_validar_detecta_problemas(hacer_pack, medios):
    b = hacer_pack([{"id": "a", "duration": 2, "asset": "assets/alta.png", "camera": "loca", "sfx": ["nada"]},
                    {"id": "a", "duration": 2, "asset": "assets/no.png"}, {"id": "c"}])
    (b / "assets/alta.png").write_bytes(b"no soy un png")
    r = pack.validar(b)
    t = " ".join(r["errores"])
    assert "repetido" in t and "dañado" in t and "necesita duración" in t
    assert {f["escena"] for f in r["faltan"]} == {"a", "c"}
    assert any("loca" in a for a in r["avisos"]) and any("nada" in a for a in r["avisos"])


def test_lista_hls_disfrazada_se_rechaza(hacer_pack):
    b = hacer_pack([{"id": "a", "duration": 2, "asset": "assets/x.mp4"}])
    (b / "assets/x.mp4").write_text("#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n")
    assert pack.validar(b)["errores"]


def test_asset_no_sale_de_la_carpeta(hacer_pack):
    b = hacer_pack([{"id": "a", "duration": 1}])
    for v in ("../project.json", "/etc/passwd", "assets/../../project.json", "", None, 3):
        assert pack.ruta_asset(b, v) is None


def test_encargo_para_flow():
    t = pack.encargo("Inundaciones", 60, flow=True)
    e = pack.extraer_json(t)["storyboard"]["scenes"][0]
    assert e["video_prompt"] and "asset" not in e
    assert "No generes imágenes" in t and "world3d" not in t
    assert "genera las imágenes" in pack.encargo("Inundaciones", 60)
