# AHORRALAB AI ENGINE

Motor en Python para Android (Termux): crea vídeos verticales de ahorro, los pone en cola para que los apruebes y lleva la cuenta de afiliados, ventas y gastos. Funciona sin claves y sin gastar dinero.

## Instalar en Termux

Descomprime el proyecto y ejecuta:

```bash
cd ~/AHORRALAB_AI_ENGINE
bash instalar.sh
python -m app.main panel
```

Abre `http://127.0.0.1:8765` en el navegador del teléfono. No crees un entorno `venv`: Pillow se instala con `pkg` y un entorno aislado no lo vería.

Para que Android no cierre el motor, ejecuta `termux-wake-lock` antes de abrir el panel y quita a Termux la optimización de batería.

## Quién hace qué

| Automático | Necesita tu aprobación | Necesita permiso de otra empresa |
|---|---|---|
| Ideas, guion, voz, subtítulos, vídeo y miniaturas | Pasar un vídeo a la cola | Alta en cada programa de afiliados |
| Calendario, copia diaria y reintentos | Publicar en TikTok, Facebook e Instagram (lo haces tú) | API de YouTube |
| Un lote diario mientras el panel está abierto | Cada subida a YouTube | Clave de IA o de voz natural |

Si hay 7 vídeos sin revisar, deja de producir hasta que decidas sobre ellos.

## Órdenes

```bash
python -m app.main status             # estado del sistema
python -m app.main lote 3             # produce 3 vídeos ahora
python -m app.main aprobar 1          # aprueba el vídeo 1
python -m app.main investigar         # busca ideas
python -m app.main importar ventas archivo.csv
python -m app.main informe 2026-12    # resumen del mes
python -m app.main copia              # copia de seguridad
python -m app.main restaurar datos/copias/ARCHIVO.db
python -m unittest                    # pruebas; no gastan ni publican
```

Los vídeos quedan en `salida/`; la base de datos, las copias y el registro, en `datos/`.

## Ajustes (`.env`)

- **Guiones.** `plantillas` usa 14 temas propios y los que tú escribas. Con `gemini`, `anthropic` u `openai` pones tu clave y un tope en `PRESUPUESTO_IA_SOLES`. Con el tope en 0 no se hace ninguna llamada de pago. El coste es una estimación: pon también un límite en la web del proveedor.
- **Voz.** `espeak` es gratis y suena robótica. `azure` ofrece voces peruanas naturales y una capa gratuita F0 de 500 000 caracteres al mes; el motor se detiene en 450 000.
- **YouTube.** Crea en Google Cloud un cliente OAuth «App de escritorio», rellena las claves, ejecuta `youtube-conectar` y pon `PERMITIR_SUBIDAS=1`. Todo se sube en privado y tú lo haces público en YouTube Studio. Google puede exigir una auditoría de la app para publicar por API, y con la app en modo de prueba el permiso caduca a los pocos días.

## Afiliados

Registra solo productos de programas que te hayan aceptado y beneficios que puedas comprobar. Los textos con producto llevan el aviso de publicidad.

Los clics y las ventas salen del informe de tu programa: los escribes o importas un CSV. El teléfono no puede contar por sí mismo los clics de otras personas.

```
producto_id,fecha,monto,comision,estado,referencia,pieza    (ventas; pieza es opcional)
producto_id,fecha,cantidad,pieza                            (clics; pieza es opcional)
```

Los estados son `pendiente`, `confirmada`, `pagada` y `cancelada`. Importar otra vez el mismo pedido lo actualiza, no lo duplica.

## Límites

- La meta mensual es un objetivo tuyo. El motor no garantiza ingresos.
- Revisa cada vídeo: los avisos automáticos no detectan todos los errores.
- Las fuentes de ideas son la portada RSS de Google Trends para Perú y, con clave, la API de YouTube.

La tipografía Poppins se distribuye con licencia OFL (`recursos/OFL.txt`).
