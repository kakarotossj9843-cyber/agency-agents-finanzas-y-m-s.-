import json
import re

import pytest

from ultra import calidad, config, ff, pack, render, sonido, subs, voz

EJ = ff.Ejecutor()
SIN_VOZ = {**config.AJUSTES, "voz_proveedor": "ninguna"}


def montar(b, tmp, formato="9:16", ajustes=SIN_VOZ, musica=True, **kw):
    p = pack.cargar(b)
    t = tmp / "trabajo"
    (t / "voz").mkdir(parents=True, exist_ok=True)
    voces = [voz.locutar(b, e, ajustes, t / "voz", EJ) for e in p["escenas"]]
    plan = render.planificar(p, voces, 24)
    m = sonido.elegir_musica(b, p["edicion"], None if musica else "ninguna", t, EJ)
    sil = sonido.mezclar(plan, b, m, t, t / "a.m4a", EJ)["silencio"]
    sal = tmp / "v.mp4"
    render.Render(b, t, plan, p["edicion"], formato, "borrador", EJ, **kw).montar(p["escenas"], t / "a.m4a", sal)
    return plan, calidad.revisar(sal, plan, formato, "borrador", t / "voz.wav", sil, EJ), sal


def fallos(q):
    return [x for x in q["pruebas"] if not x["ok"]]


@pytest.mark.parametrize("formato", ["9:16", "16:9"])
def test_mezcla_de_medios_exacta(hacer_pack, tmp_path, formato):
    b = hacer_pack([
        {"id": "a", "duration": 1.5, "asset": "assets/alta.png", "camera": "pan_left", "on_screen_text": "Hola {x}\\N"},
        {"id": "b", "duration": 2, "asset": "assets/clip.mp4", "transition": "fade", "sfx": ["impacto"]},
        {"id": "c", "duration": 1.3, "asset": "assets/ancha.jpg", "transition": "cut", "camera": "ken_burns",
         "ambience": "lluvia"},
        {"id": "d", "duration": 1.7, "asset": "assets/ancha.jpg", "foreground": "assets/alta.png",
         "transition": {"type": "slideleft", "duration": 0.3}}])
    plan, q, _ = montar(b, tmp_path, formato)
    assert not fallos(q)
    assert plan["dur"] == pytest.approx(6.5, abs=0.05)


@pytest.mark.skipif(not voz._espeak(), reason="sin espeak")
def test_voz_alarga_la_escena_y_esta_sincronizada(hacer_pack, tmp_path):
    texto = "Esta frase dura bastante más de un segundo. Y esta es la segunda."
    b = hacer_pack([{"id": "a", "duration": 1, "asset": "assets/alta.png", "narration": texto},
                    {"id": "b", "duration": 2, "asset": "assets/alta.png", "narration": "Fin."}])
    plan, q, _ = montar(b, tmp_path, ajustes={**config.AJUSTES, "voz_proveedor": "espeak"})
    assert not fallos(q)
    assert plan["escenas"][0]["dur"] > 3 and plan["avisos"]
    assert [f["texto"] for f in plan["escenas"][0]["frases"]] == ["Esta frase dura bastante más de un segundo.",
                                                                 "Y esta es la segunda."]


def test_audio_propio_del_pack(hacer_pack, tmp_path):
    b = hacer_pack([{"id": "a", "duration": 2, "asset": "assets/alta.png", "narration": "Uno dos.",
                     "narration_audio": "assets/tono.wav"}])
    plan, q, _ = montar(b, tmp_path, ajustes=config.AJUSTES)
    assert not fallos(q) and plan["escenas"][0]["voz_dur"] == pytest.approx(1.2, abs=0.1)


def test_sin_ningun_sonido(hacer_pack, tmp_path):
    b = hacer_pack([{"id": "a", "duration": 1.5, "asset": "assets/alta.png"}])
    assert not fallos(montar(b, tmp_path, musica=False)[1])


def test_calidad_detecta_defectos(hacer_pack, tmp_path):
    b = hacer_pack([{"id": "a", "duration": 2, "asset": "assets/alta.png"}])
    plan, _, sal = montar(b, tmp_path)
    vz = tmp_path / "trabajo/voz.wav"
    malo = tmp_path / "m.mp4"
    EJ.ffmpeg(["-f", "lavfi", "-i", "color=black:s=540x960:r=24:d=3", "-f", "lavfi", "-i", "sine=d=3", "-af",
               "volume=30dB", "-pix_fmt", "yuv420p", malo], [malo])
    mal = {x["prueba"] for x in fallos(calidad.revisar(malo, plan, "9:16", "borrador", vz, False, EJ))}
    assert {"Duración", "Fotogramas", "Sin pantallas negras", "Audio sin saturación"} <= mal
    malo.write_bytes(sal.read_bytes()[:20000])
    assert not calidad.revisar(malo, plan, "9:16", "borrador", vz, False, EJ)["ok"]


def test_reanudar_no_repite_escenas(hacer_pack, tmp_path):
    b = hacer_pack([{"id": "a", "duration": 1, "asset": "assets/alta.png"},
                    {"id": "b", "duration": 1, "asset": "assets/ancha.jpg"}])
    montar(b, tmp_path)
    antes = {f: f.stat().st_mtime_ns for f in (tmp_path / "trabajo").glob("v0*.mp4")}
    montar(b, tmp_path)
    assert antes == {f: f.stat().st_mtime_ns for f in (tmp_path / "trabajo").glob("v0*.mp4")} and len(antes) == 5


def test_frases_y_srt():
    assert voz.frases("Costó 3.5 millones. ¿Seguro? Sí… Claro. ") == ["Costó 3.5 millones.", "¿Seguro?", "Sí…", "Claro."]
    f = {"texto": "", "a": 0, "b": 8, "palabras": voz._palabras("uno dos tres cuatro cinco seis siete ocho nueve", 0, 8)}
    plan = {"escenas": [{"voz_en": 1.0, "frases": [f]}]}
    s = subs.srt(plan)
    assert s.startswith("1\n00:00:01,000 --> 00:00:09,000\n") and len(s.splitlines()) == 4
    assert " ".join(p[0] for x in subs.bloques([f], "viral", "9:16") for p in x["palabras"]) == \
        "uno dos tres cuatro cinco seis siete ocho nueve"


def test_rotulo_no_inyecta_etiquetas():
    t = subs.ass([], "{\\p1}m 0 0", 0, 3, 0, "9:16", subs.opciones({}))
    assert not re.search(r"\{\\p1\}", t, re.I)


@pytest.mark.skipif(not voz._espeak(), reason="sin espeak")
def test_espeak_no_pierde_la_ultima_letra():
    out, _ = EJ.correr([voz._espeak(), "-q", "--ipa", "--stdin", "-v", "es-419"], entrada=b"avisar" + voz.SALTO)
    assert out.decode().strip().endswith("ɾ")


def test_kokoro_fonemas_y_limites(monkeypatch, tmp_path):
    np = pytest.importorskip("numpy")
    d = tmp_path / "kokoro"
    d.mkdir()
    simbolos = " .,?ˈˌabeiklmnopstuɾðβɣʧIAW"
    (d / "tokenizer.json").write_text(json.dumps({"model": {"vocab": {c: i + 1 for i, c in enumerate(simbolos)}}}))
    np.zeros((510, 1, 256), np.float32).tofile(d / "ef_dora.bin")
    (d / "model_quantized.onnx").write_bytes(b"x")
    monkeypatch.setattr(config, "VOCES", tmp_path)
    llamadas = []

    class Sesion:
        def run(self, _, e):
            llamadas.append(e["input_ids"][0].tolist())
            return [np.ones((1, 2400), np.float32)]

    monkeypatch.setattr(voz, "_sesion", lambda r: Sesion())
    assert voz.voces_kokoro() == ["Dora (mujer)"]
    voz._kokoro("Hay seis coches.", "Dora (mujer)", 1.0, tmp_path / "a.wav", EJ)
    ids = llamadas.pop()
    assert ids[0] == ids[-1] == 0 and {simbolos.index(c) + 1 for c in "IAʧ."} <= set(ids)
    voz._kokoro("la casa de mi tía, " * 60, "Dora (mujer)", 1.0, tmp_path / "b.wav", EJ)
    assert len(llamadas) > 1 and max(map(len, llamadas)) <= 512
