"""Creación y revisión de guiones."""
import json
import re

from . import afiliados, banco, config, db, ia
from .registro import log

MARCA = "AHORRALAB"
AVISO_AFILIADO = "Publicidad: enlace de afiliado. Si compras, puedo recibir una comisión sin costo extra para ti."
CTA = "Sigue a Ahorralab para más ideas de ahorro."
ETIQUETAS = ["#AHORRALAB", "#ahorro", "#finanzaspersonales", "#Peru"]

_TXT = {"type": "string"}
ESQUEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["titulo", "gancho", "puntos", "cta", "descripcion", "hashtags"],
    "properties": {
        "titulo": _TXT, "gancho": _TXT, "cta": _TXT, "descripcion": _TXT,
        "puntos": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["titulo", "texto"],
            "properties": {"titulo": _TXT, "texto": _TXT}}},
        "hashtags": {"type": "array", "items": _TXT}},
}
SISTEMA = """Escribes guiones de vídeos verticales de 30 a 45 segundos para AHORRALAB, una marca peruana de ahorro.
Español peruano claro y cercano, de tú. Entre 3 y 4 puntos; cada texto, una o dos frases cortas para leer en voz alta.
titulo: hasta 45 caracteres. gancho: una frase de hasta 14 palabras. titulo de cada punto: 2 a 4 palabras.
Reglas estrictas:
- Usa solo los datos que recibes. No inventes precios, descuentos, porcentajes, estadísticas, stock ni testimonios.
- No prometas ingresos ni resultados. No des asesoría financiera, legal ni médica personalizada.
- No digas que probaste el producto. Sin emojis en los textos hablados."""


def _con_puntos(titulo, gancho, puntos, descripcion):
    return {"titulo": titulo, "gancho": gancho, "cta": CTA, "descripcion": descripcion,
            "puntos": [{"titulo": t, "texto": x} for t, x in puntos], "hashtags": list(ETIQUETAS)}


def _lineas(texto):
    return [l.strip() for l in texto.splitlines() if l.strip()]


def _plantilla(tema, producto):
    for titulo, gancho, puntos in banco.BANCO:
        if titulo == tema["titulo"]:
            return _con_puntos(titulo, gancho, puntos, f"{gancho} Guarda este vídeo y pruébalo esta semana.")
    puntos = []
    for i, linea in enumerate(_lineas(tema["puntos"] or (producto["beneficios"] if producto else ""))[:4], 1):
        corto, _, largo = linea.partition(":")
        puntos.append((corto, largo.strip()) if largo.strip() else (f"Punto {i}", linea))
    if not puntos:
        raise ValueError(f"«{tema['titulo']}» no tiene puntos: escríbelos o configura una IA")
    gancho = f"Mira esto antes de comprar {producto['nombre']}." if producto else tema["titulo"]
    if producto and producto["precio"]:
        puntos.append(("Precio", f"Al {producto['precio_fecha']} costaba {producto['precio']:.2f} soles. "
                       "Confirma el precio actual en el enlace."))
    return _con_puntos(tema["titulo"], gancho, puntos, gancho)


def _con_ia(tema, producto):
    datos = {"tema": tema["titulo"], "puntos_propuestos": _lineas(tema["puntos"])}
    if producto:
        datos["producto"] = {c: producto[c] for c in ("nombre", "precio", "precio_fecha", "beneficios")}
        datos["nota"] = "Es contenido de afiliado. Si mencionas el precio, di la fecha y que puede cambiar."
    return ia.generar_json(SISTEMA, json.dumps(datos, ensure_ascii=False), ESQUEMA)


def validar(guion):
    """Normaliza la estructura y falla si el guion no se puede producir."""
    def corto(valor, maximo):
        valor = re.sub(r"\s+", " ", str(valor)).strip()
        if not valor:
            raise ValueError("El guion tiene un texto vacío")
        if len(valor) > maximo:
            raise ValueError(f"Texto demasiado largo ({len(valor)} > {maximo}): {valor[:40]}…")
        return valor
    puntos = guion["puntos"]
    if not isinstance(puntos, list) or not 1 <= len(puntos) <= 5:
        raise ValueError("El guion debe tener entre 1 y 5 puntos")
    return {
        "titulo": corto(guion["titulo"], 90), "gancho": corto(guion["gancho"], 140),
        "puntos": [{"titulo": corto(p["titulo"], 45), "texto": corto(p["texto"], 320)} for p in puntos],
        "cta": corto(guion["cta"], 160), "descripcion": corto(guion["descripcion"], 1200),
        "hashtags": ["#" + re.sub(r"\W", "", str(h)) for h in guion["hashtags"] if re.sub(r"\W", "", str(h))][:8],
    }


def _cifras(texto):
    return {n.replace(",", ".").rstrip("0").rstrip(".") if re.search(r"[.,]", n) else n
            for n in re.findall(r"\d+(?:[.,]\d+)?", texto)}


def revisar(guion, tema, producto):
    """Avisos para la persona que aprueba. No sustituye su revisión."""
    texto = " ".join([guion["titulo"], guion["gancho"], guion["cta"], guion["descripcion"]]
                     + [p["titulo"] + " " + p["texto"] for p in guion["puntos"]])
    datos = tema["titulo"] + " " + tema["puntos"]
    if producto:
        datos += f" {producto['nombre']} {producto['beneficios']} {producto['precio'] or ''} {producto['precio_fecha'] or ''}"
    avisos = []
    nuevas = _cifras(texto) - _cifras(datos)
    if nuevas:
        avisos.append("Cifras que no están en tus datos: " + ", ".join(sorted(nuevas)))
    if re.search(r"garantiza|gana dinero|dinero fácil|sin riesgo|100 ?% seguro|hazte rico|cura ", texto, re.I):
        avisos.append("Contiene una promesa que las plataformas suelen sancionar")
    if re.search(r"\b(lo probé|yo lo uso|me funcionó)\b", texto, re.I):
        avisos.append("Afirma una experiencia personal con el producto")
    return avisos


def crear_pieza(tema_id):
    """Convierte un tema en una pieza con guion. Devuelve su id."""
    tema = db.fila("SELECT * FROM temas WHERE id=?", tema_id)
    if not tema or tema["estado"] in ("usado", "descartado"):
        raise ValueError("Ese tema no existe o ya se usó")
    producto = afiliados.obtener(tema["producto_id"]) if tema["producto_id"] else None
    del_banco = any(tema["titulo"] == b[0] for b in banco.BANCO)
    avisos = []
    if ia.activa() and not del_banco:
        try:
            guion = validar(_con_ia(tema, producto))
        except Exception as e:
            if not tema["puntos"] and not (producto and producto["beneficios"]):
                raise
            log.warning("IA no disponible, se usa plantilla: %s", e)
            avisos.append(f"Hecho con plantilla porque la IA falló: {e}")
            guion = validar(_plantilla(tema, producto))
    else:
        guion = validar(_plantilla(tema, producto))
    if not del_banco:
        avisos += revisar(guion, tema, producto)
    with db.abrir() as con:
        cur = con.execute("INSERT INTO piezas (tema_id,producto_id,titulo,guion,avisos,creado) VALUES (?,?,?,?,?,?)",
                          (tema_id, tema["producto_id"], guion["titulo"], json.dumps(guion, ensure_ascii=False),
                           "\n".join(avisos), config.marca()))
        con.execute("UPDATE temas SET estado='usado' WHERE id=?", (tema_id,))
        return cur.lastrowid


def texto_publicacion(pieza, plataforma):
    guion = json.loads(pieza["guion"])
    partes = [guion["descripcion"]]
    if pieza["producto_id"]:
        producto = afiliados.obtener(pieza["producto_id"])
        enlace = afiliados.enlace(producto, pieza["id"])
        # En TikTok e Instagram los enlaces del texto no se pueden pulsar.
        partes.insert(0, AVISO_AFILIADO)
        partes.append("Enlace en mi perfil." if plataforma in ("tiktok", "instagram") else f"Enlace: {enlace}")
    partes.append(" ".join(guion["hashtags"] + (["#publicidad"] if pieza["producto_id"] else [])))
    return "\n\n".join(partes)
