"""Motor de voz. Cada frase se sintetiza por separado: así su inicio y fin en el vídeo son exactos."""
import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import tempfile
import unicodedata
import wave
from pathlib import Path

from . import config, eleven, ff, pack

HZ = 48000
PAUSA_FRASE = 0.28
SALTO = b"\n"  # sin salto de línea final, eSpeak --stdin se come la última letra
LUFS_VOZ = -18.0
# Limpieza de locución: fuera los graves inútiles, menos «caja», más presencia (donde se distinguen las consonantes)
# y compresión suave para que ninguna sílaba quede por debajo de la música.
CLARIDAD = ("highpass=f=75,equalizer=f=280:t=q:w=1:g=-2,equalizer=f=3200:t=q:w=0.9:g=3,"
            "acompressor=threshold=0.09:ratio=2.5:attack=8:release=140")


class ErrorVoz(Exception):
    pass


def _espeak():
    return shutil.which("espeak-ng") or shutil.which("espeak")


def modelos_piper():
    v = [p.stem for p in config.VOCES.glob("*.onnx") if p.with_name(p.name + ".json").is_file()]
    return sorted(v, key=lambda n: (n != "es_MX-claude-high", n))  # la que mejor vocaliza, primero


def _hay(modulo):
    return importlib.util.find_spec(modulo) is not None


@functools.lru_cache(maxsize=1)
def motor_neuronal():
    """None si la voz natural puede funcionar aquí; si no, el motivo. Importa de verdad: estar instalado no basta."""
    if not _espeak():
        return "falta espeak"
    try:
        import numpy  # noqa: F401
        import onnxruntime
        onnxruntime.InferenceSession  # noqa: B018
    except Exception as e:  # noqa: BLE001 - un binario mal enlazado puede lanzar cualquier cosa
        return f"{type(e).__name__}: {str(e)[:200]}"
    return None


def motivo_robotica():
    return motor_neuronal() or (None if voces_kokoro() or modelos_piper() else "falta descargar la voz")


def proveedores(ajustes):
    """Estado real de cada proveedor en este dispositivo."""
    neuronal = motor_neuronal() is None
    return {
        "kokoro": {"nombre": "Kokoro (la más clara, sin conexión)", "coste": "gratis",
                   "disponible": neuronal and bool(voces_kokoro()), "voces": voces_kokoro()},
        "piper": {"nombre": "Piper (natural, sin conexión)", "coste": "gratis", "disponible": neuronal and bool(modelos_piper()),
                  "voces": modelos_piper()},
        "espeak": {"nombre": "eSpeak (robótica, sin conexión)", "coste": "gratis", "disponible": bool(_espeak()),
                   "voces": ["es-419", "es"]},
        "edge": {"nombre": "Edge (natural, envía el texto a Microsoft)", "coste": "gratis, servicio no oficial",
                 "disponible": bool(_hay("edge_tts") and ajustes["permitir_voz_online"]),
                 "voces": ["es-PE-AlexNeural", "es-PE-CamilaNeural", "es-MX-JorgeNeural", "es-ES-ElviraNeural"]},
        "elevenlabs": {"nombre": "ElevenLabs (la más natural, GASTA créditos)", "coste": "créditos de tu cuenta",
                       "disponible": eleven.conectada(), "voces": sorted(eleven.voces())},
        "ninguna": {"nombre": "Sin voz (solo subtítulos y música)", "coste": "gratis", "disponible": True,
                    "voces": []},
    }


def elegir(ajustes):
    pr = proveedores(ajustes)
    pedido = ajustes["voz_proveedor"]
    if pedido == "auto":
        pedido = next((p for p in ("kokoro", "piper", "espeak") if pr[p]["disponible"]), None)
        if not pedido:
            raise ErrorVoz("No hay motor de voz. Ejecuta instalar_termux.sh o elige «Sin voz» en Ajustes.")
    if pedido not in pr or not pr[pedido]["disponible"]:
        raise ErrorVoz(f"El proveedor de voz «{pedido}» no está disponible en este dispositivo.")
    voces = pr[pedido]["voces"]
    nombre = ajustes["voz_nombre"] if ajustes["voz_nombre"] in voces else (voces[0] if voces else "")
    return pedido, nombre


def frases(texto):
    partes = re.split(r"(?<=[.!?…])[\"»”)]*\s+(?=[\"«“(¿¡]*[A-ZÁÉÍÓÚÑÜ0-9])", texto.strip())
    return [p.strip() for p in partes if re.search(r"\w", p)]


_sesiones = {}


def _sesion(ruta):
    """Modelo ONNX cargado; solo se guarda el último para no llenar la memoria del teléfono."""
    import onnxruntime as ort
    if ruta not in _sesiones:
        op = ort.SessionOptions()
        op.intra_op_num_threads = config.HILOS or min(4, os.cpu_count() or 2)
        _sesiones.clear()
        _sesiones[ruta] = ort.InferenceSession(str(ruta), op, providers=["CPUExecutionProvider"])
    return _sesiones[ruta]


def _fonemas(texto, idioma, ej, *extra):
    """[(fonemas IPA de eSpeak, puntuación que los sigue)]"""
    r = []
    for trozo, signo in re.findall(r"([^,;:.!?…]+)([,;:.!?…]*)", texto):
        if re.search(r"\w", trozo):
            out, _ = ej.correr([_espeak(), "-q", "--ipa", *extra, "--stdin", "-v", idioma],
                               entrada=trozo.strip().encode() + SALTO)
            r.append((re.sub(r"\([a-z0-9-]+\)", "", " ".join(out.decode("utf-8").split())), signo[:1]))
    return r


def _guardar_onda(onda, hz, salida):
    pico = max(0.01, float(abs(onda).max()))
    with wave.open(str(salida), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(hz)
        w.writeframes((onda * (30000 / pico)).astype("<i2").tobytes())


def _piper(texto, nombre, velocidad, salida, ej):
    """Inferencia directa del modelo Piper: fonemas de eSpeak + ONNX Runtime (ambos son paquetes de Termux)."""
    import numpy as np
    modelo = config.VOCES / f"{nombre}.onnx"
    sesion = _sesion(modelo)
    conf = json.loads(modelo.with_name(modelo.name + ".json").read_text(encoding="utf-8"))
    mapa, ids = conf["phoneme_id_map"], []

    def poner(simbolo):
        for x in mapa.get(simbolo, ()):
            ids.append(x)
            ids.extend(mapa["_"])

    ids += mapa["^"] + mapa["_"]
    for fon, signo in _fonemas(texto, conf["espeak"]["voice"], ej):
        for ch in unicodedata.normalize("NFD", fon):
            poner(ch)
        poner({"…": "."}.get(signo, signo) or ",")
        poner(" ")
    del ids[-1 - len(mapa["_"]):]  # sobra el espacio final
    ids += mapa["$"]
    inf = conf["inference"]
    entrada = {"input": np.array([ids], np.int64), "input_lengths": np.array([len(ids)], np.int64),
               "scales": np.array([inf["noise_scale"], inf["length_scale"] / velocidad, inf["noise_w"]], np.float32)}
    if conf.get("num_speakers", 1) > 1:
        entrada["sid"] = np.array([0], np.int64)
    _guardar_onda(sesion.run(None, entrada)[0].squeeze(), conf["audio"]["sample_rate"], salida)


KOKORO = {"Dora (mujer)": "ef_dora", "Alex (hombre)": "em_alex"}
# diptongos y africadas que Kokoro representa con un solo símbolo (mismas reglas que su conversor, misaki)
KOKORO_SIMBOLOS = {"a^ɪ": "I", "a^ʊ": "W", "e^ɪ": "A", "o^ʊ": "O", "ɔ^ɪ": "Y", "d^ʒ": "ʤ", "d^z": "ʣ", "t^ʃ": "ʧ",
                   "t^s": "ʦ", "^": "", "-": ""}
KOKORO_MAX = 500  # el modelo admite 510 símbolos por llamada


def voces_kokoro():
    d = config.VOCES / "kokoro"
    if not all((d / x).is_file() for x in ("model_quantized.onnx", "tokenizer.json")):
        return []
    return [n for n, f in KOKORO.items() if (d / f"{f}.bin").is_file()]


def _kokoro(texto, nombre, velocidad, salida, ej):
    """Kokoro-82M en español latino: fonemas de eSpeak + ONNX Runtime."""
    import numpy as np
    d = config.VOCES / "kokoro"
    vocab = json.loads((d / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
    estilo = np.fromfile(d / f"{KOKORO[nombre]}.bin", np.float32).reshape(-1, 1, 256)
    sesion, tandas = _sesion(d / "model_quantized.onnx"), [[]]
    for fon, signo in _fonemas(texto, "es-419", ej, "--tie=^"):
        for a, b in KOKORO_SIMBOLOS.items():
            fon = fon.replace(a, b)
        ids = [vocab[c] for c in f"{fon}{signo or ','} " if c in vocab][:KOKORO_MAX]
        if len(tandas[-1]) + len(ids) > KOKORO_MAX:
            tandas.append([])
        tandas[-1] += ids
    ondas = []
    for ids in filter(None, tandas):
        ids = ids[:-1] if ids[-1] == vocab[" "] else ids
        ondas.append(sesion.run(None, {"input_ids": np.array([[0, *ids, 0]], np.int64), "style": estilo[len(ids)],
                                       "speed": np.array([velocidad], np.float32)})[0].squeeze())
    if not ondas:
        raise ErrorVoz(f"No hay nada que leer en: {texto[:60]}")
    _guardar_onda(np.concatenate(ondas), 24000, salida)


def _sintetizar(prov, nombre, texto, velocidad, salida, ej, carpeta):
    if prov == "kokoro":
        _kokoro(texto, nombre, velocidad, salida, ej)
    elif prov == "piper":
        _piper(texto, nombre, velocidad, salida, ej)
    elif prov == "espeak":
        ej.correr([_espeak(), "-v", nombre or "es-419", "-s", int(155 * velocidad), "--stdin", "-w", salida],
                  entrada=texto.encode() + SALTO)
    elif prov == "edge":
        import edge_tts
        edge_tts.Communicate(texto, nombre, rate=f"{round((velocidad - 1) * 100):+d}%").save_sync(str(salida))
    elif prov == "elevenlabs":
        eleven.sintetizar(texto, nombre, velocidad, salida, carpeta)


def nivel(ruta, ej):
    """Mide la sonoridad (LUFS) y el pico real con loudnorm, sin modificar el archivo."""
    _, t = ej.ffmpeg(["-i", ruta, "-af", "loudnorm=print_format=json", "-f", "null", "-"], nivel="info")
    d = json.loads(t[t.rindex("{"):t.rindex("}") + 1])
    return {k: float(d[k]) if d[k] not in ("-inf", "inf") else -99.0
            for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}


SIN_SILENCIO = ("silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.03,areverse,"
                "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.06,areverse")


def _palabras(texto, a, b):
    """Reparte el tiempo de la frase entre sus palabras según su longitud (estimación)."""
    ps = [p for p in texto.split() if p]
    pesos = [len(re.sub(r"\W", "", p)) + 1.5 + (3 if p[-1] in ",;:" else 0) for p in ps]
    k, t, r = (b - a) / (sum(pesos) or 1), a, []
    for p, w in zip(ps, pesos):
        r.append([p, round(t, 3), round(t + w * k, 3)])
        t += w * k
    return r


def locutar(base, escena, ajustes, carpeta, ej):
    """Devuelve {"wav", "dur", "frases": [{texto, a, b, palabras}]} para una escena; usa caché."""
    texto = escena["narration"]
    if not texto:
        return {"wav": None, "dur": 0.0, "frases": []}
    propio = pack.ruta_asset(base, escena.get("narration_audio"))
    prov, nombre = ("archivo", str(propio)) if propio else elegir(ajustes)
    vel = min(1.6, max(0.6, float(ajustes["voz_velocidad"])))
    marca = ["v2", texto, prov, nombre, vel, propio.stat().st_mtime_ns if propio else 0]
    h = hashlib.sha256(json.dumps(marca).encode()).hexdigest()[:16]
    wav, meta = carpeta / f"{h}.wav", carpeta / f"{h}.json"
    if meta.is_file():
        d = json.loads(meta.read_text(encoding="utf-8"))
        if not d["wav"] or wav.is_file():
            return d
    lista = frases(texto) or [texto]
    fr, t = [], 0.0
    if prov == "ninguna":
        for f in lista:
            d = max(1.2, len(f) / 15 / vel)
            fr.append({"texto": f, "a": t, "b": t + d, "palabras": _palabras(f, t, t + d)})
            t += d + PAUSA_FRASE
        res = {"wav": None, "dur": t - PAUSA_FRASE, "frases": fr}
    else:
        with tempfile.TemporaryDirectory(dir=carpeta) as td:
            td = Path(td)
            union = td / "union.wav"
            with wave.open(str(union), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(HZ)
                partes = [texto] if prov == "archivo" else lista
                for n, f in enumerate(partes):
                    crudo, limpio = td / f"c{n}", td / f"l{n}.wav"
                    if prov == "archivo":
                        crudo = propio
                    else:
                        _sintetizar(prov, nombre, f, vel, crudo, ej, carpeta)
                    ej.ffmpeg(["-i", crudo, "-vn", "-af", SIN_SILENCIO, "-ar", HZ, "-ac", 1, "-c:a", "pcm_s16le",
                               limpio], [limpio])
                    with wave.open(str(limpio)) as r:
                        d = r.getnframes() / HZ
                        if d < 0.08:
                            raise ErrorVoz(f"La voz salió vacía para: {f[:60]}")
                        while datos := r.readframes(HZ):
                            w.writeframes(datos)
                    if prov == "archivo":  # sin marcas propias: reparto por longitud entre las frases
                        total = sum(len(x) for x in lista)
                        for x in lista:
                            k = d * len(x) / total
                            fr.append({"texto": x, "a": t, "b": t + k, "palabras": _palabras(x, t, t + k)})
                            t += k
                    else:
                        fr.append({"texto": f, "a": t, "b": t + d, "palabras": _palabras(f, t, t + d)})
                        t += d
                        if n < len(partes) - 1:
                            w.writeframes(bytes(2 * int(PAUSA_FRASE * HZ)))
                            t += int(PAUSA_FRASE * HZ) / HZ
            limpia = td / "limpia.wav"
            nivelar = max(-20.0, min(24.0, LUFS_VOZ - nivel(union, ej)["input_i"]))
            ej.ffmpeg(["-i", union, "-af", f"volume={nivelar:.2f}dB,{CLARIDAD}", "-ar", HZ, "-c:a", "pcm_f32le",
                       limpia], [limpia])
            gan = max(-20.0, min(24.0, LUFS_VOZ - nivel(limpia, ej)["input_i"]))
            ej.ffmpeg(["-i", limpia, "-af", f"volume={gan:.2f}dB,alimiter=limit=0.89:level=0:latency=1", "-ar", HZ,
                       "-c:a", "pcm_s16le", wav], [wav])
        res = {"wav": str(wav), "dur": t, "frases": fr}
    pack.escribir_json(meta, res)
    return res
