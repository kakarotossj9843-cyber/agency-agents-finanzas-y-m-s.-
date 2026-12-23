"""Línea de comandos: python -m app.main <orden>"""
import argparse
import shutil
import sys

from . import afiliados, config, copias, db, finanzas, ia, investigacion, panel, publicaciones, registro, tareas, youtube


def _procesar():
    hechas, errores = tareas.procesar()
    print(f"Tareas terminadas: {hechas}")
    for x in errores:
        print("  Error:", x)
    return 1 if errores else 0


def init(a):
    n = investigacion.cargar_banco()
    print(f"Base de datos lista en {db.ruta()}. Temas nuevos: {n}")


def status(a):
    ok = True
    for programa in ("ffmpeg",) + (("espeak-ng",) if config.get("VOZ_PROVEEDOR") == "espeak" else ()):
        hay = bool(shutil.which(programa))
        ok &= hay
        print(f"{'OK   ' if hay else 'FALTA'} {programa}")
    print(f"Guiones: {config.get('IA_PROVEEDOR')} (S/{ia.gasto_mes():.2f} de S/{config.numero('PRESUPUESTO_IA_SOLES'):.2f} este mes)")
    print(f"Voz: {config.get('VOZ_PROVEEDOR')}")
    print("Subidas a YouTube:", "permitidas con confirmación" if config.get("PERMITIR_SUBIDAS") == "1" else "apagadas",
          "| canal", "conectado" if youtube.conectado() else "sin conectar")
    for tabla, texto in (("temas", "Temas"), ("piezas", "Vídeos"), ("publicaciones", "Publicaciones"), ("tareas", "Tareas")):
        grupos = db.filas(f"SELECT estado, COUNT(*) n FROM {tabla} GROUP BY estado")
        print(f"{texto}: " + (", ".join(f"{g['n']} {g['estado']}" for g in grupos) or "ninguno"))
    return 0 if ok else 1


def lote(a):
    tareas.encolar("lote", a.cantidad)
    return _procesar()


def investigar(a):
    for fuente, n in investigacion.investigar().items():
        print(f"{fuente}: {n if isinstance(n, str) else f'{n} temas nuevos'}")


def aprobar(a):
    publicaciones.aprobar(a.pieza)
    print("Aprobado. Los textos están en", config.salida() / f"pieza{a.pieza}")


def importar(a):
    bien, errores = afiliados.importar(a.tipo, a.archivo)
    print(f"Filas importadas: {bien}")
    for x in errores:
        print("  " + x)
    return 1 if errores else 0


def informe(a):
    r = finanzas.resumen(a.mes)
    print(f"Mes {r['mes']}\n  Comisión confirmada: S/{r['confirmada']:.2f}\n  Por confirmar:       S/{r['pendiente']:.2f}"
          f"\n  Gastos:              S/{r['gastos']:.2f}\n  Neto confirmado:     S/{r['neto']:.2f}"
          f"\n  Clics: {r['clics']} | Ventas: {r['ventas']}\n  Capital restante:    S/{r['capital_restante']:.2f}")


def youtube_subir(a):
    if input(f"¿Subir en privado la publicación {a.publicacion}? Escribe SI: ").strip().upper() not in ("SI", "SÍ"):
        print("No se subió nada")
        return 1
    print("Subido en privado:", youtube.subir(a.publicacion))


def restaurar(a):
    print("Restaurado. La base anterior quedó en", copias.restaurar(a.archivo))


def main(argv=None):
    p = argparse.ArgumentParser(prog="ahorralab", description="AHORRALAB AI ENGINE")
    s = p.add_subparsers(dest="orden", required=True)

    def orden(nombre, funcion, ayuda):
        q = s.add_parser(nombre, help=ayuda)
        q.set_defaults(f=funcion)
        return q
    orden("init", init, "crea la base de datos y carga los temas propios")
    orden("status", status, "revisa programas, ajustes y contadores")
    orden("panel", lambda a: panel.servir(), "abre el panel y la producción diaria")
    orden("lote", lote, "produce varios vídeos").add_argument("cantidad", type=int, nargs="?", default=1, choices=range(1, 8))
    orden("procesar", lambda a: _procesar(), "reintenta las tareas pendientes")
    orden("investigar", investigar, "busca ideas en fuentes oficiales")
    orden("aprobar", aprobar, "aprueba un vídeo y prepara sus textos").add_argument("pieza", type=int)
    q = orden("importar", importar, "importa un CSV de ventas o clics")
    q.add_argument("tipo", choices=("ventas", "clics"))
    q.add_argument("archivo")
    orden("informe", informe, "resumen económico del mes").add_argument("mes", nargs="?", help="AAAA-MM")
    orden("copia", lambda a: print(copias.crear()), "crea una copia de seguridad")
    orden("restaurar", restaurar, "recupera una copia").add_argument("archivo")
    orden("youtube-conectar", lambda a: (youtube.autorizar(), print("Canal conectado"))[0], "autoriza tu canal")
    orden("youtube-subir", youtube_subir, "sube un vídeo aprobado, en privado").add_argument("publicacion", type=int)
    a = p.parse_args(argv)
    registro.configurar()
    try:
        db.iniciar()
        return a.f(a) or 0
    except (ValueError, RuntimeError, OSError, config.ErrorConfig, ia.ErrorIA, tareas.Ocupado, youtube.ErrorRed) as ex:
        print("Error:", registro.limpiar(str(ex)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
