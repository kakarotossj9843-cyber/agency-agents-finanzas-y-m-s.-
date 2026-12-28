"""Genera ejemplos/demo_pack.zip: un pack completo de 60 s con ilustraciones propias (requiere Pillow y numpy).

No hace falta ejecutarlo para usar el programa; el ZIP ya viene hecho.
"""
import io
import json
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ultra.pack import VERSION  # noqa: E402

W, H = 1200, 1600
rng = np.random.default_rng(7)


def cielo(*colores):
    ys = np.linspace(0, 1, H)
    pos = np.linspace(0, 1, len(colores))
    c = np.stack([np.interp(ys, pos, [x[i] for x in colores]) for i in range(3)], 1)
    a = np.repeat(c[:, None, :], W, 1) + rng.normal(0, 1.6, (H, W, 1))
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def brillo(im, x, y, r, color, fuerza=1.0):
    p = 4
    yy, xx = np.mgrid[0:H // p, 0:W // p]
    d = np.exp(-(((xx * p - x) ** 2 + (yy * p - y) ** 2) / (2 * r * r))) * 255 * fuerza
    m = Image.fromarray(d.clip(0, 255).astype("uint8")).resize((W, H), Image.BICUBIC)
    im.paste(Image.new("RGB", (W, H), color), (0, 0), m)


def cordillera(im, y0, alto, color, semilla, rugosidad=1.0):
    r = np.random.default_rng(semilla)
    xs = np.arange(0, W + 8, 8)
    y = sum(np.sin(xs / W * math.pi * f + r.uniform(0, 6)) * alto / f ** 1.05 * rugosidad for f in (1.3, 2.7, 5.1, 11, 23, 47))
    ImageDraw.Draw(im).polygon([(0, H)] + [(int(x), int(y0 - v)) for x, v in zip(xs, y)] + [(W, H)], fill=color)


def reflejo(im, horizonte, x, color, ancho=260):
    d = ImageDraw.Draw(im, "RGBA")
    for _ in range(900):
        t = rng.random() ** 1.4
        y = horizonte + t * (H - horizonte)
        lx = x + rng.normal(0, ancho * (0.25 + t))
        l = 8 + 90 * t * rng.random()
        d.line([(lx - l, y), (lx + l, y)], fill=(*color, int(150 * (1 - t * 0.6) * rng.random())), width=int(1 + 5 * t))


def mar(im, y, arriba, abajo):
    g = np.linspace(0, 1, H - y)[:, None, None]
    a = np.array(arriba) * (1 - g) + np.array(abajo) * g
    im.paste(Image.fromarray(np.repeat(a, W, 1).clip(0, 255).astype("uint8")), (0, y))


def estrellas(im, n, hasta):
    d = ImageDraw.Draw(im, "RGBA")
    for _ in range(n):
        x, y, r = rng.random() * W, rng.random() ** 1.3 * hasta, rng.choice([1, 1, 1, 2, 3])
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 235, int(rng.uniform(70, 255))))


def nubes(im, y, color, n, alfa=60):
    capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    for _ in range(n):
        x, yy, l = rng.random() * W, rng.normal(y, 110), rng.uniform(120, 420)
        d.ellipse([x - l, yy - l * 0.13, x + l, yy + l * 0.13], fill=(*color, alfa))
    capa = capa.resize((W // 4, H // 4)).filter(ImageFilter.GaussianBlur(7)).resize((W, H))
    im.paste(capa, (0, 0), capa)


def barco(im, x, y, s, color):
    d = ImageDraw.Draw(im)
    d.polygon([(x - 90 * s, y), (x + 100 * s, y), (x + 70 * s, y + 32 * s), (x - 66 * s, y + 32 * s)], fill=color)
    d.line([(x, y), (x, y - 190 * s)], fill=color, width=max(2, int(6 * s)))
    d.polygon([(x + 8 * s, y - 180 * s), (x + 8 * s, y - 16 * s), (x + 88 * s, y - 16 * s)], fill=color)
    d.polygon([(x - 8 * s, y - 150 * s), (x - 8 * s, y - 16 * s), (x - 62 * s, y - 16 * s)], fill=color)


def escenas():
    im = cielo((8, 10, 34), (18, 28, 74), (60, 58, 110)); estrellas(im, 700, 1050); brillo(im, 600, 1250, 330, (150, 110, 150), .6)
    cordillera(im, 1230, 70, (22, 24, 56), 1); cordillera(im, 1370, 90, (10, 11, 28), 2); yield im
    im = cielo((24, 40, 92), (190, 104, 110), (255, 184, 110)); brillo(im, 620, 950, 260, (255, 226, 170)); nubes(im, 520, (255, 170, 140), 26)
    cordillera(im, 1010, 90, (120, 66, 92), 3); cordillera(im, 1180, 100, (66, 38, 66), 4); cordillera(im, 1400, 90, (26, 18, 38), 5); yield im
    im = cielo((70, 140, 200), (170, 215, 235), (250, 236, 205)); brillo(im, 760, 420, 170, (255, 252, 230)); nubes(im, 640, (255, 255, 255), 30, 90)
    mar(im, 930, (70, 150, 180), (8, 48, 84)); reflejo(im, 930, 760, (255, 255, 240)); barco(im, 520, 1010, 1.25, (34, 30, 44)); yield im
    im = cielo((22, 28, 40), (64, 76, 92), (104, 112, 118)); nubes(im, 300, (18, 22, 32), 60, 120); nubes(im, 560, (40, 48, 60), 40, 100)
    mar(im, 1000, (48, 62, 74), (8, 14, 22)); d = ImageDraw.Draw(im, "RGBA")
    x, y = 700, 330
    for g, a in ((22, 40), (10, 110), (4, 255)):
        r = np.random.default_rng(3); px, py = x, y
        while py < 1000:
            nx, ny = px + r.normal(-6, 38), py + r.uniform(30, 70); d.line([(px, py), (nx, min(ny, 1000))], fill=(225, 235, 255, a), width=g); px, py = nx, ny
    for _ in range(1500):
        x, y = rng.random() * W * 1.1, rng.random() * H; l = rng.uniform(18, 60); d.line([(x, y), (x - l * .25, y + l)], fill=(200, 215, 230, 70), width=2)
    barco(im, 470, 1060, 1.0, (8, 10, 16)); yield im
    im = cielo((50, 98, 160), (255, 196, 140), (255, 226, 176)); d = ImageDraw.Draw(im, "RGBA")
    capa = Image.new("RGBA", (W, H), (0, 0, 0, 0)); a = ImageDraw.Draw(capa)
    for k, c in enumerate([(235, 70, 70), (250, 150, 60), (250, 220, 90), (90, 190, 110), (70, 130, 220), (130, 90, 190)]):
        r = 640 - k * 24; a.arc([600 - r, 1040 - r, 600 + r, 1040 + r], 180, 360, fill=(*c, 125), width=25)
    capa = capa.filter(ImageFilter.GaussianBlur(5)); im.paste(capa, (0, 0), capa)
    cordillera(im, 1040, 60, (70, 110, 110), 9); cordillera(im, 1190, 70, (44, 92, 72), 10); cordillera(im, 1390, 60, (20, 50, 42), 11); yield im
    im = cielo((44, 22, 78), (214, 74, 92), (255, 170, 80)); brillo(im, 600, 990, 420, (255, 150, 70), .8)
    ImageDraw.Draw(im).ellipse([440, 780, 760, 1100], fill=(255, 226, 150)); mar(im, 1000, (226, 110, 80), (40, 18, 56))
    reflejo(im, 1000, 600, (255, 220, 150), 120); barco(im, 690, 1050, .9, (30, 14, 40)); yield im
    im = cielo((5, 7, 26), (14, 24, 62), (30, 60, 96)); estrellas(im, 900, 1000); brillo(im, 830, 380, 190, (120, 140, 190), .55)
    ImageDraw.Draw(im).ellipse([740, 290, 920, 470], fill=(246, 242, 222)); mar(im, 1040, (26, 52, 86), (4, 8, 22)); reflejo(im, 1040, 830, (240, 238, 215), 70)
    cordillera(im, 1500, 60, (4, 6, 16), 14); yield im


GUION = [
    (8, "Antes de que salga el sol, la costa guarda silencio. Pero algo está a punto de cambiar.", "UN DÍA EN LA COSTA", "zoom_in", "cut", ["subida"], "viento"),
    (8, "La primera luz cruza las montañas y pinta el cielo de naranja.", "AMANECER", "pan_up", "fade", [], None),
    (9, "Los pescadores ya están lejos de la orilla. Conocen el mar, y saben que nunca hay que darlo por seguro.", "MAR ADENTRO", "ken_burns", "smoothleft", ["whoosh"], "mar"),
    (9, "De pronto, el viento gira. Las nubes se cierran, y la tormenta cae sin avisar.", "LA TORMENTA", "zoom_in", "fadewhite", ["impacto"], "lluvia"),
    (9, "Pero toda tormenta termina. Y cuando el agua se retira, la tierra vuelve a respirar.", "LA CALMA", "zoom_out", "dissolve", [], None),
    (8, "Al caer la tarde, el último barco regresa a casa.", "EL REGRESO", "zoom_in", "circleopen", ["whoosh"], "mar"),
    (9, "Mañana todo volverá a empezar. ¿Y tú? ¿Cuándo fue la última vez que miraste el mar?", "MAÑANA, OTRA VEZ", "pan_right", "fadeblack", [], "mar"),
]

FOCO_Y = (0.75, 0.6, 0.5, 0.55, 0.5, 0.65, 0.35)


def main():
    ims, esc = [], []
    for i, (im, (d, n, t, cam, tr, fx, amb)) in enumerate(zip(escenas(), GUION), 1):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=88)
        ims.append((f"assets/s{i:02d}.jpg", b.getvalue()))
        esc.append({"id": f"s{i:02d}", "duration": d, "narration": n, "on_screen_text": t, "asset": f"assets/s{i:02d}.jpg",
                    "visual_prompt": f"Ilustración de paisaje, escena «{t.lower()}»", "camera": cam, "transition": tr,
                    "sfx": fx, "ambience": amb,
                    # el barco del «mar adentro» se deja con fondo desenfocado en horizontal, para mostrar ese modo
                    "editing": {} if i == 3 else {"fit": "cover", "focus": [0.5, FOCO_Y[i - 1]]}})
    js = lambda d: json.dumps(d, ensure_ascii=False, indent=2)  # noqa: E731
    nar = "\n\n".join(e["narration"] for e in esc)
    textos = {
        "project.json": js({"pack_version": VERSION, "title": "Un día en la costa", "topic": "Un día en la costa (demostración)",
                            "language": "es", "duration_s": 60, "formats": ["9:16", "16:9"]}),
        "creative_brief.md": "# Un día en la costa\n\nPieza de demostración. Relato poético, sin datos reales.\n",
        "research.md": "# Investigación\n\nNo aplica: es ficción y no contiene afirmaciones comprobables.\n",
        "script.md": "# Guion\n\n" + nar + "\n", "narration.txt": nar + "\n", "storyboard.json": js({"scenes": esc}),
        "scene_prompts.json": js({e["id"]: e["visual_prompt"] for e in esc}),
        "editing_instructions.json": js({"look": "cinematografico", "music": {"builtin": "esperanza", "volume_db": 0},
                                         "subtitles": {"style": "viral", "highlight_color": "#FFD400"}, "scenes": {}}),
        "quality_check.json": js({"checks": ["La tormenta debe sentirse como el punto de tensión"]}),
    }
    with zipfile.ZipFile(Path(__file__).with_name("demo_pack.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for n, t in textos.items():
            z.writestr(n, t)
        for n, b in ims:
            z.writestr(n, b)


main()
