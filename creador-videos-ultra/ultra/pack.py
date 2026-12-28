"""ULTRA PRODUCTION PACK: lectura, validación e importación segura (ZIP o JSON único de ChatGPT)."""
import json
import os
import re
import shutil
import stat
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from . import config, ff

VERSION = "1.0"
OBLIGATORIOS = ["project.json", "storyboard.json"]
RECOMENDADOS = ["creative_brief.md", "research.md", "script.md", "narration.txt", "scene_prompts.json",
                "editing_instructions.json", "quality_check.json"]
CONOCIDOS = set(OBLIGATORIOS + RECOMENDADOS + ["subtitles.srt", "creditos.json"])
MAX_ZIP = 1_500_000_000
MAX_FICHEROS = 600
MAX_ESCENAS = 200

CAMARAS = ["static", "zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "ken_burns"]
TRANSICIONES = ["cut", "fade", "fadeblack", "fadewhite", "dissolve", "slideleft", "slideright", "slideup",
                "slidedown", "smoothleft", "smoothright", "smoothup", "smoothdown", "wipeleft", "wiperight",
                "circleopen", "circleclose", "zoomin", "hblur"]
ASPECTOS = ["neutro", "cinematografico", "calido", "frio", "documental", "vibrante"]
MUSICAS = ["calma", "tension", "esperanza", "epico"]
EFECTOS = ["whoosh", "impacto", "subida", "lluvia", "viento", "mar", "latido"]

ALIAS = {
    "id": ["scene_id", "identificador"], "duration": ["duration_s", "duracion", "duración"],
    "narration": ["narracion", "narración", "voiceover"], "on_screen_text": ["texto_en_pantalla", "screen_text"],
    "asset": ["image", "imagen", "clip", "file"], "visual_prompt": ["prompt", "prompt_visual", "image_prompt"],
    "camera": ["camera_movement", "movimiento_camara", "camara"], "transition": ["transicion", "transición"],
    "sfx": ["efectos", "sound_effects"], "ambience": ["ambiente"], "search_query": ["busqueda", "búsqueda"], "video_prompt": ["prompt_video"], "world3d": ["mundo3d", "escena3d"], "editing": ["edicion", "edición"],
}


class ErrorPack(Exception):
    pass


def nombre_seguro(n):
    n = unicodedata.normalize("NFKD", os.path.basename(str(n).replace("\\", "/"))).encode("ascii", "ignore").decode()
    n = re.sub(r"[^A-Za-z0-9._-]+", "_", n).strip("._-")
    return n[-100:] or "archivo"


def leer_json(ruta, defecto=None):
    if not ruta.is_file():
        return defecto
    try:
        return json.loads(ruta.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ErrorPack(f"{ruta.name} no es un JSON válido: {e}") from None


def escribir_json(ruta, d):
    tmp = ruta.with_name(ruta.name + ".part")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)


def _numero(v, defecto):
    try:
        x = float(v)
        return x if x == x and abs(x) < 1e6 else defecto
    except (TypeError, ValueError):
        return defecto


def _texto(v):
    if isinstance(v, dict):
        v = v.get("text") or v.get("texto") or ""
    return re.sub(r"\s+", " ", str(v)).strip() if v is not None else ""


def _dicc(v):
    return v if isinstance(v, dict) else {}


def _escena(cruda, i):
    if not isinstance(cruda, dict):
        raise ErrorPack(f"La escena {i + 1} de storyboard.json no es un objeto")
    e = dict(cruda)
    for clave, otros in ALIAS.items():
        for o in otros:
            if clave not in e and o in e:
                e[clave] = e[o]
    e["id"] = nombre_seguro(e.get("id") or f"s{i + 1:02d}")
    e["duration"] = _numero(e.get("duration"), 0.0)
    for k in ("narration", "on_screen_text", "visual_prompt"):
        e[k] = _texto(e.get(k))
    e["editing"] = _dicc(e.get("editing"))
    for k in ("camera", "transition"):
        v = e.get(k)
        if isinstance(v, dict):
            e["editing"] = {**{f"{k}_{a}": b for a, b in v.items() if a != "type"}, **e["editing"]}
            v = v.get("type")
        e[k] = re.sub(r"[\s-]+", "_", str(v or "").strip().lower())
    e["transition"] = e["transition"].replace("_", "")
    sfx = e.get("sfx") or []
    e["sfx"] = [x for x in (sfx if isinstance(sfx, list) else [sfx]) if x]
    return e


def cargar(base):
    """Une todos los ficheros del pack en una sola estructura normalizada."""
    base = Path(base)
    for n in OBLIGATORIOS:
        if not (base / n).is_file():
            raise ErrorPack(f"Falta el archivo obligatorio {n}")
    proyecto = leer_json(base / "project.json")
    story = leer_json(base / "storyboard.json")
    crudas = story if isinstance(story, list) else _dicc(story).get("scenes") or _dicc(story).get("escenas")
    if not isinstance(proyecto, dict):
        raise ErrorPack("project.json debe ser un objeto JSON")
    if not isinstance(crudas, list) or not crudas:
        raise ErrorPack("storyboard.json no contiene ninguna escena en «scenes»")
    if len(crudas) > MAX_ESCENAS:
        raise ErrorPack(f"Demasiadas escenas ({len(crudas)}); el máximo es {MAX_ESCENAS}")
    edicion = _dicc(leer_json(base / "editing_instructions.json", {}))
    prompts = leer_json(base / "scene_prompts.json", {})
    if isinstance(prompts, dict) and isinstance(prompts.get("scenes"), (list, dict)):
        prompts = prompts["scenes"]
    if isinstance(prompts, list):
        prompts = {str(p.get("id") or p.get("scene_id")): p for p in prompts if isinstance(p, dict)}
    por_escena = edicion.get("scenes") or {}
    if isinstance(por_escena, list):
        por_escena = {str(p.get("id") or p.get("scene_id")): p for p in por_escena if isinstance(p, dict)}
    escenas = []
    for i, c in enumerate(crudas):
        e = _escena(c, i)
        p = _dicc(prompts).get(e["id"])
        if not e["visual_prompt"] and p:
            e["visual_prompt"] = _texto(p.get("prompt") or p.get("visual_prompt") if isinstance(p, dict) else p)
        extra = _dicc(_dicc(por_escena).get(e["id"]))
        e["editing"] = {**{k: v for k, v in extra.items() if k not in ("id", "scene_id")}, **e["editing"]}
        escenas.append(e)
    return {"proyecto": proyecto, "escenas": escenas, "edicion": edicion}


def ruta_asset(base, valor):
    """Ruta real de un recurso dentro de assets/, o None. Nunca sale de la carpeta del pack."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    limpio = PurePosixPath(valor.replace("\\", "/"))
    partes = [p for p in limpio.parts if p not in ("/", ".", "..")]
    if partes and partes[0] == "assets":
        partes = partes[1:]
    if not partes:
        return None
    raiz = (Path(base) / "assets").resolve()
    for candidata in (raiz.joinpath(*partes), raiz / nombre_seguro(partes[-1])):
        r = candidata.resolve()
        if r.is_file() and raiz in r.parents:
            return r
    return None


def visual(base, escena, formato):
    """Recurso visual de una escena para un formato, con reserva en el genérico y en el del otro formato."""
    propio, otro = ("asset_vertical", "asset_horizontal") if formato == "9:16" else ("asset_horizontal",
                                                                                 "asset_vertical")
    for campo in (propio, "asset", otro):
        r = ruta_asset(base, escena.get(campo))
        if r:
            return r
    return None


def _palabras(t):
    return re.findall(r"\w+", t.lower())


def validar(base, formatos=("9:16", "16:9"), sondear=True):
    """Informe {errores, faltan, avisos}. `errores` impide seguir; `faltan` son recursos por aportar."""
    base = Path(base)
    r = {"errores": [], "faltan": [], "avisos": [], "escenas": 0, "duracion": 0}
    try:
        p = cargar(base)
    except ErrorPack as e:
        r["errores"].append(str(e))
        return r
    r["escenas"] = len(p["escenas"])
    r["duracion"] = round(sum(e["duration"] for e in p["escenas"]), 2)
    for n in RECOMENDADOS:
        if not (base / n).is_file():
            r["avisos"].append(f"No viene {n} (opcional)")
    vistos, sondeados = set(), {}

    def revisar(ruta, clases, donde):
        if ruta.suffix.lower() not in clases:
            r["errores"].append(f"{donde}: {ruta.name} no es de un tipo admitido")
        elif sondear and ruta not in sondeados:
            try:
                s = sondeados[ruta] = ff.verificar(ruta)
                if clases is not config.AUDIOS and not s["video"] or clases is config.AUDIOS and not s["audio"]:
                    raise ff.ErrorFF("sin contenido reproducible")
            except ff.ErrorFF as e:
                sondeados[ruta] = None
                r["errores"].append(f"{donde}: {ruta.name} está dañado o no se puede leer ({str(e)[-120:]})")

    for e in p["escenas"]:
        i = e["id"]
        if i in vistos:
            r["errores"].append(f"Identificador de escena repetido: {i}")
        vistos.add(i)
        if e["duration"] <= 0 and not e["narration"]:
            r["errores"].append(f"{i}: necesita duración o narración")
        if e["duration"] > 120:
            r["errores"].append(f"{i}: dura {e['duration']:.0f} s; divide la escena (máximo 120 s)")
        if e["camera"] and e["camera"] not in CAMARAS:
            r["avisos"].append(f"{i}: cámara «{e['camera']}» desconocida, se usará zoom_in")
        if e["transition"] and e["transition"] not in TRANSICIONES:
            r["avisos"].append(f"{i}: transición «{e['transition']}» desconocida, se usará fade")
        for campo in ("asset", "asset_vertical", "asset_horizontal", "foreground", "narration_audio"):
            if e.get(campo) and not ruta_asset(base, e[campo]):
                if campo == "narration_audio" or campo == "foreground":
                    r["faltan"].append({"escena": i, "campo": campo, "archivo": str(e[campo])})
                else:
                    r["avisos"].append(f"{i}: no está el archivo {e[campo]}")
        if any(visual(base, e, f) is None for f in formatos):
            r["faltan"].append({"escena": i, "campo": "asset", "archivo": str(e.get("asset") or ""),
                                "prompt": e["visual_prompt"]})
        for campo in ("asset", "asset_vertical", "asset_horizontal"):
            ruta = ruta_asset(base, e.get(campo))
            if ruta:
                revisar(ruta, config.IMAGENES | config.CLIPS, i)
        if ruta_asset(base, e.get("foreground")):
            revisar(ruta_asset(base, e["foreground"]), config.IMAGENES, i)
        if ruta_asset(base, e.get("narration_audio")):
            revisar(ruta_asset(base, e["narration_audio"]), config.AUDIOS, i)
        for x in e["sfx"] + ([e["ambience"]] if e.get("ambience") else []):
            n = x if isinstance(x, str) else _dicc(x).get("asset") or _dicc(x).get("name")
            if n in EFECTOS:
                continue
            if ruta_asset(base, n):
                revisar(ruta_asset(base, n), config.AUDIOS, i)
            else:
                r["avisos"].append(f"{i}: efecto «{n}» no disponible, se omitirá")
    musica = _dicc(p["edicion"].get("music"))
    if musica.get("asset"):
        if ruta_asset(base, musica["asset"]):
            revisar(ruta_asset(base, musica["asset"]), config.AUDIOS, "música")
        else:
            r["avisos"].append(f"No está la música {musica['asset']}; se usará la integrada")
    objetivo = _numero(p["proyecto"].get("duration_s") or p["proyecto"].get("duration"), 0)
    if objetivo and r["duracion"] and abs(r["duracion"] - objetivo) > max(3, objetivo * 0.1):
        r["avisos"].append(f"Las escenas suman {r['duracion']:.0f} s y el objetivo es {objetivo:.0f} s")
    if (base / "narration.txt").is_file():
        libre = _palabras((base / "narration.txt").read_text(encoding="utf-8", errors="replace"))
        if libre != _palabras(" ".join(e["narration"] for e in p["escenas"])):
            r["avisos"].append("narration.txt no coincide con el storyboard; se usa el texto del storyboard")
    return r


def _reemplazar(nuevo, destino, historial):
    """Cambia el pack actual por el nuevo y guarda el anterior: nunca se pisa un original."""
    destino, historial = Path(destino), Path(historial)
    if destino.exists() and any(destino.iterdir()):
        historial.mkdir(parents=True, exist_ok=True)
        n = 1 + max([int(d.name[1:]) for d in historial.iterdir() if re.fullmatch(r"v\d+", d.name)], default=0)
        os.replace(destino, historial / f"v{n}")
    elif destino.exists():
        destino.rmdir()
    os.replace(nuevo, destino)


def importar_zip(zip_ruta, destino, historial, trabajo):
    trabajo = Path(trabajo)
    shutil.rmtree(trabajo, ignore_errors=True)
    (trabajo / "assets").mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_ruta) as z:
            infos = [i for i in z.infolist() if not i.is_dir() and "__MACOSX" not in i.filename]
            if len(infos) > MAX_FICHEROS:
                raise ErrorPack("El ZIP tiene demasiados archivos")
            total = sum(i.file_size for i in infos)
            if total > MAX_ZIP or total > shutil.disk_usage(trabajo).free * 0.8:
                raise ErrorPack("El ZIP descomprimido no cabe o supera 1,5 GB")
            raices = [PurePosixPath(i.filename).parent for i in infos
                      if PurePosixPath(i.filename).name == "project.json"]
            if not raices:
                raise ErrorPack("El ZIP no contiene project.json")
            raiz = min(raices, key=lambda q: len(q.parts))
            permitidos = config.IMAGENES | config.CLIPS | config.AUDIOS
            for i in infos:
                q = PurePosixPath(i.filename)
                if ".." in q.parts or q.is_absolute() or stat.S_ISLNK(i.external_attr >> 16):
                    raise ErrorPack(f"Ruta no permitida en el ZIP: {i.filename}")
                if raiz != PurePosixPath(".") and raiz not in q.parents:
                    continue
                rel = q.relative_to(raiz)
                if len(rel.parts) == 1 and rel.name in CONOCIDOS:
                    fin = trabajo / rel.name
                elif rel.parts[0] == "assets" and rel.suffix.lower() in permitidos:
                    fin = trabajo.joinpath("assets", *[nombre_seguro(x) for x in rel.parts[1:]])
                else:
                    continue
                fin.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as a, open(fin, "wb") as b:
                    resto = i.file_size
                    while trozo := a.read(1 << 20):
                        resto -= len(trozo)
                        if resto < 0:
                            raise ErrorPack("ZIP manipulado: tamaño real distinto del declarado")
                        b.write(trozo)
        cargar(trabajo)
        _reemplazar(trabajo, destino, historial)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as e:
        raise ErrorPack(f"El ZIP está dañado o no es compatible: {e}") from None
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)


def extraer_json(texto):
    """Acepta la respuesta de ChatGPT tal cual: con o sin ``` y con texto alrededor."""
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", texto, re.S)
    crudo = m.group(1) if m else texto[texto.find("{"):texto.rfind("}") + 1]
    if not crudo:
        raise ErrorPack("No encuentro ningún JSON en el texto pegado")
    try:
        d = json.loads(crudo)
    except ValueError as e:
        raise ErrorPack(f"El JSON pegado está incompleto o mal formado: {e}") from None
    if not isinstance(d, dict):
        raise ErrorPack("El JSON pegado debe ser un objeto")
    return d


def importar_json(d, destino, historial, trabajo):
    """Expande el «pack en un solo JSON» a los ficheros estándar, conservando los recursos ya subidos."""
    trabajo, destino = Path(trabajo), Path(destino)
    if not isinstance(d.get("project"), dict):
        raise ErrorPack("Falta la sección «project» en el JSON")
    story = d.get("storyboard") if d.get("storyboard") is not None else {"scenes": d.get("scenes")}
    shutil.rmtree(trabajo, ignore_errors=True)
    trabajo.mkdir(parents=True)
    try:
        escribir_json(trabajo / "project.json", d["project"])
        escribir_json(trabajo / "storyboard.json", story)
        for clave in ("scene_prompts", "editing_instructions", "quality_check"):
            if d.get(clave) is not None:
                escribir_json(trabajo / f"{clave}.json", d[clave])
        for clave, n in (("creative_brief", "creative_brief.md"), ("research", "research.md"),
                         ("script", "script.md"), ("narration", "narration.txt")):
            if d.get(clave) is not None:
                v = d[clave]
                (trabajo / n).write_text(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        cargar(trabajo)
        if (destino / "assets").is_dir():
            shutil.copytree(destino / "assets", trabajo / "assets")
            if (destino / "creditos.json").is_file():
                shutil.copy2(destino / "creditos.json", trabajo / "creditos.json")
        else:
            (trabajo / "assets").mkdir()
        _reemplazar(trabajo, destino, historial)
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)


def asignar_asset(base, escena_id, campo, archivo):
    """Enlaza un recurso con su escena. Un `asset` general sustituye también a los específicos de cada formato."""
    asignar_varios(base, escena_id, {campo: archivo})


def fijar(base, escena_id, campos):
    """Cambia campos de una escena en storyboard.json sin tocar los demás."""
    ruta = Path(base) / "storyboard.json"
    story = leer_json(ruta)
    escenas = story if isinstance(story, list) else story.get("scenes") or story.get("escenas")
    for i, e in enumerate(escenas):
        if _escena(e, i)["id"] == escena_id:
            if "asset" in campos:
                e.pop("asset_vertical", None)
                e.pop("asset_horizontal", None)
            e.update(campos)
            escribir_json(ruta, story)
            return
    raise ErrorPack(f"No existe la escena {escena_id}")


def asignar_varios(base, escena_id, nombres):
    fijar(base, escena_id, {campo: f"assets/{archivo}" for campo, archivo in nombres.items()})


def exportar_zip(base, salida):
    base = Path(base)
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(base.rglob("*")):
            if f.is_file() and not f.name.endswith(".part"):
                z.write(f, f.relative_to(base).as_posix())


def encargo(tema, duracion, titulo="", flow=False):
    """Texto listo para pegar en ChatGPT. Es el único «puente» que existe hoy: lo copia el usuario.

    Con `flow`, cada escena lleva un prompt de vídeo para Google Flow y no se piden imágenes a ChatGPT."""
    n = max(5, round(duracion / 5.5))
    ejemplo = {
        "project": {"pack_version": VERSION, "title": titulo or tema, "topic": tema, "language": "es",
                    "duration_s": duracion, "formats": ["9:16", "16:9"]},
        "creative_brief": "Concepto, público, tono y dirección artística",
        "research": "Datos comprobados con sus fuentes (URL)",
        "script": "Guion completo en Markdown",
        "storyboard": {"scenes": [{
            "id": "s01", "duration": 6, "narration": "Frase exacta que dirá la voz.",
            "on_screen_text": "TEXTO CORTO", "visual_prompt": "Prompt detallado de la imagen", "search_query": "Piura flood | flooded street",
            "asset": "assets/s01.png", "camera": "zoom_in", "transition": "fade",
            "sfx": ["impacto"], "ambience": "lluvia", "editing": {"intensity": 1.0, "focus": [0.5, 0.4]}}]},
        "editing_instructions": {
            "look": "cinematografico", "music": {"builtin": "tension", "volume_db": 0},
            "subtitles": {"style": "viral", "highlight_color": "#FFD400"}},
        "quality_check": {"checks": ["Qué debo revisar en el vídeo terminado"]},
    }
    if flow:
        visual = """- "video_prompt" en TODAS las escenas: en inglés, entre 30 y 60 palabras, para un generador de vídeo. Di qué se mueve, \
cómo se mueve la cámara, lugar, luz y encuadre, en un solo plano continuo, sin diálogos ni texto. Una sola acción por clip.
"""
        final = "No generes imágenes: los clips se harán después en Google Flow. Responde solo con el JSON."
        ejemplo["storyboard"]["scenes"][0]["video_prompt"] = "Prompt detallado del clip"
        del ejemplo["storyboard"]["scenes"][0]["asset"]
    else:
        visual = f"""- "world3d" (opcional): si la escena encaja con uno de estos mundos 3D animados, añádelo y no generes su imagen. Ejemplo: \
{{"type": "oceano", "hora": "noche"}}. Tipos: oceano (barco), fondo_marino (cable, ancla), globo (lugares: [[lat, lon]], \
rutas: [[[lat, lon], [lat, lon]]]), montanas (nieve), ciudad (inundada, lluvia), desierto, playa, espacio (anillos, color), particulas (color). \
Los extras son true o false; todos admiten hora (dia, atardecer, noche) y tormenta.
- "clip": true en las 4 escenas donde más importe el movimiento, incluida la primera. En ellas añade "video_prompt": en \
inglés, qué se mueve, cómo se mueve la cámara, lugar y luz, en un solo plano y sin diálogos.
"""
        final = """Después del JSON, genera las imágenes una a una y en orden, con el nombre s01, s02, s03… Mantén el mismo estilo en \
todas, sin texto dentro de la imagen y con el sujeto centrado. Hazlas verticales; si puedes, haz también una versión \
horizontal de cada una."""
    return f"""Eres el director creativo de CREADOR DE VÍDEOS ULTRA. Prepara el paquete creativo completo de este vídeo:

TEMA: {tema}
DURACIÓN: {duracion} segundos (unas {n} escenas; la narración total debe rondar {round(duracion * 2.3)} palabras)
IDIOMA: español. Calidad cinematográfica con gancho viral en los 3 primeros segundos.

Investiga el tema y comprueba los datos con fuentes. No inventes cifras, citas ni testimonios.

Responde con UN SOLO bloque de código JSON con esta estructura exacta (los valores son ejemplos):

```json
{json.dumps(ejemplo, ensure_ascii=False, indent=2)}
```

Reglas:
- "narration" es el texto literal que se locuta. Escribe las siglas y cifras como deban leerse.
- La primera frase es el gancho: el dato o la imagen más fuerte, sin saludo ni «en este vídeo». Da datos concretos y \
deja una pregunta abierta que se resuelva más adelante. Termina sin despedidas largas.
- Frases de 8 a 15 palabras, una idea en cada una, con palabras de uso común: se entienden mejor en un móvil.
- Cambia de imagen cada 4 a 7 segundos y alterna planos generales, medios y de detalle.
- La suma de "duration" debe dar {duracion}. Calcula 2,3 palabras por segundo.
- "search_query": dos o tres búsquedas en inglés separadas por | para encontrar una foto real en Wikimedia Commons, de \
la más concreta a la más general. Máximo 3 palabras cada una: lugares y objetos, nunca estilo ni emociones.
- "visual_prompt": en inglés, entre 30 y 60 palabras: sujeto, lugar, acción, luz y encuadre. Repite en todas las escenas \
los mismos rasgos de personajes y lugares.
{visual}- "on_screen_text": máximo 6 palabras, o vacío.
- camera: {", ".join(CAMARAS)}
- transition (entrada a la escena): {", ".join(TRANSICIONES)}
- look: {", ".join(ASPECTOS)}
- music.builtin: {", ".join(MUSICAS)}
- sfx y ambience: {", ".join(EFECTOS)} (o vacío)
- focus es el punto importante de la imagen, [x, y] de 0 a 1.

{final}
"""
