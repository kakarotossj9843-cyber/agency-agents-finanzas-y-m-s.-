# ULTRA PRODUCTION PACK 1.0

Formato de intercambio entre ChatGPT y el motor. Se entrega de dos maneras equivalentes:

- **ZIP** con los archivos de la tabla, en la raíz o dentro de una sola carpeta.
- **Un único JSON** pegado en el panel, con las claves `project`, `creative_brief`, `research`, `script`, `storyboard`,
  `scene_prompts`, `editing_instructions` y `quality_check`. Las imágenes se suben después.

| Archivo | Obligatorio | Contenido |
|---|---|---|
| `project.json` | Sí | `title`, `topic`, `language`, `duration_s`, `formats` |
| `storyboard.json` | Sí | `{"scenes": [...]}` |
| `assets/` | Sí, salvo en borrador | png, jpg, webp, mp4, mov, webm, mkv, m4v, mp3, wav, m4a, ogg, aac, flac, opus |
| `creative_brief.md`, `research.md`, `script.md` | No | Contexto creativo; se conserva |
| `narration.txt` | No | Se compara con el storyboard y se avisa si difieren |
| `scene_prompts.json` | No | `{"s01": "prompt"}` |
| `editing_instructions.json` | No | Aspecto, música, subtítulos y ajustes por escena |
| `subtitles.srt` | No | Se conserva; el definitivo se genera con los tiempos reales de la voz |
| `quality_check.json` | No | Comprobaciones creativas para la revisión de ChatGPT |

## Escena

```json
{
  "id": "s01",
  "duration": 6,
  "narration": "Texto literal que dice la voz.",
  "on_screen_text": "TEXTO CORTO",
  "visual_prompt": "Prompt de la imagen",
  "search_query": "Piura flood | flooded street",
  "asset": "assets/s01.png",
  "asset_vertical": "assets/s01_v.png",
  "asset_horizontal": "assets/s01_h.png",
  "foreground": "assets/s01_sujeto.png",
  "narration_audio": "assets/s01_voz.mp3",
  "camera": "zoom_in",
  "transition": "fade",
  "sfx": ["impacto", {"asset": "assets/puerta.wav", "at": 1.5, "volume_db": -6}],
  "ambience": "lluvia",
  "editing": {"intensity": 1.0, "focus": [0.5, 0.4], "fit": "auto", "look": "frio", "transition_duration": 0.5, "clip_start": 2}
}
```

- `search_query`: búsquedas para las fotos automáticas, de la más concreta a la más general, separadas por `|`.
- `world3d`: escena 3D animada en lugar de imagen, por ejemplo `{"type": "oceano", "hora": "noche", "tormenta": true}`. Tipos: `oceano`, `fondo_marino`, `globo`, `montanas`, `ciudad`, `desierto`, `playa`, `espacio`, `particulas`. El encargo para ChatGPT detalla los extras de cada uno.
- `asset_vertical` y `asset_horizontal` tienen prioridad en su formato. Con `asset` basta.
- `foreground` es un PNG con transparencia que se mueve distinto que el fondo y crea profundidad.
- `narration_audio` sustituye a la voz sintética en esa escena.
- `transition` es la **entrada** a la escena; la primera siempre entra en corte.
- `fit`: `auto`, `cover` (recorta) o `blur` (imagen entera sobre fondo desenfocado).
- Si la narración no cabe en `duration`, la escena se alarga y el informe lo avisa. El texto nunca se recorta.

| Campo | Valores |
|---|---|
| `camera` | static, zoom_in, zoom_out, pan_left, pan_right, pan_up, pan_down, ken_burns |
| `transition` | cut, fade, fadeblack, fadewhite, dissolve, slideleft, slideright, slideup, slidedown, smoothleft, smoothright, smoothup, smoothdown, wipeleft, wiperight, circleopen, circleclose, zoomin, hblur |
| `sfx`, `ambience` | whoosh, impacto, subida, lluvia, viento, mar, latido, o un archivo de `assets/` |

## editing_instructions.json

```json
{
  "look": "cinematografico",
  "transition_default": "fade",
  "music": {"builtin": "tension", "asset": "assets/tema.mp3", "volume_db": 0, "enabled": true},
  "subtitles": {"style": "viral", "position": "abajo", "highlight_color": "#FFD400", "enabled": true},
  "scenes": {"s03": {"intensity": 1.6}}
}
```

`look`: neutro, cinematografico, calido, frio, documental, vibrante. `music.builtin`: calma, tension, esperanza, epico, none.
`subtitles.style`: viral o clasico. `position`: abajo o centro.

## Devolución a ChatGPT

«Descargar informe para ChatGPT» entrega un ZIP con `informe_produccion.md`, `informe_calidad.json`, `subtitulos.srt` y una
lámina de fotogramas por formato. Súbelo a ChatGPT para que evalúe el resultado. Si propone cambios, importa el paquete
corregido en el mismo proyecto: el anterior queda guardado en `historial/`.
