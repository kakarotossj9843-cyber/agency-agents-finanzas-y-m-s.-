"""Panel local. Solo escucha en 127.0.0.1 y no necesita dependencias."""
import json
import re
import secrets
import threading
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from . import afiliados, config, copias, db, finanzas, guiones, ia, investigacion, publicaciones, tareas, voz, youtube
from .registro import limpiar, log

FICHA = secrets.token_urlsafe(24)
MENU = [("/", "Inicio"), ("/fabrica", "Fábrica"), ("/productos", "Productos"),
        ("/publicaciones", "Calendario"), ("/ingresos", "Ingresos")]
NOMBRES = {"tiktok": "TikTok", "facebook": "Facebook", "instagram": "Instagram", "youtube": "YouTube"}
WEBS = {"tiktok": "https://www.tiktok.com/upload", "facebook": "https://www.facebook.com/",
        "instagram": "https://www.instagram.com/", "youtube": "https://studio.youtube.com/"}
ESTADOS = {"pendiente": "Falta aprobar", "lista": "Lista para publicar", "subiendo": "Subida sin confirmar",
           "subida_privada": "Subida en privado", "publicada": "Publicada"}
DESCARGAS = {"video.mp4": "video/mp4", "miniatura.jpg": "image/jpeg", "miniatura_youtube.jpg": "image/jpeg",
             "subtitulos.srt": "text/plain; charset=utf-8"}
CSS = """
@font-face{font-family:Poppins;src:url(/fuente/medium);font-weight:500}
@font-face{font-family:Poppins;src:url(/fuente/bold);font-weight:700}
:root{--f:#f3f5f0;--s:#fff;--t:#14281f;--g:#54675d;--l:#d3dbd3;--v:#0f5c45;--o:#ffc83d;--r:#a32727;color-scheme:light}
@media(prefers-color-scheme:dark){:root{--f:#101a16;--s:#192620;--t:#eef4ee;--g:#a5b7ac;--l:#33463c;--v:#5fcba3;--r:#ff9b91;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--f);color:var(--t);font:500 16px/1.5 Poppins,sans-serif}
header{background:#0f5c45;color:#fff6e0}header div,main{max-width:860px;margin:auto;padding:14px 16px}
header b{color:#ffc83d;font-size:20px}nav{display:flex;flex-wrap:wrap;gap:2px;margin-top:8px}
nav a{color:inherit;text-decoration:none;padding:10px 8px;border-radius:8px;font-size:14px}
nav a[aria-current]{background:#ffc83d;color:#0b2e24;font-weight:700}
h1{font-size:26px;line-height:1.2;margin:16px 0}h2{font-size:19px;margin:32px 0 10px}h3{font-size:16px;margin:0}
a{color:var(--v)}p{margin:6px 0}.g{color:var(--g);font-size:14px}
.f{background:var(--s);border:1px solid var(--l);border-radius:10px;padding:14px;margin:10px 0;overflow-wrap:anywhere}
.n{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}.n .f{margin:0}
.n strong{display:block;font-size:23px;line-height:1.3}
.a{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
button,.b{font:700 15px Poppins,sans-serif;min-height:44px;padding:9px 16px;border:1px solid var(--l);border-radius:8px;background:transparent;color:var(--t);text-decoration:none;cursor:pointer;display:inline-flex;align-items:center}
button.p{background:var(--o);border-color:var(--o);color:#0b2e24}
:focus-visible{outline:3px solid var(--v);outline-offset:2px}
label{display:block;margin:10px 0;font-size:14px}input,textarea,select{font:inherit;font-size:16px;width:100%;min-height:44px;padding:9px;border:1px solid var(--l);border-radius:8px;background:var(--f);color:var(--t)}
textarea{min-height:90px}summary{cursor:pointer;padding:10px 0;font-weight:700}
.av{border-left:5px solid var(--o);padding:8px 12px;background:var(--s);margin:10px 0}.er{border-color:var(--r)}
video{width:100%;max-width:300px;border-radius:10px;background:#000;display:block;margin:10px 0}
.t{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:8px;border-bottom:1px solid var(--l)}
.d{text-align:right;font-variant-numeric:tabular-nums}
"""


def soles(n):
    return "sin dato" if n is None else f"{'-' if n < 0 else ''}S/ {abs(n):,.2f}"


def form(accion, contenido, boton, principal=False, clase=""):
    return (f'<form method="post" action="{accion}" class="{clase}"><input type="hidden" name="ficha" value="{FICHA}">'
            f'{contenido}<button{" class=p" if principal else ""}>{boton}</button></form>')


def oculto(nombre, valor):
    return f'<input type="hidden" name="{nombre}" value="{e(str(valor))}">'


def campo(nombre, texto, tipo="text", valor="", extra=""):
    return f'<label>{texto}<input type="{tipo}" name="{nombre}" value="{e(str(valor))}" {extra}></label>'


def area(nombre, texto, valor="", extra=""):
    return f'<label>{texto}<textarea name="{nombre}" {extra}>{e(valor)}</textarea></label>'


def tabla(columnas, filas):
    cab = "".join(f'<th{" class=d" if d else ""}>{c}</th>' for c, d in columnas)
    cuerpo = "".join("<tr>" + "".join(f'<td{" class=d" if d else ""}>{v}</td>' for v, (_, d) in zip(f, columnas))
                     + "</tr>" for f in filas)
    return f'<div class="t"><table><thead><tr>{cab}</tr></thead><tbody>{cuerpo}</tbody></table></div>'


def opciones_producto():
    ops = "".join(f'<option value="{p["id"]}">{e(p["nombre"])}</option>' for p in db.filas("SELECT * FROM productos ORDER BY id DESC"))
    return f'<label>Producto<select name="producto_id" required>{ops}</select></label>'


def pagina_inicio():
    r = finanzas.resumen()
    revisar = db.fila("SELECT COUNT(*) n FROM piezas WHERE estado='por_aprobar'")["n"]
    listas = db.fila("SELECT COUNT(*) n FROM publicaciones WHERE estado='lista'")["n"]
    temas = db.fila("SELECT COUNT(*) n FROM temas WHERE estado='listo'")["n"]
    h = "<h1>Qué toca hoy</h1>"
    pasos = []
    if revisar:
        pasos.append(f'<a href="/fabrica">Revisa {revisar} vídeo(s)</a> antes de que pasen a la cola.')
    if listas:
        pasos.append(f'<a href="/publicaciones">Publica {listas} pendiente(s)</a>: el texto y el vídeo están preparados.')
    if not db.fila("SELECT 1 FROM productos WHERE activo=1"):
        pasos.append('<a href="/productos">Registra tu primer producto afiliado</a>. Sin productos no hay comisiones.')
    if not temas:
        pasos.append('<a href="/fabrica">Agrega temas</a>: no quedan listos para producir.')
    h += "".join(f'<div class="f">{p}</div>' for p in pasos) or '<p>Nada pendiente. El próximo lote sale solo.</p>'
    h += (f'<h2>Este mes</h2><div class="n"><div class="f">Comisión confirmada<strong>{soles(r["confirmada"])}</strong></div>'
          f'<div class="f">Por confirmar<strong>{soles(r["pendiente"])}</strong></div>'
          f'<div class="f">Gastos<strong>{soles(r["gastos"])}</strong></div>'
          f'<div class="f">Capital restante<strong>{soles(r["capital_restante"])}</strong></div></div>'
          f'<p class="g">Tu meta es {soles(r["meta"])} al mes. Es un objetivo, no una previsión.</p>')
    fallidas = db.filas("SELECT * FROM tareas WHERE estado='fallida' ORDER BY id DESC LIMIT 5")
    activas = db.filas("SELECT * FROM tareas WHERE estado IN ('pendiente','en_proceso') ORDER BY id")
    if activas:
        h += "<h2>En marcha</h2>" + "".join(
            f'<div class="f">{e(t["tipo"].capitalize())} {e(t["dato"])}: {"en proceso" if t["estado"] == "en_proceso" else "en espera"}'
            + (f'<p class="g">Último error: {e(t["error"])}</p>' if t["error"] else "") + '</div>' for t in activas)
    if fallidas:
        h += "<h2>Fallos por resolver</h2>" + "".join(
            f'<div class="av er"><b>{e(t["tipo"].capitalize())} {e(t["dato"])}</b><p>{e(t["error"])}</p>'
            + form("/tarea/reintentar", oculto("id", t["id"]), "Reintentar") + "</div>" for t in fallidas)
    h += (f'<h2>Sistema</h2><p>Guiones: <b>{e(config.get("IA_PROVEEDOR"))}</b>. Voz: <b>{e(config.get("VOZ_PROVEEDOR"))}</b>. '
          f'Lote diario: {e(config.get("PIEZAS_POR_DIA"))} a las {e(config.get("HORA_CICLO"))}.</p>'
          f'<p class="g">Gasto en IA este mes: {soles(ia.gasto_mes())} de {soles(config.numero("PRESUPUESTO_IA_SOLES"))}. '
          f'Voz Azure: {voz.caracteres_mes()} caracteres.</p>')
    return h + form("/copia", "", "Crear copia de seguridad")


def _editor(p, guion):
    c = oculto("id", p["id"]) + campo("titulo", "Título", valor=guion["titulo"], extra="required") + area("gancho", "Gancho", guion["gancho"])
    c += area("puntos", "Puntos: uno por línea, «título: texto»", "\n".join(f'{x["titulo"]}: {x["texto"]}' for x in guion["puntos"]))
    c += area("cta", "Cierre", guion["cta"]) + area("descripcion", "Descripción", guion["descripcion"])
    c += campo("hashtags", "Hashtags", valor=" ".join(guion["hashtags"]))
    return "<details><summary>Editar el guion</summary>" + form("/pieza/editar", c, "Guardar y rehacer el vídeo") + "</details>"


def pagina_fabrica():
    h = "<h1>Fábrica de vídeos</h1>" + form("/lote", campo("cantidad", "Cuántos vídeos", "number", 1, "min=1 max=7"), "Producir lote", True, "f")
    piezas = db.filas("SELECT * FROM piezas WHERE estado IN ('guion','por_aprobar') ORDER BY id")
    h += "<h2>Por aprobar</h2>" + ("" if piezas else "<p>No hay vídeos esperando revisión.</p>")
    for p in piezas:
        guion = json.loads(p["guion"])
        h += f'<article class="f"><h3>{e(p["titulo"])}</h3>'
        if p["avisos"]:
            h += "".join(f'<div class="av">{e(a)}</div>' for a in p["avisos"].splitlines())
        if p["estado"] == "por_aprobar":
            base = f'/archivo/{p["id"]}'
            h += (f'<video controls playsinline preload="none" poster="{base}/miniatura.jpg" src="{base}/video.mp4"></video>'
                  f'<p class="g">{p["duracion"]:.0f} segundos</p>' + _editor(p, guion)
                  + '<div class="a">' + form("/pieza/aprobar", oculto("id", p["id"]), "Aprobar", True))
        else:
            h += '<p class="g">El vídeo todavía no está generado.</p><div class="a">' + form("/pieza/video", oculto("id", p["id"]), "Generar vídeo")
        h += form("/pieza/rechazar", oculto("id", p["id"]), "Descartar") + "</div></article>"
    listos = db.filas("SELECT * FROM temas WHERE estado='listo' ORDER BY producto_id IS NULL, id")
    h += f"<h2>Temas listos ({len(listos)})</h2>" + "".join(
        f'<div class="f">{e(t["titulo"])}<div class="a">' + form("/tema/producir", oculto("id", t["id"]), "Producir")
        + form("/tema/descartar", oculto("id", t["id"]), "Descartar") + "</div></div>" for t in listos[:8])
    h += '<details class="f"><summary>Agregar un tema</summary>' + form("/tema/agregar", campo("titulo", "Título", extra="required maxlength=90")
        + area("puntos", "Puntos: uno por línea, «título: texto»", extra="placeholder='Revisa tu cocina: mira primero qué tienes.'"), "Agregar tema") + "</details>"
    ideas = db.filas("SELECT * FROM temas WHERE estado='sugerido' ORDER BY id DESC LIMIT 15")
    h += "<h2>Ideas de investigación</h2>" + form("/investigar", "", "Buscar ideas") + "".join(
        f'<div class="f">{e(t["titulo"])}<p class="g">{e(t["fuente"])}. {e(t["detalle"])}</p><details><summary>Usar esta idea</summary>'
        + form("/tema/preparar", oculto("id", t["id"]) + area("puntos", "Puntos: uno por línea, «título: texto»"
               + (" (opcional con IA)" if ia.activa() else ""), extra="" if ia.activa() else "required"), "Pasar a listos")
        + "</details>" + form("/tema/descartar", oculto("id", t["id"]), "Descartar") + "</div>" for t in ideas)
    return h


def pagina_productos():
    h = "<h1>Productos afiliados</h1>"
    productos = investigacion.comision_por_venta()
    for p in productos:
        h += (f'<article class="f"><h3>{e(p["nombre"])}</h3><p class="g">N.º {p["id"]}. {e(p["programa"] or "Programa sin indicar")}. '
              f'Precio: {soles(p["precio"])}{" al " + p["precio_fecha"] if p["precio_fecha"] else ""}. Comisión estimada por venta: {soles(p["estimada"])}</p>'
              f'<a href="{e(p["enlace"])}" rel="noreferrer noopener" target="_blank">Abrir enlace</a><div class="a">'
              + (form("/producto/video", oculto("id", p["id"]), "Hacer vídeo", True) if p["beneficios"] else "")
              + form("/producto/archivar", oculto("id", p["id"]), "Archivar") + "</div></article>")
    c = (campo("nombre", "Nombre", extra="required") + campo("enlace", "Tu enlace de afiliado", "url", extra="required placeholder=https://")
         + campo("programa", "Programa (el que te aprobó)") + campo("precio", "Precio en soles", extra="inputmode=decimal")
         + campo("comision_pct", "Comisión en %", extra="inputmode=decimal")
         + area("beneficios", "Beneficios comprobables: uno por línea, «título: texto»")
         + campo("imagen", "Ruta de una foto que puedas usar (opcional)")
         + campo("param_subid", "Parámetro de seguimiento del programa (opcional)")
         + '<p class="g">El parámetro añade el número de vídeo al enlace. Escríbelo solo si tu programa lo documenta.</p>')
    return h + f'<details class="f"{"" if productos else " open"}><summary>Registrar producto</summary>' + form("/producto/agregar", c, "Guardar producto", True) + "</details>"


def pagina_publicaciones():
    h = ("<h1>Calendario y cola</h1><p>Descarga el vídeo, copia el texto y publícalo en la app. Después márcalo aquí.</p>")
    dia = None
    for p in publicaciones.cola():
        if p["programada"][:10] != dia:
            dia = p["programada"][:10]
            h += f"<h2>{dia}</h2>"
        h += (f'<article class="f"><h3>{NOMBRES.get(p["plataforma"], e(p["plataforma"]))}: {e(p["titulo"])}</h3>'
              f'<p class="g">{e(p["programada"][11:])}. {ESTADOS[p["estado"]]}</p>')
        ruta = config.salida() / p["carpeta"] / f'texto_{p["plataforma"]}.txt'
        if p["estado"] in ("lista", "subida_privada") and p["carpeta"] and ruta.is_file():
            h += area(f't{p["id"]}', "Texto para copiar", ruta.read_text(encoding="utf-8"), "readonly")
            h += (f'<div class="a"><a class="b" href="/archivo/{p["pieza_id"]}/video.mp4" download="ahorralab-{p["pieza_id"]}.mp4">Descargar vídeo</a>'
                  f'<a class="b" href="{WEBS.get(p["plataforma"], "#")}" target="_blank" rel="noopener noreferrer">Abrir {NOMBRES.get(p["plataforma"], "")}</a>')
            if p["plataforma"] == "youtube" and p["estado"] == "lista" and config.get("PERMITIR_SUBIDAS") == "1":
                h += form("/youtube/subir", oculto("id", p["id"]) + '<label><input type="checkbox" name="confirmo" value="1" required '
                          'style="width:auto;min-height:0"> Autorizo subir este vídeo en privado</label>', "Subir a YouTube", True)
            h += "</div>" + form("/publicacion/hecha", oculto("id", p["id"]) + campo("url", "Enlace de la publicación (opcional)", "url", p["url"]), "Marcar como publicada")
        if p["estado"] == "subiendo":
            h += form("/youtube/devolver", oculto("id", p["id"]), "Volver a la cola")
        if p["url"]:
            h += f'<p><a href="{e(p["url"])}" target="_blank" rel="noopener noreferrer">Ver publicación</a></p>'
        h += "</article>"
    return h if dia else h + "<p>La cola está vacía. Aprueba un vídeo en la Fábrica.</p>"


def pagina_ingresos():
    r = finanzas.resumen()
    h = (f'<h1>Ingresos de {r["mes"]}</h1><div class="n"><div class="f">Neto confirmado<strong>{soles(r["neto"])}</strong></div>'
         f'<div class="f">Comisión confirmada<strong>{soles(r["confirmada"])}</strong></div>'
         f'<div class="f">Por confirmar<strong>{soles(r["pendiente"])}</strong></div>'
         f'<div class="f">Clics<strong>{r["clics"]}</strong></div><div class="f">Ventas<strong>{r["ventas"]}</strong></div>'
         f'<div class="f">Conversión<strong>{"sin dato" if r["conversion"] is None else f"{r["conversion"]:.1f} %"}</strong></div></div>'
         '<p class="g">Todo sale de lo que registras o importas del programa de afiliados. El neto no cuenta comisiones pendientes.</p>')
    productos = finanzas.por_producto()
    if productos:
        h += "<h2>Por producto</h2>" + tabla([("Producto", 0), ("Clics", 1), ("Ventas", 1), ("Comisión", 1)],
                                            [(e(p["nombre"]), p["clics"], p["ventas"], soles(p["comision"])) for p in productos])
    piezas = finanzas.por_pieza()
    if piezas:
        h += "<h2>Por vídeo</h2>" + tabla([("Vídeo", 0), ("Clics", 1), ("Comisión", 1)],
                                         [(e(p["titulo"]), p["clics"], soles(p["comision"])) for p in piezas])
    ventas = db.filas("SELECT v.*, p.nombre FROM ventas v JOIN productos p ON p.id=v.producto_id ORDER BY v.fecha DESC, v.id DESC LIMIT 30")
    if ventas:
        h += "<h2>Últimas ventas</h2>" + tabla([("Fecha", 0), ("Producto", 0), ("Pedido", 0), ("Estado", 0), ("Comisión", 1)],
                                              [(v["fecha"], e(v["nombre"]), e(v["referencia"]), v["estado"], soles(v["comision"])) for v in ventas])
    if productos:
        estados = "".join(f"<option>{x}</option>" for x in afiliados.ESTADOS)
        h += '<h2>Registrar</h2><details class="f"><summary>Venta</summary>' + form("/venta", opciones_producto()
            + campo("referencia", "N.º de pedido del programa", extra="required") + campo("monto", "Monto de la venta", extra="required inputmode=decimal")
            + campo("comision", "Tu comisión", extra="required inputmode=decimal") + f'<label>Estado<select name="estado">{estados}</select></label>'
            + campo("fecha", "Fecha", "date") + campo("pieza", "N.º de vídeo (opcional)", extra="inputmode=numeric")
            + '<p class="g">Repetir el mismo pedido actualiza su estado.</p>', "Guardar venta") + "</details>"
        h += '<details class="f"><summary>Clics del día</summary>' + form("/clics", opciones_producto() + campo("cantidad", "Total de clics", "number", extra="min=1 required")
            + campo("fecha", "Fecha", "date") + campo("pieza", "N.º de vídeo (opcional)", extra="inputmode=numeric"), "Guardar clics") + "</details>"
    return h + '<details class="f"><summary>Gasto</summary>' + form("/gasto", campo("concepto", "Concepto", extra="required")
        + campo("monto", "Monto en soles", extra="required inputmode=decimal") + campo("fecha", "Fecha", "date"), "Guardar gasto") + "</details>"


PAGINAS = {"/": pagina_inicio, "/fabrica": pagina_fabrica, "/productos": pagina_productos,
           "/publicaciones": pagina_publicaciones, "/ingresos": pagina_ingresos}


def _editar(d):
    pieza = db.fila("SELECT * FROM piezas WHERE id=? AND estado='por_aprobar'", d["id"])
    if not pieza:
        raise ValueError("Esa pieza ya no se puede editar")
    puntos = []
    for linea in guiones._lineas(d["puntos"]):
        titulo, sep, texto = linea.partition(":")
        if not sep or not texto.strip():
            raise ValueError(f"Falta «título: texto» en: {linea[:50]}")
        puntos.append({"titulo": titulo, "texto": texto})
    guion = guiones.validar({"titulo": d["titulo"], "gancho": d["gancho"], "puntos": puntos, "cta": d["cta"],
                             "descripcion": d["descripcion"], "hashtags": d["hashtags"].split()})
    tema = db.fila("SELECT * FROM temas WHERE id=?", pieza["tema_id"])
    producto = afiliados.obtener(pieza["producto_id"]) if pieza["producto_id"] else None
    # Vuelve a «guion» para que no se apruebe el vídeo antiguo con el texto nuevo.
    db.ejecutar("UPDATE piezas SET titulo=?, guion=?, avisos=?, estado='guion' WHERE id=?", guion["titulo"],
                json.dumps(guion, ensure_ascii=False), "\n".join(guiones.revisar(guion, tema, producto)), pieza["id"])
    tareas.encolar("video", pieza["id"])


def _tema_agregar(d):
    if not d["puntos"].strip() and not ia.activa():
        raise ValueError("Escribe al menos un punto: sin IA no se puede inventar el contenido")
    if not investigacion.guardar(d["titulo"], "manual", puntos=d["puntos"], estado="listo"):
        raise ValueError("Ya existe un tema con ese título")


def _tema_preparar(d):
    if not d["puntos"].strip() and not ia.activa():
        raise ValueError("Escribe al menos un punto")
    db.ejecutar("UPDATE temas SET puntos=?, estado='listo' WHERE id=? AND estado='sugerido'", d["puntos"].strip(), d["id"])


def _producto_video(d):
    investigacion.proponer_producto(d["id"])
    tareas.encolar("guion", db.fila("SELECT MAX(id) m FROM temas WHERE producto_id=?", d["id"])["m"])


def _subir(d):
    if d["confirmo"] != "1":
        raise ValueError("Falta tu autorización")
    youtube.subir(int(d["id"]))


def _campos(d, *nombres):
    return {n: d[n] for n in nombres}


# ruta: (acción, página de vuelta, mensaje)
ACCIONES = {
    "/lote": (lambda d: tareas.encolar("lote", max(1, min(7, int(d["cantidad"])))), "/", "Lote en marcha"),
    "/investigar": (lambda d: tareas.encolar("investigar"), "/fabrica", "Buscando ideas; recarga en un momento"),
    "/copia": (lambda d: copias.crear(), "/", "Copia creada"),
    "/tarea/reintentar": (lambda d: tareas.reintentar(d["id"]), "/", "Se reintentará"),
    "/pieza/aprobar": (lambda d: publicaciones.aprobar(int(d["id"])), "/publicaciones", "Aprobado y en la cola"),
    "/pieza/rechazar": (lambda d: publicaciones.rechazar(int(d["id"])), "/fabrica", "Descartado"),
    "/pieza/video": (lambda d: tareas.encolar("video", int(d["id"])), "/", "Generando el vídeo"),
    "/pieza/editar": (_editar, "/", "Guardado; rehaciendo el vídeo"),
    "/tema/agregar": (_tema_agregar, "/fabrica", "Tema agregado"),
    "/tema/preparar": (_tema_preparar, "/fabrica", "Tema listo"),
    "/tema/producir": (lambda d: tareas.encolar("guion", int(d["id"])), "/", "Produciendo"),
    "/tema/descartar": (lambda d: db.ejecutar("UPDATE temas SET estado='descartado' WHERE id=? AND estado IN ('listo','sugerido')", d["id"]),
                        "/fabrica", "Descartado"),
    "/producto/agregar": (lambda d: afiliados.agregar(**_campos(d, "nombre", "enlace", "programa", "precio", "comision_pct",
                                                               "beneficios", "imagen", "param_subid")), "/productos", "Producto guardado"),
    "/producto/archivar": (lambda d: db.ejecutar("UPDATE productos SET activo=0 WHERE id=?", d["id"]), "/productos", "Archivado"),
    "/producto/video": (_producto_video, "/", "Produciendo"),
    "/publicacion/hecha": (lambda d: publicaciones.marcar_publicada(int(d["id"]), d["url"]), "/publicaciones", "Marcada como publicada"),
    "/youtube/subir": (_subir, "/publicaciones", "Subido en privado. Revísalo en YouTube Studio"),
    "/youtube/devolver": (lambda d: youtube.devolver_a_cola(int(d["id"])), "/publicaciones", "De vuelta en la cola"),
    "/venta": (lambda d: afiliados.registrar_venta(**_campos(d, "producto_id", "monto", "comision", "referencia", "estado", "fecha", "pieza")),
               "/ingresos", "Venta guardada"),
    "/clics": (lambda d: afiliados.registrar_clics(**_campos(d, "producto_id", "cantidad", "fecha", "pieza")), "/ingresos", "Clics guardados"),
    "/gasto": (lambda d: finanzas.registrar_gasto(d["concepto"], d["monto"], d["fecha"]), "/ingresos", "Gasto guardado"),
}


class _Datos(dict):
    def __missing__(self, clave):
        return ""


class Manejador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
        pass

    def _host_valido(self):
        # Evita que una web externa llegue al panel mediante DNS rebinding.
        puerto = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{puerto}", f"localhost:{puerto}")

    def _enviar(self, codigo, cuerpo=b"", tipo="text/html; charset=utf-8", **cabeceras):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "same-origin")
        for c, v in cabeceras.items():
            self.send_header(c.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _pagina(self, ruta, aviso="", error="", codigo=200):
        menu = "".join(f'<a href="{r}"{" aria-current=page" if r == ruta else ""}>{n}</a>' for r, n in MENU)
        nota = f'<div class="av" role="status">{e(aviso)}</div>' if aviso else ""
        nota += f'<div class="av er" role="alert">{e(error)}</div>' if error else ""
        html = (f'<!DOCTYPE html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{dict(MENU)[ruta]} | AHORRALAB</title><style>{CSS}</style><header><div><b>AHORRALAB</b><nav>{menu}</nav></div></header>'
                f'<main>{nota}{PAGINAS[ruta]()}</main></html>')
        self._enviar(codigo, html.encode(), Cache_Control="no-store")

    def do_GET(self):
        if not self._host_valido():
            return self._enviar(403, b"Host no permitido")
        u = urlsplit(self.path)
        try:
            if u.path in PAGINAS:
                q = parse_qs(u.query)
                return self._pagina(u.path, q.get("ok", [""])[0], q.get("error", [""])[0])
            if u.path in ("/fuente/medium", "/fuente/bold"):
                nombre = "Poppins-Bold.ttf" if u.path.endswith("bold") else "Poppins-Medium.ttf"
                return self._enviar(200, (config.RECURSOS / nombre).read_bytes(), "font/ttf", Cache_Control="max-age=86400")
            m = re.fullmatch(r"/archivo/(\d+)/([\w.]+)", u.path)
            if m and m.group(2) in DESCARGAS:
                return self._archivo(int(m.group(1)), m.group(2))
            self._enviar(404, b"No existe")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as ex:
            log.exception("Error en el panel")
            self._enviar(500, e(limpiar(f"Error: {ex}")).encode())

    def _archivo(self, pieza_id, nombre):
        p = db.fila("SELECT carpeta FROM piezas WHERE id=?", pieza_id)
        ruta = config.salida() / p["carpeta"] / nombre if p and p["carpeta"] else None
        if not ruta or not ruta.is_file():
            return self._enviar(404, b"No existe")
        datos = ruta.read_bytes()
        rango = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if rango and any(rango.groups()):
            a, b = rango.groups()
            inicio = int(a) if a else max(0, len(datos) - int(b))
            fin = min(int(b), len(datos) - 1) if a and b else len(datos) - 1
            if inicio > fin:
                return self._enviar(416, Content_Range=f"bytes */{len(datos)}")
            return self._enviar(206, datos[inicio:fin + 1], DESCARGAS[nombre], Accept_Ranges="bytes",
                                Content_Range=f"bytes {inicio}-{fin}/{len(datos)}", Cache_Control="no-cache")
        self._enviar(200, datos, DESCARGAS[nombre], Accept_Ranges="bytes", Cache_Control="no-cache")

    def do_POST(self):
        self.close_connection = True
        largo = self.headers.get("Content-Length", "")
        if not self._host_valido() or not largo.isdigit() or int(largo) > 100_000:
            return self._enviar(403, b"Petici\xc3\xb3n no permitida")
        d = _Datos({c: v[0] for c, v in parse_qs(self.rfile.read(int(largo)).decode("utf-8", "replace"), keep_blank_values=True).items()})
        if not secrets.compare_digest(d.pop("ficha", "").encode(), FICHA.encode()):
            return self._enviar(403, "La página caducó. Vuelve al inicio y recarga.".encode())
        if self.path not in ACCIONES:
            return self._enviar(404, b"No existe")
        accion, vuelta, mensaje = ACCIONES[self.path]
        try:
            accion(d)
            destino = f"{vuelta}?ok={quote(mensaje)}"
        except Exception as ex:
            log.warning("Acción %s: %s", self.path, ex)
            destino = f"{vuelta}?error={quote(limpiar(str(ex))[:400])}"
        self._enviar(303, Location=destino)


def crear_servidor(puerto=None):
    return ThreadingHTTPServer(("127.0.0.1", int(config.numero("PUERTO_PANEL")) if puerto is None else puerto), Manejador)


def servir():
    parar = threading.Event()
    with crear_servidor() as servidor:
        hilo = threading.Thread(target=tareas.servicio, args=(parar,))
        hilo.start()
        print(f"Panel en http://127.0.0.1:{servidor.server_port}  (Ctrl+C para cerrar)")
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            print("\nCerrando; si hay un vídeo a medias, espera a que termine…")
        finally:
            parar.set()
            hilo.join()
