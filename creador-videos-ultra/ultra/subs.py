"""Motor de subtítulos: SRT global y ASS por escena (rótulos + subtítulos con palabra resaltada)."""
import re

LIENZO = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
# caracteres y palabras por bloque, según estilo y formato
BLOQUE = {("viral", "9:16"): (24, 4), ("viral", "16:9"): (34, 6),
          ("clasico", "9:16"): (46, 9), ("clasico", "16:9"): (76, 14)}


def _t_ass(s):
    c = max(0, round(s * 100))
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def _t_srt(s):
    m = max(0, round(s * 1000))
    return f"{m // 3600000:02d}:{m // 60000 % 60:02d}:{m // 1000 % 60:02d},{m % 1000:03d}"


def _limpio(t):
    return t.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def _color(hexa, defecto="#FFD400"):
    h = hexa if isinstance(hexa, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", hexa) else defecto
    return f"&H{h[5:7]}{h[3:5]}{h[1:3]}&".upper().replace("&H", "&H00", 1)


def bloques(frases, estilo, formato):
    """Agrupa palabras en bloques cortos sin mezclar frases. Devuelve [{a, b, palabras}]."""
    maxc, maxp = BLOQUE[(estilo, formato)]
    r = []
    for f in frases:
        actual, largo, grupos = [], 0, []
        for p in f["palabras"]:
            if actual and (largo + 1 + len(p[0]) > maxc or len(actual) >= maxp or
                           (len(actual) >= maxp // 2 and actual[-1][0][-1] in ",;:")):
                grupos.append(actual)
                actual, largo = [], 0
            actual.append(p)
            largo += len(p[0]) + (1 if largo else 0)
        if actual:
            if grupos and len(actual) == 1 and len(actual[0][0]) < 9 and len(grupos[-1]) > 1:
                actual.insert(0, grupos[-1].pop())  # evita dejar una palabra corta suelta
            grupos.append(actual)
        r += [{"a": g[0][1], "b": g[-1][2], "palabras": g} for g in grupos]
    for x, y in zip(r, r[1:]):
        if 0 < y["a"] - x["b"] < 0.4:
            x["b"] = y["a"]
    return r


def opciones(edicion):
    s = edicion.get("subtitles") if isinstance(edicion.get("subtitles"), dict) else {}
    estilo = "clasico" if str(s.get("style", "")).lower() in ("clasico", "clásico", "classic") else "viral"
    pos = str(s.get("position", "")).lower()
    return {"estilo": estilo, "color": _color(s.get("highlight_color")),
            "pos": "centro" if pos in ("center", "centro", "middle") else "abajo",
            "activo": s.get("enabled", True) is not False}


def ass(frases, rotulo, inicio_voz, dur, d_in, formato, op):
    """ASS de una escena; los tiempos son relativos al primer fotograma del clip."""
    w, h = LIENZO[formato]
    vert = formato == "9:16"
    tam = (112 if vert else 88) if op["estilo"] == "viral" else (74 if vert else 60)
    margen = (h // 2 - tam if op["pos"] == "centro" else (430 if vert else 90))
    largo = len(rotulo)
    grande = (190 if vert else 170) if largo <= 14 else (150 if vert else 140) if largo <= 28 else (110 if vert else 100)
    est = "Style: {},{},{},&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,0,0,0,0,100,100,{},0,1,{},{},{},{},{},{},1"
    lineas = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0",
              "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "", "[V4+ Styles]",
              "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
              "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
              "MarginL, MarginR, MarginV, Encoding",
              est.format("Sub", "Poppins ExtraBold", tam, 0, 6, 2, 2, 90, 90, margen),
              est.format("Rotulo", "Anton", grande, 2, 5, 4, 8, 90, 90, 250 if vert else 110),
              "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    if rotulo:
        a, b = d_in + 0.1, max(d_in + 0.6, min(dur - 0.1, d_in + max(3.0, largo / 9)))
        lineas.append(f"Dialogue: 1,{_t_ass(a)},{_t_ass(b)},Rotulo,,0,0,0,,"
                      f"{{\\fad(180,220)\\fscx88\\fscy88\\t(0,260,\\fscx100\\fscy100)}}{_limpio(rotulo).upper()}")
    if op["activo"]:
        for x in bloques(frases, op["estilo"], formato):
            ps = x["palabras"]
            if op["estilo"] == "clasico":
                lineas.append(f"Dialogue: 0,{_t_ass(x['a'] + inicio_voz)},{_t_ass(x['b'] + inicio_voz)},Sub,,0,0,0,,"
                              + _limpio(" ".join(p[0] for p in ps)))
                continue
            for i in range(len(ps)):
                a = ps[i][1] if i else x["a"]
                b = ps[i + 1][1] if i + 1 < len(ps) else x["b"]
                txt = " ".join(f"{{\\1c{op['color']}}}{_limpio(p[0])}{{\\1c&H00FFFFFF&}}" if j == i else _limpio(p[0])
                               for j, p in enumerate(ps))
                lineas.append(f"Dialogue: 0,{_t_ass(a + inicio_voz)},{_t_ass(b + inicio_voz)},Sub,,0,0,0,,{txt}")
    return "\n".join(lineas) + "\n"


def cues(plan):
    """Subtítulos globales [(a, b, texto)] en tiempo de vídeo."""
    return [(x["a"] + e["voz_en"], x["b"] + e["voz_en"], " ".join(p[0] for p in x["palabras"]))
            for e in plan["escenas"] for x in bloques(e["frases"], "clasico", "16:9")]


def srt(plan):
    r = []
    for n, (a, b, t) in enumerate(cues(plan), 1):
        if len(t) > 42:
            corte = min((m.start() for m in re.finditer(" ", t)), key=lambda i: abs(i - len(t) / 2), default=None)
            if corte:
                t = t[:corte] + "\n" + t[corte + 1:]
        r.append(f"{n}\n{_t_srt(a)} --> {_t_srt(b)}\n{t}\n")
    return "\n".join(r)
