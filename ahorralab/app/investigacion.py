"""Ideas de temas desde fuentes públicas oficiales, sin scraping."""
import xml.etree.ElementTree as ET
from datetime import timedelta
from urllib.parse import urlencode

from . import banco, config, db, ia
from .red import pedir, pedir_json
from .registro import log

RSS_TENDENCIAS = "https://trends.google.com/trending/rss?geo=PE"
YT_BUSQUEDA = "https://www.googleapis.com/youtube/v3/search"


def guardar(titulo, fuente, detalle="", puntos="", producto_id=None, estado="sugerido"):
    titulo = " ".join(titulo.split())[:90]
    if not titulo:
        raise ValueError("Falta el título del tema")
    return db.ejecutar("INSERT OR IGNORE INTO temas (titulo,puntos,fuente,detalle,producto_id,estado,creado)"
                       " VALUES (?,?,?,?,?,?,?)", titulo, puntos.strip(), fuente, detalle, producto_id, estado,
                       config.marca())[1]


def cargar_banco():
    return sum(guardar(t, "banco propio", estado="listo") for t, _, _ in banco.BANCO)


def proponer_producto(producto_id):
    """Tema listo para un producto que tiene beneficios anotados."""
    p = db.fila("SELECT * FROM productos WHERE id=? AND activo=1", producto_id)
    if not p or not p["beneficios"]:
        raise ValueError("El producto necesita beneficios anotados para hacer un vídeo")
    n = db.fila("SELECT COUNT(*) n FROM temas WHERE producto_id=?", producto_id)["n"]
    return guardar(p["nombre"] + (f" ({n + 1})" if n else ""), "producto", producto_id=producto_id, estado="listo")


def _tendencias():
    cuerpo, _ = pedir(RSS_TENDENCIAS, espera=20, intentos=2)
    if b"<!DOCTYPE" in cuerpo or b"<!ENTITY" in cuerpo:
        raise ValueError("RSS con formato inesperado")
    ns = "{https://trends.google.com/trending/rss}"
    return [(i.findtext("title") or "", "Búsquedas en Perú: " + (i.findtext(ns + "approx_traffic") or "sin dato"))
            for i in ET.fromstring(cuerpo).iter("item")][:10]


def _youtube():
    desde = (config.ahora() - timedelta(days=30)).isoformat(timespec="seconds")
    r = pedir_json(YT_BUSQUEDA + "?" + urlencode({
        "part": "snippet", "q": "ahorrar dinero", "type": "video", "order": "viewCount", "regionCode": "PE",
        "relevanceLanguage": "es", "maxResults": 10, "publishedAfter": desde, "key": config.exigir("YOUTUBE_API_KEY")}),
        espera=20, intentos=2)
    return [(i["snippet"]["title"], "Vídeo popular; úsalo como inspiración, no lo copies") for i in r.get("items", [])]


def _ideas_ia():
    usados = [f["titulo"] for f in db.filas("SELECT titulo FROM temas ORDER BY id DESC LIMIT 60")]
    r = ia.generar_json("Propones temas de vídeos de ahorro doméstico para Perú. Prácticos, atemporales, "
                        "sin cifras inventadas. Títulos de hasta 45 caracteres.",
                        "Propón 10 temas distintos de estos: " + "; ".join(usados),
                        {"type": "object", "additionalProperties": False, "required": ["temas"],
                         "properties": {"temas": {"type": "array", "items": {"type": "string"}}}})
    return [(str(t), "Propuesto por la IA") for t in r["temas"]]


def investigar():
    """Consulta cada fuente por separado: si una falla, las demás siguen."""
    resultado = {"banco propio": cargar_banco()}
    fuentes = [("Google Trends PE", _tendencias, "sugerido")]
    if config.get("YOUTUBE_API_KEY"):
        fuentes.append(("YouTube PE", _youtube, "sugerido"))
    if ia.activa():
        fuentes.append(("IA", _ideas_ia, "listo"))
    for nombre, funcion, estado in fuentes:
        try:
            resultado[nombre] = sum(guardar(t, nombre, d, estado=estado) for t, d in funcion() if t.strip())
        except Exception as e:
            log.warning("Fuente %s no disponible: %s", nombre, e)
            resultado[nombre] = f"no disponible ({e})"
    return resultado


def comision_por_venta():
    """Productos ordenados por comisión estimada con los datos que registraste."""
    return db.filas("SELECT *, precio*comision_pct/100 estimada FROM productos WHERE activo=1 ORDER BY estimada DESC")
