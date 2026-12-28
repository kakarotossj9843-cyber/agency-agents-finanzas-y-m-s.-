"""ULTRA ORCHESTRATOR: cola persistente en SQLite, estados, reintentos, parada y reanudación."""
import json
import shutil
import threading
import time
import traceback
import uuid

from . import calidad, clips, config, db, eleven, ff, ia, imagenes, pack, proyectos, render, sonido, subs, voz

INTENTOS = 3  # por etapa, para fallos técnicos


class Espera(Exception):
    """La producción no ha fallado: necesita algo del usuario."""

    def __init__(self, motivo, texto):
        super().__init__(texto)
        self.motivo = motivo


class Definitivo(Exception):
    """Error que reintentar no arregla."""


class Orquestador:
    def __init__(self):
        self._aviso = threading.Condition()
        self._activas = {}
        self._fin = False
        self._hilos = []

    # --- API pública ---
    def arrancar(self):
        for p in db.filas("SELECT id FROM producciones WHERE en_cola=1"):
            db.evento(p["id"], "El sistema se reinició: la producción continúa desde lo ya hecho", "aviso")
        for i in range(config.MAX_TAREAS):
            h = threading.Thread(target=self._bucle, name=f"ultra-{i}", daemon=True)
            h.start()
            self._hilos.append(h)

    def apagar(self):
        self._fin = True
        for ej in list(self._activas.values()):
            ej.cancelar()
        with self._aviso:
            self._aviso.notify_all()
        for h in self._hilos:
            h.join(timeout=10)

    def lanzar(self, proyecto, opciones):
        proyectos.obtener(proyecto)
        with self._aviso:
            proyectos.libre(proyecto)
            previa = db.fila("SELECT id FROM producciones WHERE proyecto=? AND espera IS NOT NULL AND estado NOT IN "
                             "('COMPLETED','FAILED') ORDER BY creado DESC LIMIT 1", proyecto)
            if previa:  # retoma la que esperaba materiales o estaba detenida
                pid = previa["id"]
                db.actualizar(pid, en_cola=1, espera=None, error=None, opciones=opciones, detalle="En cola")
                db.evento(pid, "Reanudada")
            else:
                pid, t = uuid.uuid4().hex[:12], time.time()
                db.ejecutar("INSERT INTO producciones(id,proyecto,estado,en_cola,detalle,opciones,creado,actualizado) "
                            "VALUES(?,?,'RECEIVED',1,'En cola',?,?,?)", pid, proyecto,
                            json.dumps(opciones, ensure_ascii=False), t, t)
                db.evento(pid, "Producción recibida")
            self._aviso.notify_all()
        return db.produccion(pid)

    def detener(self, pid):
        with self._aviso:
            p = db.produccion(pid)
            if not p or not p["en_cola"]:
                return p
            db.actualizar(pid, en_cola=0, espera="usuario", detalle="Detenida; se puede reanudar")
            db.evento(pid, "Detenida por el usuario", "aviso")
            if pid in self._activas:
                self._activas[pid].cancelar()
        return db.produccion(pid)

    # --- trabajo ---
    def _bucle(self):
        while not self._fin:
            with self._aviso:
                p = next((x for x in db.filas("SELECT id FROM producciones WHERE en_cola=1 ORDER BY creado")
                          if x["id"] not in self._activas), None)
                if not p:
                    self._aviso.wait(30)
                    continue
                pid = p["id"]
                ej = self._activas[pid] = ff.Ejecutor()
            try:
                Produccion(pid, ej).correr()
            except ff.Cancelado:
                pass  # el estado ya lo fijó detener(); si es un apagado, sigue en cola
            except Espera as e:
                db.actualizar(pid, en_cola=0, espera=e.motivo, detalle=str(e))
                db.evento(pid, str(e), "aviso")
            except Exception as e:  # noqa: BLE001 - frontera del hilo: todo fallo queda registrado
                texto = str(e) or type(e).__name__
                db.actualizar(pid, estado="FAILED", en_cola=0, error=texto[-1500:], detalle="Ha fallado",
                              terminado=time.time())
                db.evento(pid, texto, "error")
                if not isinstance(e, (Definitivo, pack.ErrorPack, voz.ErrorVoz, eleven.ErrorEleven, ff.ErrorFF)):
                    db.evento(pid, traceback.format_exc()[-1900:], "error")
            finally:
                with self._aviso:
                    self._activas.pop(pid, None)


class Produccion:
    def __init__(self, pid, ej):
        self.pid, self.ej = pid, ej
        self.p = db.produccion(pid)
        self.proy = proyectos.obtener(self.p["proyecto"])
        self.dir = proyectos.carpeta(self.proy["id"])
        self.base = self.dir / "pack"
        self.op = {**db.ajustes(), **self.p["opciones"]}
        self._ultimo = 0.0
        self.t0 = time.time()

    def estado(self, estado, progreso, detalle):
        self.ej.comprobar()
        db.actualizar(self.pid, estado=estado, progreso=progreso, detalle=detalle)
        db.evento(self.pid, f"{estado}: {detalle}")

    def avance(self, progreso, detalle):
        if time.time() - self._ultimo > 0.8:
            self._ultimo = time.time()
            db.actualizar(self.pid, progreso=round(progreso, 4), detalle=detalle)

    def etapa(self, nombre, fn):
        for n in range(1, INTENTOS + 1):
            try:
                return fn()
            except (ff.ErrorFF, OSError) as e:
                if n == INTENTOS or isinstance(e, OSError) and e.errno == 28:
                    raise
                db.actualizar(self.pid, intentos=db.produccion(self.pid)["intentos"] + 1)
                db.evento(self.pid, f"{nombre}: intento {n} fallido, se reintenta. {str(e)[-500:]}", "aviso")
                time.sleep(n)
                self.ej.comprobar()

    def correr(self):
        formatos = [f for f in config.FORMATOS if f in self.op["formatos"]]
        if not formatos:
            raise Definitivo("Elige al menos un formato")
        cal, fps, borrador = self.op["calidad"], int(self.op["fps"]), bool(self.op.get("borrador"))
        if not (self.base / "storyboard.json").is_file():
            self.estado("RECEIVED", 0, "Esperando el paquete creativo de ChatGPT")
            raise Espera("pack", "Falta el paquete creativo: copia el encargo en ChatGPT e importa su respuesta")

        self.estado("VALIDATING", 0.01, "Comprobando el paquete")
        inf = pack.validar(self.base, formatos)
        for a in inf["avisos"]:
            db.evento(self.pid, a, "aviso")
        if inf["errores"]:
            raise Definitivo("Paquete no válido: " + "; ".join(inf["errores"][:6]))
        p = pack.cargar(self.base)
        self.estado("CREATIVE_READY", 0.02, f"Guion correcto: {inf['escenas']} escenas, {inf['duracion']:.0f} s")
        gasto = self.clips(formatos) if self.op.get("clips") else 0
        if gasto:
            inf, p = pack.validar(self.base, formatos), pack.cargar(self.base)
        if self.op.get("imagenes") and any(f["campo"] == "asset" for f in inf["faltan"]):
            self.rellenar(p, [f["escena"] for f in inf["faltan"] if f["campo"] == "asset"], formatos)
            inf = pack.validar(self.base, formatos)
            if inf["errores"]:
                raise Definitivo("Paquete no válido: " + "; ".join(inf["errores"][:6]))
            p = pack.cargar(self.base)
        if inf["faltan"] and not borrador:
            raise Espera("recursos", "Faltan recursos en: " + ", ".join(
                dict.fromkeys(f["escena"] for f in inf["faltan"])))
        self.espacio(inf["duracion"], len(formatos), cal)
        self.estado("ASSETS_READY", 0.03, "Recursos completos" if not inf["faltan"] else
                    f"Borrador: {len(inf['faltan'])} recursos de relleno")

        trabajo = self.dir / "trabajo"
        cvoz = trabajo / "voz"
        cvoz.mkdir(parents=True, exist_ok=True)
        if any(e["narration"] and not e.get("narration_audio") for e in p["escenas"]):
            prov, nombre = voz.elegir(self.op)
        else:
            prov, nombre = "archivo", ""
        self.estado("EDITING", 0.04, "Creando la narración")
        voces = []
        for i, e in enumerate(p["escenas"]):
            voces.append(self.etapa("Voz", lambda: voz.locutar(self.base, e, self.op, cvoz, self.ej)))
            self.avance(0.04 + 0.12 * (i + 1) / len(p["escenas"]), f"Narración {i + 1} de {len(p['escenas'])}")
        plan = render.planificar(p, voces, fps)
        for a in plan["avisos"]:
            db.evento(self.pid, a, "aviso")
        db.actualizar(self.pid, progreso=0.17, detalle="Mezclando voz, música y efectos")
        audio = trabajo / "audio.m4a"
        info = {}

        def mezclar(pico=sonido.PICO_FINAL):
            m = sonido.elegir_musica(self.base, p["edicion"], self.musica_usuario(), trabajo, self.ej)
            info["musica"] = m[0].name if m else "ninguna"
            info["silencio"] = sonido.mezclar(plan, self.base, m, trabajo, audio, self.ej, pico)["silencio"]

        self.etapa("Sonido", mezclar)

        self.estado("RENDERING", 0.2, "Renderizando")
        destino = self.dir / "exportaciones" / self.pid
        destino.mkdir(parents=True, exist_ok=True)
        slug = pack.nombre_seguro(self.proy["titulo"].lower())[:50]
        total = sum(e["n"] for e in plan["escenas"]) * len(formatos)
        hechos = {"n": 0}

        def renderizar(f):
            nombre_f = config.FORMATOS[f][0]
            antes = hechos["n"]

            def avisar(n, parcial=False):
                x = hechos["n"] + n
                if not parcial:
                    hechos["n"] = x
                self.avance(0.2 + 0.7 * min(1, x / total), f"Vídeo {nombre_f}: {min(100, 100 * x // total)} % del total")

            sal = destino / f"{slug}_{nombre_f}_{f.replace(':', 'x')}.mp4"
            try:
                render.Render(self.base, trabajo, plan, p["edicion"], f, cal, self.ej, borrador, avisar).montar(
                    p["escenas"], audio, sal)
            except ff.ErrorFF:
                hechos["n"] = antes
                raise
            return sal

        videos = {f: self.etapa(f"Render {f}", lambda: renderizar(f)) for f in formatos}
        (destino / "subtitulos.srt").write_text(subs.srt(plan), encoding="utf-8")

        creditos = imagenes.texto_creditos(self.base, p["escenas"])
        if creditos:
            (destino / "creditos.txt").write_text(creditos, encoding="utf-8")

        self.estado("QUALITY_CHECK", 0.92, "Revisando los vídeos")
        revisar = lambda: {f: calidad.revisar(v, plan, f, cal, trabajo / "voz.wav", info["silencio"], self.ej, borrador)
                           for f, v in videos.items()}  # noqa: E731
        qc = self.etapa("Control de calidad", revisar)
        correcciones = []
        if not all(q["ok"] for q in qc.values()):
            malas = [(f, x) for f, q in qc.items() for x in q["pruebas"] if not x["ok"]]
            tipos = {x["tipo"] for _, x in malas}
            correcciones = [f"{f} · {x['prueba']}: {x['detalle']}" for f, x in malas]
            db.evento(self.pid, "Calidad: se intenta corregir. " + "; ".join(correcciones), "aviso")
            if tipos & {"audio", "video"}:
                if "audio" in tipos:
                    self.etapa("Sonido", lambda: mezclar(sonido.PICO_FINAL - 2))
                for f in {f for f, x in malas if x["tipo"] == "video"}:
                    for viejo in trabajo.glob(f"{config.FORMATOS[f][0][0]}[0-9][0-9][0-9]_*"):
                        viejo.unlink()
                hechos["n"] = 0
                videos = {f: self.etapa(f"Render {f}", lambda: renderizar(f)) for f in formatos}
                qc = self.etapa("Control de calidad", revisar)
        ok = all(q["ok"] for q in qc.values())
        res = {
            "ok": ok, "duracion": round(plan["dur"], 2), "pedida": self.proy["duracion"], "calidad": cal, "fps": fps,
            "voz": f"{prov} {nombre}".strip(), "musica": info["musica"], "borrador": borrador and bool(inf["faltan"]),
            "clips_usd": gasto,
            "segundos_proceso": round(time.time() - self.t0), "avisos": inf["avisos"] + plan["avisos"],
            "corregido": correcciones if ok else [], "qc": qc, "creditos": creditos,
            "videos": {f: {"archivo": v.name, "mb": round(v.stat().st_size / 1e6, 1)} for f, v in videos.items()},
            "escenas": [{"id": e["id"], "inicio": round(e["inicio"], 2), "duracion": round(e["dur"], 2)}
                        for e in plan["escenas"]]}
        self.laminas(videos, plan["dur"], destino)
        pack.escribir_json(destino / "informe_calidad.json", res)
        (destino / "informe_produccion.md").write_text(informe_md(self.proy, res), encoding="utf-8")
        db.actualizar(self.pid, resultado=res)
        if not ok:
            raise Definitivo("El control de calidad no se superó: " + "; ".join(
                f"{f} · {x['prueba']}: {x['detalle']}" for f, q in qc.items() for x in q["pruebas"] if not x["ok"]))
        self.ej.comprobar()
        db.actualizar(self.pid, estado="COMPLETED", en_cola=0, progreso=1, detalle="Vídeos terminados",
                      terminado=time.time())
        db.evento(self.pid, f"COMPLETED: {len(videos)} vídeos en {res['segundos_proceso']} s")
        for x in trabajo.iterdir():  # la exportación ya está verificada: solo se conserva la voz
            if x.name != "voz":
                shutil.rmtree(x, ignore_errors=True) if x.is_dir() else x.unlink()

    def clips(self, formatos):
        """Clips con IA de Google ya autorizados. Devuelve los dólares gastados, según la tarifa de Google."""
        aut = self.op["clips"]
        try:
            n, fallos = clips.crear(self.proy["id"], self.base, aut, self.ej, lambda i, t: db.actualizar(
                self.pid, detalle=f"Creando clips con IA: {i} de {t}. Cada uno tarda uno o varios minutos"))
        except clips.ErrorClip as x:
            raise Espera("recursos", f"Clips con IA: {x}. Lo ya creado se conserva.") from None
        usd = clips.gastado(aut["autorizacion"])
        db.evento(self.pid, f"{n} clips creados con IA de Google; gasto aproximado: {usd:.2f} $ de {aut['usd']:.2f} $")
        for e, x in fallos:
            db.evento(self.pid, f"{e}: sin clip de vídeo: {x}", "aviso")
        return usd

    def rellenar(self, p, faltan, formatos):
        """Consigue las imágenes que faltan (fotos libres o IA). Lo que no salga queda como recurso pendiente."""
        escenas = [e for e in p["escenas"] if e["id"] in set(faltan)]
        con_ia = self.op["imagenes"] == "ia"
        medida = ia.tamano(len(escenas) * len(formatos))
        seguidos = 0
        for n, e in enumerate(escenas, 1):
            self.ej.comprobar()
            db.actualizar(self.pid, detalle=f"{'Creando imágenes' if con_ia else 'Buscando fotos'}: {n} de {len(escenas)}")
            try:
                if con_ia:
                    ia.crear(self.base, e, p["edicion"], formatos, medida, self.ej)
                    db.evento(self.pid, f"{e['id']}: imagen creada con IA")
                else:
                    f = imagenes.conseguir(self.base, e, p["proyecto"], self.ej)
                    db.evento(self.pid, f"{e['id']}: foto «{f['titulo']}» ({f['licencia']}), búsqueda «{f['busqueda']}»"
                              if f else f"{e['id']}: no hay ninguna foto libre adecuada", "info" if f else "aviso")
                seguidos = 0
            except (imagenes.SinRed, ia.ErrorIA) as x:
                db.evento(self.pid, f"{e['id']}: sin imagen: {x}", "aviso")
                seguidos += 1
                if getattr(x, "parar", False):
                    raise Espera("recursos", f"Imágenes con IA: {x}. Lo ya creado se conserva.") from None
                if seguidos == 2:  # no insistir contra un servicio caído
                    db.evento(self.pid, "El servicio no responde; reanuda más tarde o sube tus imágenes", "aviso")
                    return

    def musica_usuario(self):
        m = self.op.get("musica")
        if not m or m == "ninguna":
            return m
        r = config.BIBLIOTECA / pack.nombre_seguro(m)
        if not r.is_file():
            raise Definitivo(f"No está en la biblioteca: {m}")
        return r

    def espacio(self, dur, n, cal):
        mb = {"borrador": 0.6, "720p": 1.2, "1080p": 2.5}[cal] * max(dur, 30) * n * 2 + 250
        libre = shutil.disk_usage(self.dir).free / 1e6
        if libre < mb:
            raise Espera("recursos", f"Poco espacio: hacen falta {mb:.0f} MB y quedan {libre:.0f} MB")

    def laminas(self, videos, dur, destino):
        """Hoja de fotogramas para que ChatGPT (o el usuario) revise el resultado de un vistazo."""
        for f, v in videos.items():
            s = destino / f"lamina_{config.FORMATOS[f][0]}.jpg"
            try:
                self.ej.ffmpeg(["-i", v, "-vf", f"fps=12/{dur:.3f},scale={'270:-2' if f == '9:16' else '480:-2'},"
                                f"tile={'6x2' if f == '9:16' else '4x3'}", "-frames:v", 1, "-q:v", 4, s], [s])
            except ff.ErrorFF as e:
                db.evento(self.pid, f"No se pudo crear la lámina: {str(e)[-200:]}", "aviso")


def informe_md(proy, r):
    l = [f"# Informe de producción: {proy['titulo']}", "",
         f"- Resultado: {'APROBADO' if r['ok'] else 'NO APROBADO'}{' (BORRADOR con imágenes de relleno)' if r['borrador'] else ''}",
         f"- Duración: {r['duracion']} s (pedida: {r['pedida']} s)", f"- Calidad: {r['calidad']} a {r['fps']} fps",
         f"- Voz: {r['voz']}", f"- Música: {r['musica']}",
         *([f"- Clips con IA de Google: unos {r['clips_usd']:.2f} dólares"] if r.get("clips_usd") else []), "", "## Archivos", ""]
    l += [f"- {f}: {v['archivo']} ({v['mb']} MB)" for f, v in r["videos"].items()]
    for f, q in r["qc"].items():
        l += ["", f"## Control de calidad {f}", "", "| Prueba | Resultado | Medida |", "|---|---|---|"]
        l += [f"| {x['prueba']} | {'correcto' if x['ok'] else 'FALLO'} | {x['detalle']} |" for x in q["pruebas"]]
    l += ["", "## Escenas", "", "| Escena | Inicio | Duración |", "|---|---|---|"]
    l += [f"| {e['id']} | {e['inicio']} s | {e['duracion']} s |" for e in r["escenas"]]
    if r["creditos"]:
        l += ["", "## Créditos", "", r["creditos"].strip()]
    if r["avisos"] or r["corregido"]:
        l += ["", "## Avisos para la dirección creativa", ""]
        l += [f"- {a}" for a in r["avisos"]] + [f"- Corregido automáticamente: {a}" for a in r["corregido"]]
    return "\n".join(l) + "\n"
