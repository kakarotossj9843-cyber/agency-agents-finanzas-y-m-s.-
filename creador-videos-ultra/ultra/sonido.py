"""Motor de sonido: música CC0 incluida, efectos generados aquí, ducking y mezcla final."""
import wave
from pathlib import Path

from . import pack, voz

HZ = 48000
LUFS_FINAL, PICO_FINAL = -14.0, -1.5
LUFS_MUSICA = -25.0  # al hablar baja además unos 10 dB: queda a unos 18 dB o más por debajo de la voz
MUSICA = Path(__file__).resolve().parent / "musica"  # pistas CC0; ver LICENCIAS.txt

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
                   f"aformat=channel_layouts=stereo,equalizer=f=2500:t=q:w=0.7:g=-5,volume={gan:.2f}dB,atrim=end={dur:.4f},afade=t=in:d=0.8,"
                   f"afade=t=out:st={dur - sal:.3f}:d={sal:.3f}[mu];"
                   f"[mu][sc]sidechaincompress=threshold=0.015:ratio=6:attack=25:release=600[du]")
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
    ej.ffmpeg(["-i", crudo, "-af", af, "-ar", HZ, "-c:a", "aac", "-b:a", "256k", salida], [salida])
    for p in [crudo, *pistas]:
        p.unlink(missing_ok=True)
    return {"silencio": n["input_i"] < -65}


def elegir_musica(base, edicion, biblioteca, carpeta, ej):
    """(ruta, dB extra) o None. Prioridad: elección del usuario, pack, integrada."""
    m = edicion.get("music")
    if isinstance(m, str):
        m = {"builtin": m} if m in pack.MUSICAS else {"asset": m}
    m = m if isinstance(m, dict) else {}
    extra = _db(m.get("volume_db"))
    if biblioteca == "ninguna" or (not biblioteca and (m.get("enabled") is False or m.get("builtin") == "none")):
        return None
    if biblioteca:
        return biblioteca, extra
    ruta = pack.ruta_asset(base, m.get("asset"))
    if ruta:
        return ruta, extra
    n = m.get("builtin") if m.get("builtin") in pack.MUSICAS else "calma"
    return MUSICA / f"{n}.m4a", extra
