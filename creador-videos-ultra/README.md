# Creador de Vídeos Ultra

Convierte un paquete creativo (guion, escenas e imágenes) en dos vídeos terminados: vertical 9:16 y horizontal 16:9.
Funciona dentro del teléfono, sin cuentas, sin claves y sin coste.

**Reparto:** tú pones el tema, ChatGPT investiga, escribe y dibuja, y este programa monta, locuta, subtitula, renderiza y revisa.

## Instalar en Android (Termux)

1. Instala **Termux desde F-Droid** o desde su GitHub. La versión de Google Play tiene limitaciones.
2. Abre Termux y pega esto:

```bash
pkg upgrade -y
pkg install -y git
git clone https://github.com/kakarotossj9843-cyber/agency-agents-finanzas-y-m-s.-.git ultra
cd ultra/creador-videos-ultra
bash instalar.sh
```

El primer paso actualiza Termux. Si sale `CANNOT LINK EXECUTABLE "ffmpeg"`, es que quedaron paquetes viejos: repite
`pkg upgrade -y` y `bash instalar.sh`.

Se descargan unos 93 MB de voz natural en español. Hace falta conexión solo para instalar.

3. Cada vez que quieras usarlo:

```bash
cd ~/ultra/creador-videos-ultra && bash iniciar.sh
```

El panel se abre en el navegador, en `http://127.0.0.1:8765`. No cierres Termux mientras produce. En los ajustes de batería
de Android, pon Termux en «Sin restricciones»; si no, el sistema puede cerrarlo a mitad del render.

## Hacer un vídeo

1. En **Nuevo**, escribe el tema y crea el proyecto.
2. Pulsa **Copiar encargo para ChatGPT** y pégalo en ChatGPT.
3. Copia su respuesta, pégala en el proyecto e impórtala. También admite un ZIP.
4. Imágenes: sube las que haya creado ChatGPT (todas a la vez, si quieres) o deja que el programa busque **fotos reales gratis**.
5. Pulsa **Iniciar producción**. Si alguna foto no encaja, cámbiala con **Otra foto** y vuelve a producir. Al acabar, descarga los vídeos y el informe para ChatGPT.

Para ver el resultado antes de nada, pulsa **Probar el ejemplo**.

## Imágenes con IA gratis (Cloudflare)

1. Crea una cuenta gratuita en <https://dash.cloudflare.com/sign-up>. No actives ningún plan de pago.
2. Abre <https://dash.cloudflare.com/?to=/:account/ai/workers-ai> y pulsa **Use REST API**.
3. Pulsa **Create a Workers AI API Token**, confirma con **Create API Token** y copia la clave. Copia también el **Account ID**.
4. En Termux: `bash conectar_cloudflare.sh`. Pega los dos datos y vuelve a abrir el programa con `bash iniciar.sh`.

La clave es secreta: no la compartas ni la pegues en un chat. Cloudflare regala 10 000 neuronas al día. Un vídeo de 60 segundos
en los dos formatos gasta unas 5000, así que alcanza para unos dos al día. Al agotarse, la producción queda en espera y se
reanuda al día siguiente. En un documental, no presentes una imagen de IA como si fuera una foto real de los hechos.

## Animar tus imágenes en 3D

Pulsa **Animar las fotos en 3D** en el proyecto, o **Animar esta foto** en una escena. El programa calcula qué está cerca y qué
está lejos en tu imagen y mueve la cámara dentro de ella. Sirve cualquier foto o dibujo y la imagen no se cambia por otra.
**Quitar animación** devuelve la foto original.

Se mueve la cámara, no el sujeto: un pato no nadará. Para eso hay cuatro caminos.

### Mover al sujeto gratis (Hugging Face)

1. Crea una cuenta gratuita en <https://huggingface.co/join> y confirma tu correo. No actives el plan PRO.
2. Abre <https://huggingface.co/settings/tokens>, pulsa **Create new token**, elige el tipo **Read** y copia la clave.
3. En Termux: `bash conectar_huggingface.sh`. Pega la clave y vuelve a abrir el programa con `bash iniciar.sh`.
4. Pulsa **Mover al sujeto con IA** en una escena o en todo el proyecto.

Usa LTX-2.5 en un servidor público y gratuito y, si falla, Wan 2.2. Tu cuenta incluye unos 5 minutos de cálculo cada 24 horas,
que dan para unos 5 clips de hasta 5 segundos; al agotarse da un aviso y no cobra. Los clips salen a 576p y el montaje los
amplía. La licencia de LTX permite uso comercial a quien ingrese menos de 10 millones de dólares al año. Se envían la foto recortada y su descripción: no lo uses con fotos privadas. El servicio es de terceros y puede tener
cola o dejar de funcionar.

### Mover al sujeto gratis con Meta AI

1. En «Clips con Meta AI o Google Flow», pulsa **Guardar la imagen**.
2. Pulsa **Copiar texto y abrir Meta AI**. Sube la imagen, toca **Animar** y pega el texto.
3. Guarda el vídeo en el teléfono y colócalo con **Subir el clip**.

No necesita clave. Meta no publica cuántos clips permite y puede faltar **Animar** en algún país. La clave es otra cosa:

### Mover al sujeto con la clave de Muse, de Meta (de pago)

1. Entra en <https://dev.meta.ai> con tu cuenta, añade un método de pago y crea una clave API.
2. En Termux: `bash conectar_muse.sh`. Pega la clave, elige tu tope mensual y vuelve a abrir el programa.
3. En una escena con foto, pulsa **Mover con Muse**. Verás el precio y tendrás que aceptarlo.

Cuesta 0,08 dólares por segundo, con un mínimo de 4 segundos: 0,32 dólares el clip más corto. Sale a 720p. Se envían a Meta la
foto y su descripción. Muse usa tu foto como referencia, así que el encuadre puede variar un poco. Si no funciona en tu país,
Meta lo avisa al entrar.

### Mover al sujeto con Google Flow

Da mejor calidad y gasta tus créditos de Flow. En «Clips con Meta AI o Google Flow» pulsa **Guardar la imagen**, añádela en
Flow como primer fotograma, pega el texto copiado y sube el clip que te dé.

**Escenario 3D** es otra cosa: sustituye la imagen por un mundo ya hecho. Hay nueve: mar con barco, fondo del mar, globo
terráqueo, montañas, ciudad, desierto, playa con palmeras, espacio y partículas. El programa propone uno según el texto y
ChatGPT puede elegirlo con `world3d`.

Todo lo dibuja Chrome con el chip gráfico del teléfono, así que deja la pantalla abierta hasta que termine. Si va lento o falta
memoria, usa 720p.

## Costes y privacidad

| Pieza | Coste | ¿Sale algo del teléfono? |
|---|---|---|
| FFmpeg, voces Kokoro, Piper y eSpeak, música CC0 y efectos integrados | Gratis | No |
| Fotos de Wikimedia Commons (opcional) | Gratis, con licencia libre | Sí, unas pocas palabras de búsqueda por escena |
| Imágenes con IA de Cloudflare (opcional) | Gratis hasta la cuota diaria, con cuenta propia | Sí, la descripción visual de cada escena |
| Animación 3D de fotos (Depth Anything V2 Small, Apache 2.0) y escenarios 3D (Three.js) | Gratis, las dibuja el propio teléfono | No |
| Movimiento con IA en Hugging Face (opcional) | Gratis hasta la cuota diaria, con cuenta propia | Sí, la foto recortada y la descripción de cada escena elegida |
| Clips con Muse, de Meta (opcional) | **De pago**: 0,08 dólares por segundo, con permiso y tope mensual | Sí, la foto y la descripción de las escenas elegidas |
| Clips con IA de Google (opcional) | **De pago**: por segundo de vídeo, con permiso y tope mensual | Sí, la descripción visual de las escenas elegidas |
| Voz ElevenLabs (opcional) | **De pago**: gasta créditos de tu cuenta | Sí, la narración |
| Voz Edge (opcional, desactivada) | Gratis, servicio no oficial | Sí, el texto del guion va a Microsoft |
| ChatGPT | Tu propia cuenta | Lo que tú pegues |

El programa no compra, no publica y solo usa APIs de pago si conectas tu clave y lo autorizas. Una suscripción a ChatGPT o Claude Pro no incluye crédito de API.

Para activar la voz Edge: `entorno/bin/python -m pip install edge-tts` y marca la casilla en Ajustes.

## Qué hace hoy y qué no

Funciona: gestión de proyectos, importación validada, movimientos de cámara, profundidad por capas, 19 transiciones, corrección
de color, voz, subtítulos con palabra resaltada, música con ducking, efectos, los dos formatos, cola con reintentos,
parada y reanudación, control de calidad e informes.

Límites conocidos:

- **No hay conexión automática con ChatGPT.** El intercambio es copiar y pegar. El diseño del puente está en `docs/ARQUITECTURA.md`.
- Sin paquete creativo no hay vídeo: el programa no escribe el guion.
- La mayoría de las fotos exige citar al autor: copia los créditos del informe en la descripción al publicar. Las licencias
  CC BY-SA piden además compartir las adaptaciones con la misma licencia.
- El inicio y el final de cada frase son exactos; el resaltado de cada palabra dentro de la frase es una estimación.
- El audio original de los clips no se usa.
- Está probado en Linux con las mismas versiones de Python y de las bibliotecas que usa Termux, y se ha usado en un Vivo.

## Música

Las cuatro pistas son de dominio público (CC0); autores y enlaces en `ultra/musica/LICENCIAS.txt`. Si YouTube avisa por
Content ID, disputa el aviso con ese enlace.

## Si la voz suena robótica

Falta el motor de voz natural. Repite `bash instalar.sh`: si no puede activarlo, muestra el motivo al final. También aparece en
**Ajustes**, en «Voz natural sin conexión».

## Pruebas

```bash
entorno/bin/python -m pip install pytest httpx
entorno/bin/python -m pytest tests
```

Usan FFmpeg de verdad y una carpeta de datos temporal.

## Documentación

- [Arquitectura](docs/ARQUITECTURA.md)
- [Formato ULTRA PRODUCTION PACK](docs/ULTRA_PRODUCTION_PACK.md)

Las fuentes Anton y Poppins se incluyen con su licencia OFL en `ultra/fuentes/`.
