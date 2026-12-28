"""Escenas 3D programadas. Las dibuja con WebGL el navegador que abre el panel (en el teléfono usa su chip gráfico) y
las envía fotograma a fotograma; aquí se calcula cuánto dura cada una y se convierten en clips exactos."""
import re
import threading
import unicodedata

from . import config, db, ff, pack, proyectos, render, voz

MUNDOS = {
    "fondo_marino": r"submarin|fondo (?:marino|del mar|oceanico)|cables?\b|anclas?\b|undersea|underwater|seabed|seafloor|anchor",
    "oceano": r"\bmar(?:es)?\b|ocean|barcos?\b|buques?\b|\bolas\b|naveg|puerto|costa\b|playa|\bships?\b|\bsea\b|waves?\b|coast|beach",
    "ciudad": r"ciudad|calles?\b|edificio|avenida|urban|inunda|\bcity\b|streets?\b|building|skyline|flood",
    "globo": r"\bmundo\b|mundial|global|continente|pais(?:es)?\b|\bmapa\b|planeta tierra|\bearth\b|\bglobe\b|world|\bmap\b",
    "montanas": r"montan|\bandes\b|cordillera|sierra|cerros?\b|valle|mountain|valley|glaciar|glacier",
    "espacio": r"espacio exterior|galaxia|estrellas?\b|planetas?\b|cosmos|universo|galax|\bspace\b|planets?\b|nebula|universe",
    "particulas": r"abstract"}
SI_NO = ("barco", "tormenta", "lluvia", "cable", "ancla", "inundada", "nieve", "anillos", "submarino")
_recibidos, _cerrojo = {}, threading.Lock()


def _puntos(v):
    r = []
    for q in v if isinstance(v, list) else []:
        if isinstance(q, (list, tuple)) and len(q) >= 2:
            la, lo = pack._numero(q[0], 999), pack._numero(q[1], 999)
            if abs(la) <= 90 and abs(lo) <= 180:
                r.append([la, lo])
    return r[:12]


def mundo(escena):
    """(tipo, parámetros) que pide el paquete en «world3d», o (None, {})."""
    d = escena.get("world3d")
    d = {"type": d} if isinstance(d, str) else pack._dicc(d)
    tipo = str(d.get("type") or d.get("tipo") or "").strip().lower()
    if tipo not in MUNDOS:
        return None, {}
    p = {k: d[k] for k in SI_NO if isinstance(d.get(k), bool)}
    if d.get("hora") in ("dia", "atardecer", "noche"):
        p["hora"] = d["hora"]
    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(d.get("color"))):
        p["color"] = d["color"]
    if lug := _puntos(d.get("lugares")):
        p["lugares"] = lug
    if rutas := [r for r in map(_puntos, d["rutas"] if isinstance(d.get("rutas"), list) else []) if len(r) > 1]:
        p["rutas"] = rutas[:12]
    return tipo, p


def proponer(escena, tipo=None):
    """Elige el mundo y su ambiente por las palabras de la escena."""
    t = " ".join((escena["visual_prompt"], escena["narration"], escena["on_screen_text"])).lower()
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    if not tipo:
        votos = {k: len(re.findall(v, t)) for k, v in MUNDOS.items()}
        tipo = max(votos, key=votos.get) if any(votos.values()) else "particulas"
    d = {"type": tipo}
    if re.search(r"torment|lluvi|storm|\brain", t):
        d["tormenta"] = True
    for hora, voces in (("noche", r"noche|nocturn|night"), ("atardecer", r"atardecer|amanecer|sunset|sunrise|dawn|dusk"),
                        ("dia", r"de dia|mediodia|daylight|sunny|soleado")):
        if re.search(voces, t):
            d["hora"] = hora
            break
    if tipo == "ciudad" and re.search(r"inunda|flood", t):
        d["inundada"] = True
    if tipo == "fondo_marino" and re.search(r"\banclas?\b|anchor", t):
        d["ancla"] = True
    if tipo == "montanas" and re.search(r"nieve|nevad|snow|glacia", t):
        d["nieve"] = True
    return d


def plan(pid, calidad, formatos, ej, escena=None, tipo=None, excluir=()):
    """Lista de clips por dibujar, con sus fotogramas exactos. Sintetiza antes la voz, que es la que fija el tiempo."""
    proyectos.libre(pid)
    carpeta, aj = proyectos.carpeta(pid), db.ajustes()
    base, cvoz = carpeta / "pack", carpeta / "trabajo" / "voz"
    p = pack.cargar(base)
    if escena and escena not in {e["id"] for e in p["escenas"]}:
        raise proyectos.NoExiste("La escena no existe")
    pendientes = []
    for i, e in enumerate(p["escenas"]):
        if escena and e["id"] != escena or e["id"] in excluir:
            continue
        pedido = mundo(e)[0]
        faltan = [f for f in formatos if escena or not (
            pack.ruta_asset(base, e.get(f"asset_{config.FORMATOS[f][0]}")) or pack.ruta_asset(base, e.get("asset"))
            or not pedido and pack.visual(base, e, f))]
        if not faltan:
            continue
        if not pedido or tipo and tipo != pedido:
            e["world3d"] = proponer(e, tipo)
            pack.fijar(base, e["id"], {"world3d": e["world3d"]})
        pendientes.append((i, e, faltan))
    if not pendientes:
        return {"fps": aj["fps"], "clips": []}
    cvoz.mkdir(parents=True, exist_ok=True)
    voces = [voz.locutar(base, e, aj, cvoz, ej) for e in p["escenas"]]
    tiempo = render.planificar(p, voces, int(aj["fps"]))["escenas"]
    clips = []
    for i, e, faltan in pendientes:
        t, par = mundo(e)
        for f in faltan:
            w, h = config.medidas(f, calidad)
            clips.append({"escena": e["id"], "lado": config.FORMATOS[f][0], "tipo": t, "params": par, "w": w, "h": h,
                          "n": tiempo[i]["n"], "semilla": i + 1})
    return {"fps": int(aj["fps"]), "clips": clips}


def _temporal(pid, escena, lado):
    base = proyectos.carpeta(pid) / "pack"
    if lado not in ("vertical", "horizontal") or escena not in {e["id"] for e in pack.cargar(base)["escenas"]}:
        raise ValueError("Escena o formato no válido")
    d = proyectos.carpeta(pid) / "trabajo" / "3d"
    d.mkdir(parents=True, exist_ok=True)
    return base, d / f"{escena}_{lado}.mjpeg"


def anadir(pid, escena, lado, desde, n, datos):
    """Añade `n` fotogramas JPEG seguidos. El orden se comprueba: un hueco descuadraría el vídeo."""
    _, tmp = _temporal(pid, escena, lado)
    if not datos.startswith(b"\xff\xd8\xff") or n < 1:
        raise ValueError("Los fotogramas no son válidos")
    with _cerrojo:
        if desde and _recibidos.get(tmp) != desde:
            raise ValueError("Se perdieron fotogramas; vuelve a dibujar la escena")
        with open(tmp, "ab" if desde else "wb") as f:
            f.write(datos)
        _recibidos[tmp] = desde + n


def cerrar(pid, escena, lado, total, fps, ej):
    """Convierte los fotogramas en un clip y lo enlaza con la escena."""
    proyectos.libre(pid)
    base, tmp = _temporal(pid, escena, lado)
    if not 0 < total <= 60 * 130 or fps not in (24, 25, 30) or _recibidos.get(tmp) != total:
        raise ValueError("Faltan fotogramas; vuelve a dibujar la escena")
    (base / "assets").mkdir(exist_ok=True)
    k = 1
    while (base / "assets" / f"{escena}_3d{k}_{lado}.mp4").exists():
        k += 1
    sal = base / "assets" / f"{escena}_3d{k}_{lado}.mp4"
    ej.ffmpeg(["-f", "mjpeg", "-framerate", fps, "-i", tmp, "-vf", f"scale={render.A709},format=yuv420p",
               "-frames:v", total, "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, "-g", fps, "-bf", 0,
               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-an",
               sal], [sal])
    if abs(ff.sondear(sal)["duracion"] - total / fps) > 0.6 / fps:
        sal.unlink()
        raise ValueError("El clip 3D salió incompleto; vuelve a dibujar la escena")
    pack.asignar_varios(base, escena, {f"asset_{lado}": sal.name})
    _recibidos.pop(tmp, None)
    tmp.unlink(missing_ok=True)
    proyectos.tocar(pid)
    return sal.name
