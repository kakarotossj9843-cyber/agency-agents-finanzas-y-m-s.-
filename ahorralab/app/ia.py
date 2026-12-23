"""Proveedores de IA intercambiables, con tope de gasto mensual.

Se usa HTTP directo porque los SDK oficiales dependen de paquetes en Rust
(pydantic-core, jiter) que en Termux hay que compilar.
"""
import json

from . import config, db
from .red import pedir_json
from .registro import log

MAX_SALIDA = 6000
MODELOS = {"anthropic": "claude-opus-5-6", "gemini": "gemini-3.8-flash"}
# USD por millón de tokens (entrada, salida), tarifa oficial de diciembre de 2026.
PRECIOS = {"claude-opus-5-6": (4.0, 20.0), "claude-sonnet-5-6": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


class ErrorIA(Exception):
    pass


def activa():
    return config.get("IA_PROVEEDOR") != "plantillas"


def _precios(modelo):
    ent, sal = config.get("IA_PRECIO_ENTRADA_USD"), config.get("IA_PRECIO_SALIDA_USD")
    if ent and sal:
        return config.numero("IA_PRECIO_ENTRADA_USD"), config.numero("IA_PRECIO_SALIDA_USD")
    if modelo in PRECIOS:
        return PRECIOS[modelo]
    raise ErrorIA(f"No conozco el precio de {modelo}: rellena IA_PRECIO_ENTRADA_USD e IA_PRECIO_SALIDA_USD en .env")


def gasto_mes():
    return db.fila("SELECT COALESCE(SUM(monto),0) t FROM gastos WHERE categoria='ia' AND fecha LIKE ?",
                   f"{config.ahora():%Y-%m}%")["t"]


def _coste(precios, entrada, salida):
    return (entrada * precios[0] + salida * precios[1]) / 1e6 * config.numero("TIPO_CAMBIO")


def _anthropic(clave, modelo, sistema, texto, esquema):
    r = pedir_json("https://api.anthropic.com/v1/messages", {
        "model": modelo, "max_tokens": MAX_SALIDA, "system": sistema,
        "messages": [{"role": "user", "content": texto}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": esquema}},
    }, {"x-api-key": clave, "anthropic-version": "2023-06-01"}, espera=300)
    uso = r["usage"]
    salida = "".join(b.get("text", "") for b in r["content"] if b["type"] == "text")
    return salida, uso["input_tokens"], uso["output_tokens"], r["stop_reason"] == "end_turn", r["stop_reason"]


def _gemini(clave, modelo, sistema, texto, esquema):
    r = pedir_json(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent", {
        "systemInstruction": {"parts": [{"text": sistema}]},
        "contents": [{"role": "user", "parts": [{"text": texto}]}],
        "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": MAX_SALIDA},
    }, {"x-goog-api-key": clave}, espera=300)
    uso = r.get("usageMetadata", {})
    cand = (r.get("candidates") or [{}])[0]
    partes = cand.get("content", {}).get("parts", [])
    salida = "".join(p.get("text", "") for p in partes if not p.get("thought"))
    motivo = cand.get("finishReason", "sin respuesta")
    return (salida, uso.get("promptTokenCount", 0),
            uso.get("candidatesTokenCount", 0) + uso.get("thoughtsTokenCount", 0), motivo == "STOP", motivo)


def _openai(clave, modelo, sistema, texto, esquema):
    base = (config.get("IA_URL_BASE") or "https://api.openai.com/v1").rstrip("/")
    # OpenAI renombró el parámetro; los servicios compatibles usan el nombre antiguo.
    tope = "max_tokens" if config.get("IA_URL_BASE") else "max_completion_tokens"
    r = pedir_json(f"{base}/chat/completions", {
        "model": modelo, tope: MAX_SALIDA, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": texto}],
    }, {"Authorization": f"Bearer {clave}"}, espera=300)
    uso, op = r.get("usage", {}), r["choices"][0]
    return (op["message"].get("content") or "", uso.get("prompt_tokens", 0), uso.get("completion_tokens", 0),
            op["finish_reason"] == "stop", op["finish_reason"])


PROVEEDORES = {"anthropic": _anthropic, "gemini": _gemini, "openai": _openai}


def generar_json(sistema, texto, esquema):
    """Pide un objeto JSON. Comprueba el presupuesto antes y anota el coste después."""
    nombre = config.get("IA_PROVEEDOR")
    if nombre not in PROVEEDORES:
        raise ErrorIA(f"IA_PROVEEDOR desconocido: {nombre}")
    clave = config.exigir("IA_API_KEY")
    modelo = config.get("IA_MODELO") or MODELOS.get(nombre) or config.exigir("IA_MODELO")
    precios = _precios(modelo)
    sistema += "\nResponde solo con un objeto JSON que cumpla este esquema:\n" + json.dumps(esquema, ensure_ascii=False)
    # Peor caso: ~1 token por cada 2 caracteres y salida máxima.
    peor = _coste(precios, (len(sistema) + len(texto)) / 2, MAX_SALIDA)
    tope = config.numero("PRESUPUESTO_IA_SOLES")
    if peor > 0 and gasto_mes() + peor > tope:
        raise ErrorIA(f"Presupuesto de IA agotado: gastado S/{gasto_mes():.2f} de S/{tope:.2f} este mes")
    salida, ent, sal, completa, motivo = PROVEEDORES[nombre](clave, modelo, sistema, texto, esquema)
    coste = _coste(precios, ent, sal)
    if coste > 0:
        db.ejecutar("INSERT INTO gastos (fecha,concepto,monto,categoria) VALUES (?,?,?,'ia')",
                    config.marca(), f"{modelo}: {ent}+{sal} tokens (estimado)", coste)
    log.info("IA %s: %s+%s tokens, S/%.4f", modelo, ent, sal, coste)
    if not completa:
        raise ErrorIA(f"La IA no completó la respuesta ({motivo})")
    try:
        dato = json.loads(salida)
    except ValueError:
        raise ErrorIA("La IA no devolvió un JSON válido") from None
    if not isinstance(dato, dict) or any(c not in dato for c in esquema["required"]):
        raise ErrorIA("A la respuesta de la IA le faltan campos")
    return dato
