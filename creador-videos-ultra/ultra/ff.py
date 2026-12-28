"""Ejecución controlada de FFmpeg: progreso real, cancelación inmediata y salida atómica."""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from . import config


class ErrorFF(Exception):
    pass


class Cancelado(Exception):
    pass


class Ejecutor:
    """Lanza procesos, también desde varios hilos, y permite matarlos todos a la vez."""

    def __init__(self):
        self._procs = set()
        self._cerrojo = threading.Lock()
        self.cancelado = threading.Event()

    def cancelar(self):
        self.cancelado.set()
        with self._cerrojo:
            for p in self._procs:
                if p.poll() is None:
                    p.kill()

    def comprobar(self):
        if self.cancelado.is_set():
            raise Cancelado()

    def correr(self, cmd, cwd=None, entrada=None, al_avanzar=None):
        """Devuelve (stdout, stderr). Lanza ErrorFF si el proceso termina mal."""
        with tempfile.TemporaryFile() as err:
            with self._cerrojo:
                self.comprobar()
                p = subprocess.Popen(
                    [str(c) for c in cmd], cwd=cwd, stderr=err, stdout=subprocess.PIPE,
                    stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL)
                self._procs.add(p)
            if entrada is not None:
                try:
                    p.stdin.write(entrada)
                    p.stdin.close()
                except BrokenPipeError:
                    pass
            salida = []
            try:
                for linea in p.stdout:
                    if al_avanzar and linea.startswith(b"frame="):
                        al_avanzar(int(linea[6:].strip() or 0))
                    elif not al_avanzar:
                        salida.append(linea)
            except BaseException:
                p.kill()
                raise
            finally:
                p.stdout.close()
                codigo = p.wait()
                with self._cerrojo:
                    self._procs.discard(p)
            err.seek(0)
            texto = err.read().decode("utf-8", "replace")
        self.comprobar()
        if codigo != 0:
            raise ErrorFF(f"{Path(str(cmd[0])).name} terminó con código {codigo}: {texto.strip()[-900:]}")
        return b"".join(salida), texto

    def ffmpeg(self, args, salidas=(), cwd=None, al_avanzar=None, nivel="error"):
        """Escribe a ficheros .part y solo los renombra si FFmpeg acabó bien.

        En `args`, cada ruta de `salidas` debe aparecer tal cual.
        """
        parciales = {str(s): str(Path(s).with_name("part_" + Path(s).name)) for s in salidas}
        cmd = [config.FFMPEG, "-hide_banner", "-nostdin", "-y", "-v", nivel]
        if al_avanzar:
            cmd += ["-nostats", "-progress", "pipe:1"]
        cmd += [parciales.get(str(a), str(a)) for a in args]
        try:
            res = self.correr(cmd, cwd=cwd, al_avanzar=al_avanzar)
        except BaseException:
            for q in parciales.values():
                Path(q).unlink(missing_ok=True)
            raise
        for s, q in parciales.items():
            os.replace(q, s)
        return res


FORMATOS_OK = ("png_pipe", "jpeg_pipe", "webp_pipe", "webp", "image2", "mov,mp4", "matroska", "mp3", "wav",
               "ogg", "aac", "flac")


def sondear(ruta, contar=False, ej=None):
    """ffprobe resumido. Rechaza contenedores raros (listas HLS disfrazadas, etc.)."""
    cmd = [config.FFPROBE, "-v", "error", "-protocol_whitelist", "file", "-show_streams", "-show_format", "-of",
           "json"]
    if contar:
        cmd += ["-count_packets"]
    out, _ = (ej or Ejecutor()).correr(cmd + [ruta])
    d = json.loads(out)
    nombre = d.get("format", {}).get("format_name", "")
    if not nombre.startswith(FORMATOS_OK):
        raise ErrorFF(f"formato no admitido: {nombre or 'desconocido'}")
    r = {"formato": nombre, "duracion": float(d["format"].get("duration") or 0), "video": None, "audio": None}
    for s in d.get("streams", []):
        if s["codec_type"] == "video" and not r["video"] and not s.get("disposition", {}).get("attached_pic"):
            num, den = (s.get("avg_frame_rate") or "0/1").split("/")
            w, h = s["width"], s["height"]
            giro = next((abs(int(x["rotation"])) for x in s.get("side_data_list", []) if "rotation" in x), 0)
            if giro % 180 == 90:
                w, h = h, w
            r["video"] = {"w": w, "h": h, "codec": s["codec_name"], "fps": float(num) / (float(den) or 1),
                          "cuadros": int(s.get("nb_read_packets") or 0), "dur": float(s.get("duration") or 0)}
        elif s["codec_type"] == "audio" and not r["audio"]:
            r["audio"] = {"codec": s["codec_name"], "dur": float(s.get("duration") or 0)}
    return r


def verificar(ruta):
    """Sonda y decodifica el principio del archivo: detecta los que tienen buen nombre pero mal contenido."""
    ej = Ejecutor()
    r = sondear(ruta, ej=ej)
    if r["video"] and not (r["video"]["w"] and r["video"]["h"]):
        raise ErrorFF("imagen sin dimensiones")
    ej.ffmpeg(["-xerror", "-protocol_whitelist", "file", "-t", "1", "-i", ruta, "-t", "1", "-f", "null", "-"])
    return r
