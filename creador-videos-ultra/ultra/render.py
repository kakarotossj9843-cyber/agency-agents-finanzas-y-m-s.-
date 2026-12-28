"""Motor visual y renderizador.

Cada escena se codifica en tres piezas exactas al fotograma (entrada, cuerpo, salida) y solo se recodifican las
transiciones. El montaje final une las piezas sin recomprimir: poca RAM, una sola generación de calidad y, si el
proceso se corta, se reanuda por la pieza que faltaba.
"""
import hashlib
import json
import os
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor

from . import config, ff, pack, subs

AIRE_ANTES, AIRE_DESPUES = 0.12, 0.30  # silencio alrededor de la voz de cada escena
RETENCION_MIN = 0.5  # fracción de imagen que debe sobrevivir al recorte

LOOK = {
    "neutro": "",
    "cinematografico": "eq=contrast=1.07:saturation=1.08:gamma=0.97,"
                       "colorbalance=rs=-0.03:bs=0.05:rh=0.04:bh=-0.04",
    "calido": "eq=contrast=1.04:saturation=1.10,colorbalance=rm=0.05:bm=-0.05:rh=0.03",
    "frio": "eq=contrast=1.05:saturation=0.95,colorbalance=rm=-0.04:bm=0.06:bs=0.04",
    "documental": "eq=contrast=1.05:saturation=0.88:gamma=0.98",
    "vibrante": "eq=contrast=1.08:saturation=1.25",
}
VINETA_FILTRO = ",vignette=angle=PI/5.5"
VINETA = {"cinematografico", "documental", "frio"}


def planificar(p, voces, fps):
    """Línea de tiempo en fotogramas enteros. La voz manda: si no cabe, la escena se alarga y se anota."""
    escenas, avisos, inicio = [], [], 0
    crudas = p["escenas"]
    defecto = pack._texto(p["edicion"].get("transition_default")).lower() or "fade"

    def transicion(i):
        if i == 0 or i >= len(crudas):
            return "cut", 0
        t = crudas[i]["transition"] or defecto
        t = t if t in pack.TRANSICIONES else "fade"
        d = pack._numero(crudas[i]["editing"].get("transition_duration"), 0.5)
        return (t, 0) if t == "cut" else (t, max(4, round(min(1.5, max(0.15, d)) * fps)))

    for i, (e, v) in enumerate(zip(crudas, voces)):
        tipo, d_in = transicion(i)
        d_out = transicion(i + 1)[1]
        pedida = round((e["duration"] or 0) * fps)
        minimo = d_in + round(1.0 * fps)
        if v["dur"]:
            minimo = max(minimo, d_in + round((AIRE_ANTES + v["dur"] + AIRE_DESPUES) * fps) + 1)
        avance = max(pedida, minimo)
        if pedida and avance > pedida + fps // 2:
            avisos.append(f"{e['id']}: la narración necesita {avance / fps:.1f} s y se pidieron {e['duration']:.1f} s")
        escenas.append({
            "id": e["id"], "inicio": inicio / fps, "f0": inicio, "avance": avance, "n": avance + d_out, "d_in": d_in,
            "d_out": d_out, "transicion": tipo, "dur": avance / fps, "wav": v["wav"], "frases": v["frases"],
            "voz_rel": d_in / fps + AIRE_ANTES, "voz_en": (inicio + d_in) / fps + AIRE_ANTES, "voz_dur": v["dur"],
            "rotulo": e["on_screen_text"], "camara": e["camera"], "editing": e["editing"], "sfx": e["sfx"],
            "ambience": e.get("ambience")})
        inicio += avance
    return {"fps": fps, "cuadros": inicio, "dur": inicio / fps, "escenas": escenas, "avisos": avisos}


def _foco(ed):
    f = ed.get("focus")
    if isinstance(f, (list, tuple)) and len(f) == 2:
        return [min(1.0, max(0.0, pack._numero(x, 0.5))) for x in f], True
    return [0.5, 0.45], False


def _encuadre(w, h, W, H, ed):
    """Decide cómo llevar la imagen al formato: recorte, recorte con travelling o fondo desenfocado."""
    ar, AR = w / h, W / H
    ajuste = str(ed.get("fit", "auto")).lower()
    if ajuste in ("cover", "blur"):
        return ajuste
    if min(ar, AR) / max(ar, AR) >= RETENCION_MIN or _foco(ed)[1] and ar > AR:
        return "cover"
    return "viaje" if ar > AR else "blur"


def _camara(tipo, n, BW, BH, vw, vh, fx, fy, fuerza, viaje):
    """Filtro perspective con recorrido subpíxel: sin el temblor típico de zoompan."""
    z = 0.12 * fuerza
    p = f"(on/{max(1, n - 1)})"
    zoom, cx, cy = "1", f"{fx}", f"{fy}"
    if tipo == "zoom_out":
        zoom = f"({1 + z:.4f}-{z:.4f}*{p})"
    elif tipo.startswith("pan_"):
        zoom = f"{1 + z:.4f}"
        ida = p if tipo in ("pan_right", "pan_down") else f"(1-{p})"
        if tipo in ("pan_left", "pan_right"):
            cx = ida
        else:
            cy = ida
    elif tipo == "ken_burns":
        zoom, cx, cy = f"(1.03+{z:.4f}*{p})", f"(0.25+0.5*{p})", f"(0.65-0.3*{p})"
    elif tipo != "static":
        zoom = f"(1+{z:.4f}*{p})"
    if viaje and tipo not in ("pan_left", "pan_right"):
        cx = f"(0.22+0.56*{p})"
    aw, ah = f"({vw}/{zoom})", f"({vh}/{zoom})"
    x0, y0 = f"({BW}-{aw})*{cx}", f"({BH}-{ah})*{cy}"
    return (f"perspective=x0='{x0}':y0='{y0}':x1='{x0}+{aw}':y1='{y0}':x2='{x0}':y2='{y0}+{ah}':"
            f"x3='{x0}+{aw}':y3='{y0}+{ah}':interpolation=linear:sense=source:eval=frame")


def _par(x):
    return max(2, int(round(x / 2)) * 2)


def _codec(cal, fps, intermedio=False):
    if intermedio:
        v = ["-preset", "ultrafast", "-crf", "12"]
    else:
        _, preset, crf, _ = config.CALIDADES[cal]
        v = ["-preset", preset, "-crf", str(crf), "-profile:v", "high"]
    hilos = ["-threads", str(config.HILOS)] if config.HILOS else []
    return ["-c:v", "libx264", *v, *hilos, "-bf", "0", "-g", str(fps * 2), "-pix_fmt", "yuv420p", "-colorspace",
            "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-fps_mode", "passthrough",
            "-video_track_timescale", "90000", "-an"]


A709 = "out_color_matrix=bt709:out_range=tv"


def _huella(*partes):
    return hashlib.sha256(json.dumps(partes, sort_keys=True, default=str).encode()).hexdigest()[:14]


def _sello(ruta):
    s = ruta.stat()
    return [ruta.name, s.st_size, s.st_mtime_ns]


def a_la_vez():
    """Escenas simultáneas. FFmpeg no llena todos los núcleos con una sola, pero cada una ocupa memoria."""
    if config.ESCENAS_A_LA_VEZ:
        return max(1, min(4, config.ESCENAS_A_LA_VEZ))
    try:
        with open("/proc/meminfo") as f:
            libre = next(int(x.split()[1]) for x in f if x.startswith("MemAvailable"))
    except (OSError, StopIteration, ValueError):
        return 1
    return 2 if (os.cpu_count() or 1) >= 4 and libre > 2_200_000 else 1


class Render:
    def __init__(self, base, trabajo, plan, edicion, formato, calidad, ej, borrador=False, avisar=lambda n, parcial=False: None):
        self.base, self.dir, self.plan, self.ed = base, trabajo, plan, edicion
        self.formato, self.cal, self.ej, self.borrador, self.avisar = formato, calidad, ej, borrador, avisar
        self.fps = plan["fps"]
        self._cerrojo, self._parciales = threading.Lock(), {}
        self.W, self.H = config.medidas(formato, calidad)
        self.SS = config.CALIDADES[calidad][3]
        self.op = subs.opciones(edicion)
        look = pack._texto(edicion.get("look")).lower()
        self.look = look if look in LOOK else "cinematografico"
        self.etq = config.FORMATOS[formato][0][0]
        fuentes = trabajo / "fuentes"
        if not fuentes.is_dir():
            shutil.copytree(config.FUENTES, fuentes)

    def _avance(self, i, n, fin=False):
        with self._cerrojo:
            if fin:
                self._parciales.pop(i, None)
                self.avisar(n)
            else:
                self._parciales[i] = n
                self.avisar(sum(self._parciales.values()), parcial=True)

    def _relleno(self, i, e):
        """Fondo abstracto para borradores sin imagen."""
        s = self.dir / f"relleno_{self.etq}{i}.png"
        if not s.is_file():
            pares = [("0x0b1d33", "0x2e6f8e"), ("0x2a1026", "0xb4533a"), ("0x10261c", "0x5b8c5a"),
                     ("0x1c1638", "0x7a5ea8")]
            a, b = pares[i % 4]
            self.ej.ffmpeg(["-f", "lavfi", "-i", f"gradients=s={self.W}x{self.H}:c0={a}:c1={b}:x0=0:y0=0:"
                            f"x1={self.W}:y1={self.H}:nb_colors=2:d=1", "-frames:v", 1, s], [s])
        return s

    @staticmethod
    def _es_3d(ruta):
        return bool(re.search(r"_3d\d+_", ruta.name))

    def _fondo(self, i, e, v, entrada, n):
        """Grafo que deja en [v] el plano ya encuadrado y con movimiento, a W x H."""
        W, H, S, fps = self.W, self.H, self.SS, self.fps
        ed = e["editing"]
        look = ed.get("look") if ed.get("look") in LOOK else self.look
        color = ("," + LOOK[look]) if LOOK[look] else ""
        (fx, fy), _ = _foco(ed)
        fuerza = min(2.5, max(0.2, pack._numero(ed.get("intensity"), 1.0)))
        modo = _encuadre(v["w"], v["h"], W, H, ed)
        es_clip = entrada.suffix.lower() in config.CLIPS
        vineta = self.look in VINETA and not self._es_3d(entrada)
        fija = vineta and modo == "cover" and not es_clip  # en una foto fija se aplica una vez, no en cada fotograma
        color_fijo = VINETA_FILTRO if fija else ""
        if self._es_3d(entrada):  # su cámara ya se mueve y su luz ya está ajustada
            e, color = {**e, "camara": "static"}, ("," + LOOK[look]) if ed.get("look") in LOOK and LOOK[look] else ""
        # un clip ya trae su propio movimiento de cámara
        cam = "static" if es_clip else e["camara"] if e["camara"] in pack.CAMARAS else "zoom_in"
        BW, BH = _par(W * S), _par(H * S)
        quieta = f",loop=loop=-1:size=1:start=0,setpts=N/{fps}/TB"
        if es_clip:
            ini = max(0.0, pack._numero(ed.get("clip_start"), 0.0))
            resto = max(0.1, v["dur"] - ini)
            lento = min(1.5, max(1.0, n / fps / resto))  # algo de cámara lenta antes de congelar
            origen = (f"[0:v]trim=start={ini},setpts=(PTS-STARTPTS)*{lento:.4f},fps={fps},"
                      f"tpad=stop=-1:stop_mode=clone")
            quieta = ""
        else:
            origen = "[0:v]select='eq(n,0)'"
        g = []
        if modo == "blur":
            fw, fh = ((BW, _par(BW * v["h"] / v["w"])) if v["w"] / v["h"] > W / H else
                      (_par(BH * v["w"] / v["h"]), BH))
            g.append(f"{origen},format=rgb24{color},split[b0][f0]")
            g.append(f"[b0]scale={_par(W / 8)}:{_par(H / 8)}:force_original_aspect_ratio=increase,"
                     f"crop={_par(W / 8)}:{_par(H / 8)},gblur=sigma=6,eq=brightness=-0.12:saturation=0.9,"
                     f"scale={W}:{H}:flags=bicubic:{A709},format=yuv420p{quieta}[bg]")
            # el primer plano se mueve más que el fondo: sensación de profundidad
            g.append(f"[f0]scale={fw}:{fh}:flags=lanczos:{A709},format=yuva420p{quieta},"
                     + _camara(cam if cam != "static" else "static", n, fw, fh, fw, fh, fx, fy, fuerza * 0.6, False)
                     + f",scale={_par(fw / S)}:{_par(fh / S)}:flags=bilinear[fg]")
            g.append(f"[bg][fg]overlay=(W-w)/2:(H-h)/2:format=yuv420:shortest=0{VINETA_FILTRO if vineta else ''}[v]")
            return g
        if modo == "viaje":
            BH = H
            BW = _par(min(H * v["w"] / v["h"], W * 1.9))
            vw, vh = W, H
        else:
            vw, vh = BW, BH
        g.append(f"{origen},scale={BW}:{BH}:force_original_aspect_ratio=increase:flags=lanczos,"
                 f"crop={BW}:{BH}:(iw-ow)*{fx}:(ih-oh)*{fy},format=rgb24{color},scale={A709},format=yuv420p{color_fijo}{quieta}"
                 + ("" if cam == "static" and modo == "cover" else
                    "," + _camara(cam, n, BW, BH, vw, vh, fx, fy, fuerza, modo == "viaje"))
                 + f",scale={W}:{H}:flags=bilinear{'' if fija or not vineta else VINETA_FILTRO}[v]")
        return g

    def escena(self, i):
        """Devuelve {"in", "cuerpo", "out"} con las piezas de la escena i, reutilizando lo ya renderizado."""
        e, fps, W, H = self.plan["escenas"][i], self.fps, self.W, self.H
        cruda = self.crudas[i]
        ruta = pack.visual(self.base, cruda, self.formato)
        if ruta is None:
            if not self.borrador:
                raise pack.ErrorPack(f"{e['id']}: falta la imagen o el clip")
            ruta = self._relleno(i, e)
        frente = pack.ruta_asset(self.base, cruda.get("foreground"))
        txt = subs.ass(e["frases"], e["rotulo"], e["voz_rel"], (e["n"] - e["d_out"]) / fps, e["d_in"] / fps,
                       self.formato, self.op)
        h = _huella("v6", W, H, fps, self.cal, self.look, e["n"], e["d_in"], e["d_out"], e["camara"], e["editing"],
                    _sello(ruta), _sello(frente) if frente else 0, txt)
        pref = self.dir / f"{self.etq}{i:03d}_{h}"
        pz = {"cuerpo": pref.with_name(pref.name + "_c.mp4")}
        if e["d_in"]:
            pz["in"] = pref.with_name(pref.name + "_i.mp4")
        if e["d_out"]:
            pz["out"] = pref.with_name(pref.name + "_o.mp4")
        if all(p.is_file() for p in pz.values()):
            self._avance(i, e["n"], fin=True)
            return pz
        for viejo in self.dir.glob(f"{self.etq}{i:03d}_*"):
            viejo.unlink()
        v = dict(ff.sondear(ruta, ej=self.ej)["video"])
        v["dur"] = v["dur"] or ff.sondear(ruta, ej=self.ej)["duracion"]
        n = e["n"]
        asn = f"{self.etq}{i:03d}.ass"
        (self.dir / asn).write_text(txt, encoding="utf-8")
        g = self._fondo(i, e, v, ruta, n)
        ent = ["-i", ruta]
        final = "[v]"
        if frente:
            ent += ["-i", frente]
            z = 0.06
            BW, BH = _par(W * 1.1), _par(H * 1.1)
            g.append(f"[1:v]select='eq(n,0)',scale={BW}:{BH}:force_original_aspect_ratio=increase:flags=lanczos,"
                     f"crop={BW}:{BH},format=yuva420p,loop=loop=-1:size=1:start=0,setpts=N/{fps}/TB,"
                     f"{_camara('zoom_in', n, BW, BH, BW, BH, .5, .6, 1 + z / .12, False)},scale={W}:{H}[fr];"
                     f"[v][fr]overlay=0:0:format=yuv420[vf]")
            final = "[vf]"
        post = [f"trim=end_frame={n}", f"setpts=N/{fps}/TB"]
        post += [f"ass={asn}:fontsdir=fuentes", "format=yuv420p", "setsar=1"]
        marcas = [("in", 0, e["d_in"]), ("cuerpo", e["d_in"], n - e["d_out"]), ("out", n - e["d_out"], n)]
        marcas = [m for m in marcas if m[2] > m[1]]
        g.append(f"{final}{','.join(post)},split={len(marcas)}" + "".join(f"[p{k}]" for k in range(len(marcas))))
        sal = []
        for k, (nom, a, b) in enumerate(marcas):
            g.append(f"[p{k}]trim=start_frame={a}:end_frame={b},settb=1/{fps},setpts=N,fps={fps}[o{k}]")
            sal += ["-map", f"[o{k}]", *_codec(self.cal, fps, nom != "cuerpo"), "-frames:v", b - a, pz[nom]]
        self.ej.ffmpeg([*ent, "-filter_complex", ";".join(g), *sal], list(pz.values()), cwd=self.dir,
                       al_avanzar=lambda c: self._avance(i, min(c, n)))
        self._avance(i, n, fin=True)
        return pz

    def montar(self, crudas, audio, salida):
        """Renderiza todas las escenas, crea las transiciones y une todo con el audio."""
        self.crudas = crudas
        lista, previa = [], None
        with ThreadPoolExecutor(a_la_vez()) as hilos:
            tareas = [hilos.submit(self.escena, i) for i in range(len(self.plan["escenas"]))]
            try:
                piezas = [t.result() for t in tareas]
            except BaseException:
                hilos.shutdown(wait=False, cancel_futures=True)
                raise
        for pz, e in zip(piezas, self.plan["escenas"]):
            if e["d_in"]:
                t = pz["in"].with_name(pz["in"].stem + "_" + _huella(previa.name, e["transicion"]) + "_t.mp4")
                if not t.is_file():
                    self.ej.ffmpeg(["-i", previa, "-i", pz["in"], "-filter_complex",
                                    f"[0:v][1:v]xfade=transition={e['transicion']}:duration={e['d_in'] / self.fps:.5f}:"
                                    f"offset=0,format=yuv420p,setsar=1,settb=1/{self.fps},setpts=N,fps={self.fps}[v]", "-map", "[v]",
                                    *_codec(self.cal, self.fps), "-frames:v", e["d_in"], t], [t])
                lista.append(t)
            lista.append(pz["cuerpo"])
            previa = pz.get("out")
        txt = self.dir / f"lista_{self.etq}.txt"
        txt.write_text("".join(f"file '{p.name}'\n" for p in lista), encoding="utf-8")
        self.ej.ffmpeg(["-f", "concat", "-safe", 0, "-i", txt, "-i", audio, "-map", "0:v", "-map", "1:a", "-c", "copy",
                        "-movflags", "+faststart", "-metadata", "comment=Creador de Videos Ultra", salida], [salida])
