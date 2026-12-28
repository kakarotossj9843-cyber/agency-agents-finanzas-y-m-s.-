# Arquitectura

```
Panel web ──► API FastAPI ──► Orquestador (cola en SQLite, 1 tarea) ──► Motores ──► FFmpeg
 index.html    servidor.py     orquestador.py                          voz · subs · sonido · render · calidad
                                    │
              proyectos.py / pack.py (archivos)      db.py (estado)
```

| Módulo | Responsabilidad |
|---|---|
| `pack.py` | Leer, validar e importar packs; texto del encargo para ChatGPT |
| `proyectos.py` | Crear, duplicar, archivar, recuperar, subir recursos |
| `imagenes.py` | Fotos libres de Wikimedia Commons, sin repetir, con créditos |
| `profundidad.py` | Mapa de profundidad de una foto (Depth Anything V2 Small con onnxruntime), guardado en `trabajo/prof` |
| `mover.py` | Clips gratuitos a partir de la foto (LTX-2.5 o Wan 2.2), por la API Gradio de Spaces públicos de Hugging Face |
| `tresd.py`, `web/3d/mundos.js` | Escenas 3D: el navegador dibuja con WebGL y el servidor monta el clip exacto |
| `clips.py` | Clips de vídeo de pago con Muse Video 2 (Meta) o Gemini Omni Flash (Google): autorización, tope mensual y registro de gastos |
| `eleven.py` | Voz ElevenLabs opcional, con caché de frases pagadas |
| `ia.py`, `conectar.py` | Imágenes con FLUX.2 en Cloudflare, cuota gratuita y alta de la clave |
| `voz.py` | Proveedores de voz, una síntesis por frase, nivelado |
| `subs.py` | SRT y ASS (rótulos y palabra resaltada) |
| `sonido.py` | Música CC0, efectos sintéticos, ducking, mezcla a -14 LUFS |
| `render.py` | Línea de tiempo en fotogramas, cámara, color, transiciones, montaje |
| `calidad.py` | Mediciones sobre el archivo final |
| `orquestador.py` | Estados, reintentos, parada, reanudación, limpieza, informes |
| `ff.py` | Ejecutar procesos con progreso, cancelación y escritura atómica |

## Datos en disco

```
~/ultra-datos/
  ultra.db · biblioteca/ · voces/ · tmp/
  proyectos/<id>/pack/            materiales actuales
                 historial/vN/    packs anteriores (nunca se pisan)
                 trabajo/         piezas intermedias; se borran al completar, salvo la voz
                 exportaciones/<producción>/
```

## Estados

`RECEIVED → VALIDATING → CREATIVE_READY → ASSETS_READY → EDITING → RENDERING → QUALITY_CHECK → COMPLETED | FAILED`

Una producción puede quedar **en espera** sin fallar: `pack` (falta el paquete), `recursos` (faltan imágenes o espacio) o
`usuario` (detenida). Al reanudar conserva su identificador y su historial. Solo se marca `COMPLETED` si los archivos
finales superan todas las pruebas.

## Decisiones

- **Render por piezas.** Cada escena produce entrada, cuerpo y salida exactas al fotograma. Solo las transiciones se vuelven a
  codificar; el resto se une sin recomprimir. La memoria no crece con la duración y un cierre solo pierde la pieza en curso.
- **Cámara con `perspective`**, no con `zoompan`: el recorrido es subpíxel y no tiembla.
- **La voz manda.** Los tiempos se calculan después de sintetizar cada frase, así que la sincronía no se estima.
- **Voz Kokoro por defecto.** Con 24 frases transcritas por Whisper, limpias y con ruido, tuvo un 0,9 % de palabras mal
  entendidas; Piper 3,6 % y eSpeak 24 %. Piper queda como reserva si ya estaba instalada.
- **Dos escenas a la vez** con 4 núcleos y memoria libre; se cambia con `ULTRA_ESCENAS_A_LA_VEZ`.
- **Voces sin su paquete.** `piper-tts` no publica binarios para Android; se usan directamente `espeak` y `python-onnxruntime`, que
  Termux sí ofrece.
- **Gasto en clips.** Se apunta antes de pedir. Sin respuesta clara cuenta como gastado y no se repite; si solo falla la descarga,
  se vuelve a bajar sin pagar. Reanudar no amplía lo autorizado.
- **FastAPI 0.115 con Pydantic 1.10.** Las versiones nuevas obligan a compilar Rust en el teléfono.

## Seguridad

Solo escucha en `127.0.0.1`. Para abrirlo a la red exige `ULTRA_TOKEN`. Rechaza peticiones de otras webs, rutas fuera de la
carpeta del proyecto, ZIP manipulados y archivos cuyo contenido no coincide con su tipo.

## Llevar el render a un servidor

El motor es el mismo en Linux: instala con `instalar.sh` en el servidor, define `ULTRA_HOST` y `ULTRA_TOKEN`, y ponlo detrás de
HTTPS. Exporta el proyecto en el teléfono e impórtalo allí. El envío automático no está implementado.

## Puente ChatGPT-Claude (fase 9, sin implementar)

Hoy el puente es manual. La versión automática encajaría en la espera `pack`:

1. Un módulo `puente.py` llama a la API oficial de OpenAI con el mismo encargo de `pack.encargo()` e importa la respuesta con
   `pack.importar_json()`; después pide las imágenes y las asigna a cada escena.
2. La clave vive solo en `.env`. Es un servicio de pago por uso, aparte de cualquier suscripción.
3. Antes de cada llamada se muestra el coste estimado y se pide confirmación, con un tope mensual fijado por el usuario.
4. Cada llamada queda registrada con su coste real.
