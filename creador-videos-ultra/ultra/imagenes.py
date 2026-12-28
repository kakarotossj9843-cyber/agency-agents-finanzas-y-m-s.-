"""Imágenes automáticas y gratuitas: fotos reales con licencia libre de Wikimedia Commons.

Solo sale del dispositivo la búsqueda (unas pocas palabras por escena), y solo si el usuario lo elige al producir.
"""
import html
import json
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config, ff, pack, tresd

API = "https://commons.wikimedia.org/w/api.php"
MINIATURA = "https://commons.wikimedia.org/w/thumb.php"
AGENTE = "CreadorVideosUltra/0.2 (aplicacion personal; peticiones de una en una)"
MAX_BYTES = 40_000_000
CREDITOS = "creditos.json"
# Permiten reutilizar y adaptar. Quedan fuera las que no permiten obras derivadas o uso comercial.
LICENCIA_OK = re.compile(r"^(cc0|public domain|pd|cc by(-sa)? \d|cc-by(-sa)?-\d|no restrictions)", re.I)
# Escaneados y gráficos que el buscador mezcla con las fotos
NO_FOTO = re.compile(r"\b(stamps?|colnect|maps?|mapa|logo|escudo|coat of arms|flag|bandera|diagram|chart|poster|cartel|"
                     r"newspaper|book|page|scan|screenshot|plano|croquis|banknote|coin)\b", re.I)
VACIAS = set("""a al ante con contra de del desde el ella en entre es esta este la las lo los más mas muy no o para pero por
que se sin sobre su sus un una unas unos y ya como cuando donde the of and in on with at to from by for an is
imagen foto fotografía fotografia plano escena vista estilo cinematográfico cinematografico cinematográfica cinematic
realista realistic ultra detallado detallada detailed iluminación iluminacion lighting luz light vertical horizontal
calidad alta high quality 4k 8k hd hyperrealistic photorealistic shot view style dramatic dramático dramática
crear crea haz documental vídeo video""".split())


class SinRed(Exception):
    pass


def _pedir(url, ej, limite, intentos=4):
    """GET educado: respeta Retry-After y se puede cancelar."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    for n in range(1, intentos + 1):
        ej.comprobar()
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                datos = r.read(limite + 1)
            if len(datos) > limite:
                raise SinRed("el archivo es demasiado grande")
            return datos
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or n == intentos:
                raise SinRed(f"Wikimedia respondió {e.code}") from None
            pausa = min(60, max(3 * n, int(pack._numero(e.headers.get("Retry-After"), 0)) + 1))
        except (OSError, ValueError) as e:
            if n == intentos:
                raise SinRed(f"no hay conexión con Wikimedia ({e})") from None
            pausa = 2 * n
        if ej.cancelado.wait(pausa):
            ej.comprobar()


def _claves(texto, n):
    vistas = []
    for p in re.findall(r"[^\W\d_]{3,}|\d{4}", texto or ""):
        if p.lower() not in VACIAS and p.lower() not in [v.lower() for v in vistas]:
            vistas.append(p)
    return " ".join(vistas[:n])


def consultas(escena, proyecto):
    """De la búsqueda más precisa a la más general."""
    tema = _claves(pack._texto(proyecto.get("topic")) or pack._texto(proyecto.get("title")), 3)
    v = escena.get("search_query")
    propias = [pack._texto(x)[:80] for x in (v if isinstance(v, list) else str(v or "").split("|"))][:4]
    lista = [*propias, _claves(escena["visual_prompt"], 4), _claves(escena["visual_prompt"], 2),
             _claves(escena["on_screen_text"], 3), tema, " ".join(tema.split()[:2])]
    return list(dict.fromkeys(q for q in lista if q))


def _limpio(v):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(v or "")))).strip()[:160]


def buscar(consulta, ej):
    """Candidatas ordenadas por relevancia: fotos JPEG, grandes y con licencia libre."""
    url = API + "?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 30,
        "gsrsearch": f"{consulta} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": 1920, "iiextmetadatafilter": "LicenseShortName|Artist"})
    for pausa in (4, 12, 0):  # los errores de la API llegan con código 200: no son «cero resultados»
        d = json.loads(_pedir(url, ej, 5_000_000))
        if "error" not in d:
            break
        if not pausa:
            raise SinRed("el buscador de Wikimedia está saturado; prueba dentro de unos minutos")
        if ej.cancelado.wait(pausa):
            ej.comprobar()
    r = []
    for p in sorted(d.get("query", {}).get("pages", {}).values(), key=lambda x: x.get("index", 0)):
        i = (p.get("imageinfo") or [{}])[0]
        m = i.get("extmetadata") or {}
        lic = _limpio((m.get("LicenseShortName") or {}).get("value"))
        w, h = i.get("width") or 0, i.get("height") or 0
        if i.get("mime") != "image/jpeg" or min(w, h) < 700 or max(w, h) > 3 * min(w, h) or not LICENCIA_OK.match(lic) \
                or NO_FOTO.search(p["title"].replace("_", " ")):
            continue
        r.append({"titulo": p["title"].removeprefix("File:"), "licencia": lic, "w": w, "h": h,
                  "autor": _limpio((m.get("Artist") or {}).get("value")) or "autor no indicado",
                  "pagina": i.get("descriptionurl") or "", "url": i.get("thumburl") or i.get("url") or ""})
    return r


def _descargar(c, ej):
    """Descarga a un temporal y comprueba que es una imagen de verdad."""
    urls = [c["url"]] if urllib.parse.urlparse(c["url"]).hostname in ("upload.wikimedia.org",
                                                                      "commons.wikimedia.org") else []
    ancho = next((x for x in (1920, 1280, 960) if x < c["w"]), None)
    if ancho:
        urls.append(MINIATURA + "?" + urllib.parse.urlencode({"f": c["titulo"], "w": ancho}))
    ultimo = SinRed("sin dirección de descarga")
    for u in urls:
        try:
            datos = _pedir(u, ej, MAX_BYTES, intentos=3)
        except SinRed as e:
            ultimo = e
            continue
        with tempfile.NamedTemporaryFile(dir=config.TMP, suffix=".jpg", delete=False) as f:
            f.write(datos)
        try:
            ff.verificar(f.name)
            return Path(f.name)
        except ff.ErrorFF as e:
            Path(f.name).unlink(missing_ok=True)
            ultimo = SinRed(f"imagen dañada ({str(e)[-80:]})")
    raise ultimo


def creditos(base):
    d = pack.leer_json(Path(base) / CREDITOS, {})
    return d if isinstance(d, dict) else {}


def anotar(base, escena_id, ficha, vistas=None):
    reg = creditos(base)
    reg.setdefault("escenas", {})[escena_id] = ficha
    if vistas is not None:
        reg["vistas"] = sorted(vistas)
    pack.escribir_json(Path(base) / CREDITOS, reg)


def conseguir(base, escena, proyecto, ej):
    """Busca, descarga y enlaza una foto para la escena. Devuelve su ficha, o None si no hay ninguna adecuada.

    No repite fotos en el proyecto ni vuelve a ofrecer una ya cambiada: llamarla otra vez da «otra foto».
    """
    base = Path(base)
    vistas = set(creditos(base).get("vistas", []))
    fallo = None
    for q in consultas(escena, proyecto):
        for c in [x for x in buscar(q, ej) if x["titulo"] not in vistas][:4]:
            vistas.add(c["titulo"])
            try:
                tmp = _descargar(c, ej)
            except SinRed as e:
                fallo = e
                continue
            (base / "assets").mkdir(exist_ok=True)
            k, n = 1, f"{escena['id']}_foto.jpg"
            while (base / "assets" / n).exists():
                k += 1
                n = f"{escena['id']}_foto{k}.jpg"
            shutil.move(tmp, base / "assets" / n)
            pack.asignar_asset(base, escena["id"], "asset", n)
            ficha = {"archivo": f"assets/{n}", "titulo": c["titulo"], "autor": c["autor"], "licencia": c["licencia"],
                     "pagina": c["pagina"], "busqueda": q}
            anotar(base, escena["id"], ficha, vistas)
            return ficha
        if ej.cancelado.wait(1):
            ej.comprobar()
    if fallo:
        raise fallo
    return None


def texto_creditos(base, escenas):
    """Créditos de las fotos que siguen en uso, listos para la descripción del vídeo."""
    fichas = creditos(base).get("escenas", {})
    l, ia, tierra, clip, mov, meta = [], False, False, False, False, False
    for e in escenas:
        f = fichas.get(e["id"])
        usados = {e.get("asset"), e.get("asset_vertical"), e.get("asset_horizontal")}
        usados |= {g["foto"] for g in pack._dicc(e.get("foto3d")).values() if g["clip"] in usados}
        tierra = tierra or tresd.mundo(e)[0] == "globo" and any(re.search(r"_3d\d", str(x)) for x in usados)
        clip = clip or any("_clipia" in str(x) for x in usados)
        meta = meta or any("_clipmuse" in str(x) for x in usados)
        mov = mov or any("_mov" in str(x) for x in usados)
        if f and f.get("ia"):
            ia = ia or bool(usados & set(f["archivos"]))
        elif f and f["archivo"] in usados:
            l.append(f"- {f['titulo']}, de {f['autor']} ({f['licencia']}). {f['pagina']}")
    t = "Fotografías de Wikimedia Commons, recortadas y con ajustes de color:\n" + "\n".join(l) + "\n" if l else ""
    t += "Mapa de la Tierra: NASA.\n" if tierra else ""
    t += "Contiene vídeos creados con inteligencia artificial (Google Gemini Omni).\n" if clip else ""
    t += "Contiene vídeos creados con inteligencia artificial (Meta Muse Video).\n" if meta else ""
    t += "Contiene fotos animadas con inteligencia artificial.\n" if mov else ""
    return t + ("Contiene imágenes creadas con inteligencia artificial (FLUX.2).\n" if ia else "")
