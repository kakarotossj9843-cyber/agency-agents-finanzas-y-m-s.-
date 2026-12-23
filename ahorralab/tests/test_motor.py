"""Pruebas del motor. Los servicios externos se sustituyen: no gastan ni publican."""
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

from app import (afiliados, banco, config, copias, db, finanzas, guiones, ia, investigacion, panel, publicaciones,
                 red, registro, tareas, video, voz, youtube)

logging.getLogger("ahorralab").addHandler(logging.NullHandler())
logging.getLogger("ahorralab").propagate = False
GUION = {"titulo": "Prueba", "gancho": "Hola.", "puntos": [{"titulo": "Uno", "texto": "Haz esto."}],
         "cta": "Síguenos.", "descripcion": "Texto", "hashtags": ["ahorro", "#Perú"]}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        # Se fijan todos los ajustes para no depender del .env de quien ejecuta.
        entorno = {**config.DEFECTOS, "AHORRALAB_DATOS": str(self.tmp / "d"), "AHORRALAB_SALIDA": str(self.tmp / "s"),
                   "VOZ_PROVEEDOR": "ninguna", "FPS": "5"}
        for p in (patch.dict(os.environ, entorno), patch.object(config, "RAIZ", self.tmp), patch.object(red.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        db.iniciar()

    def env(self, **v):
        os.environ.update(v)

    def producto(self, **k):
        return afiliados.agregar(**{"nombre": "Olla", "enlace": "https://ej.pe/x?a=1", "programa": "Prog", "precio": "59,90",
                                    "comision_pct": "10", "beneficios": "Dura: es de acero.", **k})

    def pieza_lista(self, producto=None):
        """Pieza por aprobar con un vídeo de mentira."""
        investigacion.guardar("Tema propio", "manual", puntos="Uno: haz esto.", producto_id=producto, estado="listo")
        pid = guiones.crear_pieza(db.fila("SELECT MAX(id) m FROM temas")["m"])
        carpeta = config.salida() / f"pieza{pid}"
        carpeta.mkdir()
        (carpeta / "video.mp4").write_bytes(b"0123456789")
        db.ejecutar("UPDATE piezas SET estado='por_aprobar', carpeta=?, duracion=1 WHERE id=?", carpeta.name, pid)
        return pid


class Guiones(Base):
    def test_todo_el_banco_es_valido(self):
        self.assertEqual(investigacion.cargar_banco(), len(banco.BANCO))
        self.assertEqual(investigacion.cargar_banco(), 0)
        for t in db.filas("SELECT id FROM temas"):
            guiones.crear_pieza(t["id"])
        self.assertEqual(db.fila("SELECT COUNT(*) n FROM piezas WHERE avisos=''")["n"], len(banco.BANCO))

    def test_tema_no_se_usa_dos_veces(self):
        pid = self.pieza_lista()
        with self.assertRaises(ValueError):
            guiones.crear_pieza(db.fila("SELECT tema_id FROM piezas WHERE id=?", pid)["tema_id"])

    def test_avisa_de_cifras_y_promesas(self):
        malo = {**GUION, "gancho": "Ahorra 70% garantizado, cuesta 59.9 soles."}
        avisos = guiones.revisar(malo, {"titulo": "x", "puntos": ""}, afiliados.obtener(self.producto()))
        self.assertIn("70", avisos[0])
        self.assertNotIn("59.9", avisos[0])
        self.assertEqual(len(avisos), 2)

    def test_texto_declara_publicidad(self):
        pid = self.pieza_lista(self.producto(param_subid="sub"))
        pieza = db.fila("SELECT * FROM piezas WHERE id=?", pid)
        texto = guiones.texto_publicacion(pieza, "facebook")
        self.assertTrue(texto.startswith("Publicidad"))
        self.assertIn(f"https://ej.pe/x?a=1&sub=pieza{pid}", texto)
        self.assertNotIn("https://", guiones.texto_publicacion(pieza, "tiktok"))


class Inteligencia(Base):
    def setUp(self):
        super().setUp()
        self.env(IA_PROVEEDOR="anthropic", IA_API_KEY="clave-secreta", PRESUPUESTO_IA_SOLES="5")

    def responder(self, texto, fin="end_turn"):
        return patch.object(ia, "pedir_json", return_value={"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": texto}],
                            "usage": {"input_tokens": 1000, "output_tokens": 1000}, "stop_reason": fin})

    def test_guion_y_gasto(self):
        investigacion.guardar("Con IA", "manual", estado="listo")
        with self.responder(json.dumps(GUION)):
            pid = guiones.crear_pieza(1)
        self.assertEqual(db.fila("SELECT titulo FROM piezas WHERE id=?", pid)["titulo"], "Prueba")
        self.assertAlmostEqual(ia.gasto_mes(), (1000 * 4 + 1000 * 20) / 1e6 * 4)

    def test_presupuesto_cero_no_llama(self):
        self.env(PRESUPUESTO_IA_SOLES="0")
        with self.responder("{}") as llamada, self.assertRaisesRegex(ia.ErrorIA, "Presupuesto"):
            ia.generar_json("s", "t", guiones.ESQUEMA)
        llamada.assert_not_called()

    def test_modelo_sin_precio_no_llama(self):
        self.env(IA_PROVEEDOR="gemini")
        with self.responder("{}") as llamada, self.assertRaisesRegex(ia.ErrorIA, "precio"):
            ia.generar_json("s", "t", guiones.ESQUEMA)
        llamada.assert_not_called()

    def test_respuesta_cortada_usa_plantilla_y_cobra(self):
        investigacion.guardar("Con puntos", "manual", puntos="Uno: haz esto.", estado="listo")
        with self.responder('{"titulo":', "max_tokens"):
            pid = guiones.crear_pieza(1)
        self.assertIn("plantilla", db.fila("SELECT avisos FROM piezas WHERE id=?", pid)["avisos"])
        self.assertGreater(ia.gasto_mes(), 0)

    def test_gemini_y_openai(self):
        self.env(IA_PRECIO_ENTRADA_USD="0", IA_PRECIO_SALIDA_USD="0", PRESUPUESTO_IA_SOLES="0")
        casos = {"gemini": {"candidates": [{"content": {"parts": [{"text": json.dumps(GUION)}]}, "finishReason": "STOP"}]},
                 "openai": {"choices": [{"message": {"content": json.dumps(GUION)}, "finish_reason": "stop"}]}}
        for nombre, r in casos.items():
            self.env(IA_PROVEEDOR=nombre, IA_MODELO="m")
            with patch.object(ia, "pedir_json", return_value=r):
                self.assertEqual(ia.generar_json("s", "t", guiones.ESQUEMA)["titulo"], "Prueba")

    def test_registro_oculta_secretos(self):
        self.assertNotIn("clave-secreta", registro.limpiar("fallo con clave-secreta"))
        self.assertNotIn("abc", registro.limpiar("https://x/?key=abc&b=1 Bearer abc"))


class Voz(Base):
    def test_azure_respeta_limite_y_escapa(self):
        self.env(VOZ_PROVEEDOR="azure", AZURE_SPEECH_KEY="k", AZURE_SPEECH_REGION="eastus", AZURE_LIMITE_CARACTERES="20")
        with patch.object(voz, "pedir", return_value=(bytes(48000), {})) as p:
            self.assertAlmostEqual(voz.sintetizar(["Pan & té S/ 5"], self.tmp / "v.wav")[0], 1.18, 2)
            self.assertIn(b"Pan &amp; t\xc3\xa9 5 soles", p.call_args.args[1])
            with self.assertRaises(config.ErrorConfig):
                voz.sintetizar(["Otra frase larga"], self.tmp / "v.wav")
            self.assertEqual(p.call_count, 1)


@unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
class Video(Base):
    def test_lote_completo(self):
        if shutil.which("espeak-ng"):
            self.env(VOZ_PROVEEDOR="espeak")
        tareas.encolar("lote", 1)
        self.assertEqual(tareas.procesar(), (3, []))
        z = db.fila("SELECT * FROM piezas")
        self.assertEqual(z["estado"], "por_aprobar")
        carpeta = config.salida() / z["carpeta"]
        info = json.loads(voz._ejecutar(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(carpeta / "video.mp4")]))["streams"]
        self.assertEqual((info[0]["width"], info[0]["height"], info[1]["codec_type"]), (1080, 1920, "audio"))
        self.assertAlmostEqual(float(info[0]["duration"]), z["duracion"], delta=0.4)
        self.assertAlmostEqual(float(info[1]["duration"]), z["duracion"], delta=0.4)
        srt = (carpeta / "subtitulos.srt").read_text()
        guion = json.loads(z["guion"])
        for texto in [guion["gancho"], guion["cta"]] + [p["texto"] for p in guion["puntos"]]:
            self.assertIn(texto, " ".join(l for l in srt.splitlines() if l and not l.isdigit() and "-->" not in l))
        self.assertEqual(len(publicaciones.cola()), 4)
        self.assertFalse([p for p in publicaciones.cola() if p["estado"] != "pendiente"])

    def test_palabra_larguisima_cabe(self):
        f, lineas, _ = video._ajustar("Electroencefalografista", 900, 600, 142)
        self.assertLessEqual(f.getlength(lineas[0]), 900)


class Cola(Base):
    def test_aprobar_es_obligatorio(self):
        pid = self.pieza_lista()
        publicaciones.programar(pid)
        pub = publicaciones.cola()[0]["id"]
        with self.assertRaises(ValueError):
            publicaciones.marcar_publicada(pub)
        publicaciones.aprobar(pid)
        publicaciones.marcar_publicada(pub, "https://ej.pe/v")
        with self.assertRaises(ValueError):
            publicaciones.aprobar(pid)

    def test_un_dia_por_pieza_y_reprograma_vencidas(self):
        a = self.pieza_lista()
        publicaciones.programar(a)
        db.ejecutar("UPDATE publicaciones SET programada='2020-01-01 19:00'")
        publicaciones.aprobar(a)
        dias = {p["programada"] for p in publicaciones.cola()}
        self.assertEqual(len(dias), 1)
        self.assertGreater(dias.pop(), config.marca()[:16])
        self.assertNotIn(publicaciones._hueco(), {p["programada"] for p in publicaciones.cola()})

    def test_reintentos_y_recuperacion(self):
        with patch.dict(tareas.ACCIONES, {"copia": lambda _: 1 / 0}):
            tareas.encolar("copia")
            tareas.encolar("copia")
            self.assertEqual(db.fila("SELECT COUNT(*) n FROM tareas")["n"], 1)
            for esperado in ("pendiente", "pendiente", "fallida"):
                tareas.procesar()
                self.assertEqual(db.fila("SELECT estado FROM tareas")["estado"], esperado)
        db.ejecutar("UPDATE tareas SET estado='en_proceso', intentos=1")
        self.assertEqual(tareas.procesar(), (1, []))

    def test_no_acumula_sin_revision(self):
        investigacion.cargar_banco()
        for t in db.filas("SELECT id FROM temas LIMIT 7"):
            guiones.crear_pieza(t["id"])
        tareas._lote(3)
        self.assertFalse(db.filas("SELECT * FROM tareas"))

    def test_candado(self):
        with tareas._exclusivo(), self.assertRaises(tareas.Ocupado):
            tareas.procesar()


class Negocio(Base):
    def test_csv_no_duplica_y_actualiza(self):
        self.producto()
        csv = self.tmp / "v.csv"
        cab = "producto_id;fecha;monto;comision;estado;referencia\n"
        csv.write_text(cab + "1;2026-12-01;100;10,50;pendiente;A1\n9;2026-12-01;1;1;pendiente;A2\n", encoding="utf-8-sig")
        bien, errores = afiliados.importar("ventas", csv)
        self.assertEqual((bien, len(errores)), (1, 1))
        csv.write_text(cab + "1;2026-12-01;100;10,50;confirmada;A1\n")
        afiliados.importar("ventas", csv)
        finanzas.registrar_gasto("Micrófono", "4.5", "2026-12-02")
        r = finanzas.resumen("2026-12")
        self.assertEqual((r["ventas"], r["confirmada"], r["pendiente"], r["neto"], r["capital_restante"]), (1, 10.5, 0, 6, 95.5))

    def test_clics_repetidos_no_suman(self):
        self.producto()
        for n in (5, 8):
            afiliados.registrar_clics(1, n, "2026-12-01")
        self.assertEqual(finanzas.por_producto()[0]["clics"], 8)

    def test_datos_invalidos(self):
        for malo in ({"enlace": "javascript:alert(1)"}, {"precio": "abc"}, {"comision_pct": "150"}, {"precio": "nan"}):
            with self.assertRaises(ValueError):
                self.producto(**malo)

    def test_copia_y_restauracion(self):
        self.producto()
        copia = copias.crear()
        db.ejecutar("DELETE FROM productos")
        previa = copias.restaurar(copia)
        self.assertTrue(previa.exists())
        self.assertEqual(afiliados.obtener(1)["nombre"], "Olla")
        (self.tmp / "x.db").write_text("no es una base")
        with self.assertRaises(ValueError):
            copias.restaurar(self.tmp / "x.db")

    def test_rss(self):
        rss = (b'<rss xmlns:ht="https://trends.google.com/trending/rss"><channel><item><title>gratificacion</title>'
               b'<ht:approx_traffic>500+</ht:approx_traffic></item></channel></rss>')
        with patch.object(investigacion, "pedir", return_value=(rss, {})):
            self.assertEqual(investigacion.investigar()["Google Trends PE"], 1)
        self.assertEqual(db.fila("SELECT estado FROM temas WHERE titulo='gratificacion'")["estado"], "sugerido")
        with patch.object(investigacion, "pedir", side_effect=red.ErrorRed("sin red")):
            self.assertIn("no disponible", investigacion.investigar()["Google Trends PE"])


class YouTube(Base):
    def setUp(self):
        super().setUp()
        pid = self.pieza_lista()
        publicaciones.aprobar(pid)
        self.pub = db.fila("SELECT id FROM publicaciones WHERE plataforma='youtube'")["id"]

    def estado(self):
        return db.fila("SELECT estado FROM publicaciones WHERE id=?", self.pub)["estado"]

    def test_apagado_por_defecto(self):
        with patch.object(youtube, "pedir") as p, self.assertRaises(config.ErrorConfig):
            youtube.subir(self.pub)
        p.assert_not_called()

    def test_sube_en_privado_una_vez(self):
        self.env(PERMITIR_SUBIDAS="1")
        with patch.object(youtube, "_acceso", return_value="t"), patch.object(youtube, "pedir_json", return_value={"id": "abc"}), \
             patch.object(youtube, "pedir", return_value=(b"", {"Location": "https://u"})) as p:
            youtube.subir(self.pub)
            self.assertEqual(p.call_args.args[1]["status"]["privacyStatus"], "private")
            self.assertEqual(self.estado(), "subida_privada")
            with self.assertRaises(ValueError):
                youtube.subir(self.pub)

    def test_corte_no_se_reintenta_solo(self):
        self.env(PERMITIR_SUBIDAS="1")
        with patch.object(youtube, "_acceso", return_value="t"), patch.object(youtube, "pedir", return_value=(b"", {"Location": "https://u"})), \
             patch.object(youtube, "pedir_json", side_effect=red.ErrorRed("corte")), self.assertRaisesRegex(RuntimeError, "Studio"):
            youtube.subir(self.pub)
        self.assertEqual(self.estado(), "subiendo")
        youtube.devolver_a_cola(self.pub)
        self.assertEqual(self.estado(), "lista")


class Panel(Base):
    def setUp(self):
        super().setUp()
        self.s = panel.crear_servidor(0)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.url = f"http://127.0.0.1:{self.s.server_port}"

    def pedir(self, ruta, datos=None, **cab):
        cuerpo = urllib.parse.urlencode(datos).encode() if datos is not None else None
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + ruta, cuerpo, cab)) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as ex:
            with ex:
                return ex.code, ex.read()

    def test_paginas_y_escape(self):
        self.producto(nombre="<script>x</script>")
        pid = self.pieza_lista(1)
        publicaciones.programar(pid)
        for ruta in panel.PAGINAS:
            codigo, html = self.pedir(ruta)
            self.assertEqual(codigo, 200, ruta)
            self.assertNotIn(b"<script>", html)

    def test_flujo_y_rango(self):
        pid = self.pieza_lista()
        self.assertEqual(self.pedir(f"/archivo/{pid}/video.mp4", Range="bytes=2-4"), (206, b"234"))
        self.assertEqual(self.pedir(f"/archivo/{pid}/..%2f..%2f.env")[0], 404)
        codigo, html = self.pedir("/pieza/aprobar", {"ficha": panel.FICHA, "id": pid})
        self.assertEqual(codigo, 200)
        self.assertIn("Aprobado y en la cola".encode(), html)
        self.assertIn(b"Descargar", html)

    def test_edicion_invalida_el_video_anterior(self):
        pid = self.pieza_lista()
        self.pedir("/pieza/editar", {"ficha": panel.FICHA, "id": pid, **GUION, "puntos": "Uno: nuevo.", "hashtags": "#a"})
        self.assertEqual(db.fila("SELECT estado FROM piezas")["estado"], "guion")
        with self.assertRaises(ValueError):
            publicaciones.aprobar(pid)

    def test_seguridad(self):
        self.assertEqual(self.pedir("/gasto", {"concepto": "x", "monto": "1"})[0], 403)
        self.assertEqual(self.pedir("/", Host="malo.com")[0], 403)
        html = self.pedir("/gasto", {"ficha": panel.FICHA, "concepto": "x", "monto": "mil"})[1].decode()
        self.assertTrue(re.search("debe ser un número", html))


if __name__ == "__main__":
    unittest.main()
