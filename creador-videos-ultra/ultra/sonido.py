"""Motor de sonido: música y efectos integrados (generados aquí, sin derechos), ducking y mezcla final."""
import wave

from . import pack, voz

HZ = 48000
LUFS_FINAL, PICO_FINAL = -14.0, -1.5
LUFS_MUSICA = -23.0

# acordes en Hz; ocho segundos por acorde
ACORDES = {
    "calma": [(130.8, 196.0, 261.6, 329.6), (110.0, 164.8, 220.0, 261.6), (87.3, 174.6, 220.0, 349.2),
              (98.0, 196.0, 246.9, 293.7)],
    "tension": [(73.4, 146.8, 174.6, 220.0), (58.3, 116.5, 174.6, 233.1), (98.0, 146.8, 196.0, 233.1),
                (55.0, 110.0, 164.8, 277.2)],
    "esperanza": [(98.0, 196.0, 246.9, 392.0), (73.4, 146.8, 220.0, 370.0), (82.4, 164.8, 246.9, 392.0),
                  (65.4, 130.8, 261.6, 392.0)],
    "epico": [(73.4, 146.8, 220.0, 293.7), (58.3, 116.5, 233.1, 293.7), (87.3, 130.8, 261.6, 349.2),
              (65.4, 130.8, 196.0, 329.6)],
}
PULSO = {"calma": 0.0, "tension": 0.5, "esperanza": 0.25, "epico": 0.8}


def musica_integrada(nombre, salida, ej):
    """Bucle perfecto de 32 s: las frecuencias se ajustan para que la onda cierre exactamente."""
    T = 32
    canales = []
    for lado in (0, 1):
        voces = []
        for k, acorde in enumerate(ACORDES[nombre]):
            tonos = "+".join(
                f"{a:.3f}*sin(2*PI*{round((f + (0.35 if lado else -0.35)) * T) / T}*t)"
                for i, f in enumerate(acorde) for f, a in ((f, 0.30 / (i + 1)), (f * 2, 0.07 / (i + 1))))
            voces.append(f"pow(max(0\\,cos(PI*(mod(t-{k * 8}+48\\,32)-16)/16))\\,2)*({tonos})")
        # pulso grave cada segundo
        golpe = f"+{PULSO[nombre] * 0.5:.2f}*exp(-7*mod(t\\,1))*sin(2*PI*55*t)" if PULSO[nombre] else ""
        canales.append("+".join(voces) + golpe)
    ej.ffmpeg(["-f", "lavfi", "-i", f"aevalsrc={'|'.join(canales)}:s=24000:d={T}", "-af",
               f"lowpass=f=2600,aresample={HZ},alimiter=limit=0.8:level=0", "-c:a", "pcm_s16le", salida], [salida])


FX = {  # (fuente lavfi, filtro, segundos)
    "whoosh": ("anoisesrc=c=pink:a=0.9:d=0.9:s=11", "bandpass=f=900:w=1400,afade=t=in:d=0.45:curve=exp,"
               "afade=t=out:st=0.45:d=0.45", 0.9),
    "impacto": ("aevalsrc='0.95*exp(-3.2*t)*sin(2*PI*(46*t+9*(1-exp(-9*t))))':d=1.8", "afade=t=out:st=1.2:d=0.6", 1.8),
    "subida": ("anoisesrc=c=white:a=0.5:d=2.2:s=5", "highpass=f=700,lowpass=f=6000,afade=t=in:d=2.0:curve=cub,"
               "afade=t=out:st=2.05:d=0.15", 2.2),
    "lluvia": ("anoisesrc=c=white:a=0.35:d=20:s=3", "highpass=f=900,lowpass=f=7500", 20),
    "viento": ("anoisesrc=c=brown:a=0.9:d=20:s=7", "bandpass=f=380:w=500,tremolo=f=0.15:d=0.6", 20),
    "mar": ("anoisesrc=c=pink:a=0.8:d=20:s=9", "lowpass=f=1300,tremolo=f=0.1:d=0.85", 20),
    "latido": ("aevalsrc='0.9*(exp(-14*mod(t,1))+0.7*exp(-14*mod(t+0.72,1)))*sin(2*PI*52*t)':d=8", "anull", 8),
}
AMBIENTES = {"lluvia", "viento", "mar", "latido"}


def _efecto(nombre, carpeta, ej):
    s = carpeta / f"fx_{nombre}.wav"
    if not s.is_file():
        src, af, _ = FX[nombre]
        ej.ffmpeg(["-f", "lavfi", "-i", src, "-af", af, "-ar", HZ, "-ac", 2, "-c:a", "pcm_s16le", s], [s])
    return s


def pista_voz(plan, salida):
    """Coloca cada locución en su muestra exacta. Escribe por bloques: memoria constante."""
    tmp = salida.with_name("part_" + salida.name)
    total = round(plan["dur"] * HZ)
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(HZ)
        pos = 0

        def silencio(hasta):
            nonlocal pos
            while pos < hasta:
                n = min(HZ, hasta - pos)
                w.writeframes(bytes(2 * n))
                pos += n

        for e in plan["escenas"]:
            if e["wav"]:
                silencio(round(e["voz_en"] * HZ))
                with wave.open(e["wav"]) as r:
                    while datos := r.readframes(HZ):
                        w.writeframes(datos)
                        pos += len(datos) // 2
        silencio(total)
    tmp.replace(salida)


def _db(v, defecto=0.0):
    return max(-40.0, min(12.0, pack._numero(v, defecto)))


def _efectos_de(plan, base, carpeta, ej):
    """[(archivo, inicio, duración o None, dB)]"""
    r = []
    for e in plan["escenas"]:
        lista = [(x, False) for x in e["sfx"]] + ([(e["ambience"], True)] if e["ambience"] else [])
        for x, amb in lista:
            d = x if isinstance(x, dict) else {"name": x}
            n = d.get("asset") or d.get("name")
            ruta = _efecto(n, carpeta, ej) if n in FX else pack.ruta_asset(base, n)
            if not ruta:
                continue
            largo = amb or n in AMBIENTES
            en = max(0.0, min(e["dur"], pack._numero(d.get("at"), 0.0)))
            r.append((ruta, e["inicio"] + en, e["dur"] - en if largo else None,
                      _db(d.get("volume_db"), -20.0 if largo else -9.0)))
    return r


def mezclar(plan, base, musica, carpeta, salida, ej, pico=PICO_FINAL):
    """Voz + música con ducking + efectos, normalizado a -14 LUFS en dos pasadas."""
    dur = plan["dur"]
    vz = carpeta / "voz.wav"
    pista_voz(plan, vz)
    pistas = []
    fx = _efectos_de(plan, base, carpeta, ej)
    for k in range(0, len(fx), 12):  # por lotes, para no abrir decenas de archivos a la vez
        lote, ent, fil = fx[k:k + 12], [], []
        for i, (ruta, t, largo, db) in enumerate(lote):
            ent += (["-stream_loop", "-1"] if largo else []) + ["-t", f"{largo or 30:.3f}", "-i", ruta]
            borde = (f",afade=t=in:d=0.5,afade=t=out:st={max(0, largo - 0.6):.3f}:d=0.6" if largo else "")
            fil.append(f"[{i}:a]aresample={HZ},aformat=channel_layouts=stereo{borde},volume={db:.1f}dB,"
                       f"adelay={round(t * 1000)}:all=1[a{i}]")
        s = carpeta / f"efectos{k // 12}.wav"
        ej.ffmpeg([*ent, "-filter_complex", ";".join(fil) + ";" + "".join(f"[a{i}]" for i in range(len(lote))) +
                   f"amix=inputs={len(lote)}:normalize=0,apad,atrim=end={dur:.4f}[m]", "-map", "[m]", "-c:a", "pcm_s16le",
                   s], [s])
        pistas.append(s)
    ent, fil, mez = ["-i", vz], [], []
    if musica:
        ruta, extra = musica
        gan = LUFS_MUSICA - voz.nivel(ruta, ej)["input_i"] + extra
        ent += ["-stream_loop", "-1", "-i", ruta]
        sal = min(2.5, dur / 4)
        fil.append(f"[0:a]aformat=channel_layouts=stereo,asplit=2[v][sc];[1:a]aresample={HZ},"
                   f"aformat=channel_layouts=stereo,volume={gan:.2f}dB,atrim=end={dur:.4f},afade=t=in:d=0.8,"
                   f"afade=t=out:st={dur - sal:.3f}:d={sal:.3f}[mu];"
                   f"[mu][sc]sidechaincompress=threshold=0.02:ratio=5:attack=40:release=500[du]")
        mez = ["[v]", "[du]"]
    else:
        fil.append("[0:a]aformat=channel_layouts=stereo[v]")
        mez = ["[v]"]
    base_n = 2 if musica else 1
    for i, p in enumerate(pistas):
        ent += ["-i", p]
        mez.append(f"[{base_n + i}:a]")
    fil.append(f"{''.join(mez)}amix=inputs={len(mez)}:normalize=0:duration=first,atrim=end={dur:.4f}[m]")
    crudo = carpeta / "mezcla.wav"
    ej.ffmpeg([*ent, "-filter_complex", ";".join(fil), "-map", "[m]", "-c:a", "pcm_f32le", crudo], [crudo])
    n = voz.nivel(crudo, ej)
    if n["input_i"] < -65:  # sin voz, música ni efectos: silencio intencionado
        af = "anull"
    else:
        limite = 10 ** ((pico - 0.5) / 20)
        af = f"volume={LUFS_FINAL - n['input_i']:.2f}dB,aresample=96000,alimiter=limit={limite:.4f}:level=0:latency=1"
    ej.ffmpeg(["-i", crudo, "-af", af, "-ar", HZ, "-c:a", "aac", "-b:a", "192k", salida], [salida])
    for p in [crudo, *pistas]:
        p.unlink(missing_ok=True)
    return {"silencio": n["input_i"] < -65}


def elegir_musica(base, edicion, biblioteca, carpeta, ej):
    """(ruta, dB extra) o None. Prioridad: elección del usuario, pack, integrada."""
    m = edicion.get("music")
    if isinstance(m, str):
        m = {"builtin": m} if m in ACORDES else {"asset": m}
    m = m if isinstance(m, dict) else {}
    extra = _db(m.get("volume_db"))
    if biblioteca == "ninguna" or (not biblioteca and (m.get("enabled") is False or m.get("builtin") == "none")):
        return None
    if biblioteca:
        return biblioteca, extra
    ruta = pack.ruta_asset(base, m.get("asset"))
    if ruta:
        return ruta, extra
    n = m.get("builtin") if m.get("builtin") in ACORDES else "calma"
    s = carpeta / f"musica_{n}.wav"
    if not s.is_file():
        musica_integrada(n, s, ej)
    return s, extra
