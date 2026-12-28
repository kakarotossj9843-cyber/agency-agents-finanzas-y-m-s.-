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

## Escenas 3D

En «Imágenes que faltan» elige **Animarlas en 3D**, o pulsa **Animar en 3D** en una escena. Hay siete mundos: mar con barco,
fondo del mar, globo terráqueo, montañas, ciudad, espacio y partículas. El programa propone uno según el texto y ChatGPT puede
elegirlo con `world3d`. Cada clip dura lo mismo que su frase.

Las dibuja Chrome con el chip gráfico del teléfono, así que deja la pantalla abierta hasta que termine. Si va lento o falta
memoria, usa 720p.

## Clips con Google Flow (sin clave)

Google no ofrece una conexión con Flow, así que los textos se copian y los clips se suben a mano. El proyecto te guía:

1. Copia el encargo con **Clips de vídeo con Google Flow** elegido: ChatGPT escribirá un texto de vídeo para cada escena.
2. En **Clips con Google Flow**, pulsa **Copiar texto y abrir Flow**. Pégalo, elige vídeo, formato y duración, y descarga el clip.
3. Vuelve y pulsa **Subir el clip**. El programa pasa a la siguiente escena.

También puedes copiar la lista entera para el Agente de Flow y subir todos los clips juntos. Se colocan por nombre (s01, s02…),
por las palabras del nombre o por orden de descarga: revisa las miniaturas. La cuenta gratuita da 50 créditos al día y Google AI
Pro añade 1000 al mes; un clip de 720p gasta 3 por segundo. El sonido de los clips no se usa.

## Clips de vídeo con IA de Google (de pago, opcional)

Usa Gemini Omni Flash 1.2, el sucesor de Veo en la API de Google. Cuesta unos 0,07 dólares por segundo en 720p y 0,105 en 1080p.

1. Entra en <https://aistudio.google.com/apikey>, crea una clave y pulsa **Set up billing** en su proyecto. Google puede pedir una
   recarga mínima de 5 dólares.
2. En **Spend**, pon también un **Monthly spend cap**: es el límite que aplica Google.
3. En Termux: `bash conectar_google.sh`. Pega la clave, elige tu tope mensual y vuelve a abrir el programa con `bash iniciar.sh`.

Al producir eliges las 4 escenas clave, todas o ninguna, y ves el precio antes de autorizarlo. Un clip a medias o sin respuesta
cuenta como gastado y no se repite solo. El tope del programa es un cálculo con la tarifa publicada: el cobro real está en tu
cuenta de Google.

En redes sociales, activa la etiqueta de contenido con IA.

## Voz ElevenLabs (de pago, opcional)

`bash conectar_elevenlabs.sh` guarda tu clave en `.env`. Al crearla en ElevenLabs, dale permiso para texto a voz y para leer
voces, y ponle un límite de créditos. Nunca se usa sola: hay que elegirla en Ajustes, y antes de producir se avisa del gasto
máximo. Las frases ya creadas no se vuelven a pagar.

## Costes y privacidad

| Pieza | Coste | ¿Sale algo del teléfono? |
|---|---|---|
| FFmpeg, voces Kokoro, Piper y eSpeak, música CC0 y efectos integrados | Gratis | No |
| Fotos de Wikimedia Commons (opcional) | Gratis, con licencia libre | Sí, unas pocas palabras de búsqueda por escena |
| Imágenes con IA de Cloudflare (opcional) | Gratis hasta la cuota diaria, con cuenta propia | Sí, la descripción visual de cada escena |
| Escenas 3D programadas (Three.js) | Gratis, las dibuja el propio teléfono | No |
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
