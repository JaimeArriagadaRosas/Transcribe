# Transcribe

Transcribe es una aplicación local para **descargar y transcribir contenido al que el usuario ya tiene acceso** desde Zoom, YouTube, TikTok e Instagram, y transcribir archivos locales.

- **Zoom:** grabaciones públicas o institucionales, reutilizando sesiones locales autorizadas cuando la grabación requiere autenticación.
- **YouTube:** videos públicos y, cuando sea necesario, acceso mediante una sesión local autorizada.
- **TikTok:** videos públicos y enlaces compartidos, con sesión autorizada cuando corresponda.
- **Instagram:** Reels, publicaciones y videos de historias accesibles; admite varios videos de una publicación.
- **Archivo local:** selecciona un video o audio existente con el diálogo de archivos de Windows, sin descarga.
- **Transcripción local:** genera archivos TXT, SRT y VTT con `faster-whisper`.
- **Reanudación:** conserva el estado de los trabajos para evitar repetir descargas o continuar procesos interrumpidos.

## Flujo de trabajo

Los proveedores en línea y los archivos locales comparten el mismo procesamiento de audio y transcripción:

```text
URL
 ↓
video
 ↓
MP3 permanente
 ↓
FLAC temporal 16 kHz mono
 ↓
faster-whisper
 ↓
TXT + SRT + VTT
```

## Menú

```text
========================================
               TRANSCRIBE
========================================
1) Zoom
2) YouTube
3) TikTok
4) Instagram
5) Archivo local
6) Salir
```

Para Zoom, YouTube, TikTok e Instagram se solicita una URL y aparece `Nombre de la transcripción (Enter para nombre automático)`. Escribe un nombre personalizado o pulsa Enter para usar el título del contenido. Para archivos locales, el nombre sigue siendo obligatorio después de elegir el medio.

En una consola interactiva, la pantalla se limpia al abrir el menú y al seleccionar un trabajo. Al finalizar o cancelar un trabajo, o si ocurre un error, pulsa Enter para volver al menú; así puedes leer el resultado antes de que se limpie la pantalla.

## Zoom

Pega una URL de grabación:

```text
https://institucion.zoom.us/rec/play/...
```

El programa:

1. valida la URL;
2. comprueba si puede acceder a la grabación;
3. si requiere acceso institucional, busca una sesión válida en los navegadores configurados;
4. prepara una copia local de las cookies necesarias;
5. descarga el video;
6. genera un MP3;
7. crea un FLAC temporal para Whisper;
8. transcribe y guarda los resultados.

Transcribe **no inicia sesión por el usuario ni evade controles de acceso**. Solo reutiliza sesiones locales que ya tengan permiso para acceder al contenido.

Las cookies exportadas se almacenan únicamente en:

```text
private/zoom.cookies.txt
```

`private/` está excluido de Git.

## YouTube

Acepta URLs de YouTube y YouTube Music.

Los videos públicos se comprueban primero sin cookies. Solo si YouTube indica que hace falta autenticación se intenta reutilizar una sesión de navegador. Si el recurso requiere una sesión y el usuario ya dispone de acceso en un navegador compatible, se utiliza el mismo mecanismo local de sesión.

La descarga limita el video a una altura máxima configurable, por defecto **720p**, porque la prioridad del proyecto es obtener el audio y la transcripción de forma eficiente.

## TikTok e Instagram

Cada plataforma tiene un proveedor independiente y comparte el motor local de transcripción. Consulta [flujos, compatibilidad y pruebas](docs/SOCIAL_PROVIDERS.md).

## Archivo local

Selecciona la opción 5 y elige un archivo de audio o video (MP4, MKV, MOV, WAV, MP3, FLAC, M4A y otros formatos reconocidos por FFmpeg). Se requiere una pista de audio. Cancelar el diálogo vuelve al menú sin crear trabajos.

- No realiza descargas ni inicia sesiones de navegador.
- Conserva el original intacto y crea una copia verificada en `output/NNN_local_.../source.ext`.
- Genera MP3 permanente, excepto si el archivo ya es MP3, y FLAC temporal mono a 16 kHz.
- Usa la configuración y motor Faster Whisper existentes; guarda TXT, SRT, VTT y metadata.
- Una misma ruta con idéntico SHA-256 reanuda o reutiliza su trabajo; un archivo modificado genera otro.
- Requiere Tkinter (incluido normalmente en Python para Windows) y FFmpeg/FFprobe.

## Instalación

### Requisitos

- Windows 10/11
- Python 3.10+
- `ffmpeg`
- `ffprobe`
- para YouTube: Deno 2.3+ o Node.js 22+ disponible en `PATH`
- dependencias Python de `requirements.txt` (incluye los componentes EJS de `yt-dlp`)
- opcionalmente, una GPU NVIDIA compatible

Clona el repositorio:

```bat
git clone https://github.com/JaimeArriagadaRosas/Transcribe.git
cd Transcribe
```

Se recomienda utilizar un entorno virtual:

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`ffmpeg` y `ffprobe` deben estar disponibles en `PATH`.

Para YouTube, Transcribe detecta automáticamente primero `deno` y luego `node`. Si no encuentra ninguno, detiene la descarga con un mensaje claro antes de invocar `yt-dlp`. Las instalaciones desde `requirements.txt` usan los extras predeterminados de `yt-dlp`, incluyendo `yt-dlp-ejs`, necesarios para los desafíos JavaScript actuales de YouTube.

Las versiones de `faster-whisper` y PyAV están fijadas en `requirements.txt` para mantener una combinación compatible con la decodificación de audio en Python 3.12.

## Ejecución

**En Windows, utiliza preferentemente el lanzador del proyecto:**

```bat
cd /d "RUTA_DEL_REPOSITORIO"
transcribe.cmd
```

El lanzador usa siempre `.venv\\Scripts\\python.exe` y explica cómo instalar las dependencias si falta el entorno virtual. No es necesario activar manualmente el entorno. `python -m app.main` sin activar `.venv` puede utilizar otro Python sin `yt-dlp` instalado.

Para arrancar desde cualquier carpeta, añade el directorio de Transcribe al `PATH` y ejecuta `transcribe.cmd`; el nombre corto `Transcribe` funciona cuando Windows resuelve el archivo `transcribe.cmd` a través del PATH.


Desde la raíz del proyecto:

```bat
python -m app.main
```

Si estás utilizando el entorno virtual:

```bat
.venv\Scripts\python.exe -m app.main
```

También existe un lanzador PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File tools\run.ps1
```

El menú pertenece a la aplicación Python; no existe un `run.bat`.

## Estructura principal

```text
app/
├── main.py
├── core/
│   ├── audio.py
│   ├── browser.py
│   ├── jobs.py
│   ├── pipeline.py
│   └── transcribe.py
└── providers/
    ├── base.py
    ├── ytdlp.py
    ├── zoom.py
    └── youtube.py

tools/
└── run.ps1

output/
data/
temp/
logs/
private/
```

Los directorios generados en tiempo de ejecución se crean automáticamente y no se versionan.

## Trabajos y resultados

Cada nueva fuente (URL o archivo local) obtiene un número consecutivo:

```text
output/
├── 001_zoom_clase-de-redes/
├── 002_youtube_python-networking/
└── 003_zoom_reunion-proyecto/
```

Cada trabajo puede contener:

```text
video.mp4
audio.mp3
<NOMBRE>.txt
<NOMBRE>.srt
<NOMBRE>.vtt
metadata.json
```

El nombre personalizado o automático determina tanto la carpeta (`NNN_<proveedor>_<NOMBRE>`) como los archivos TXT, SRT y VTT. Si no hay un título utilizable, el modo automático usa el identificador del contenido o, en su defecto, el número del trabajo. El título original permanece en `metadata.json`, separado de la modalidad y el nombre resuelto. Se normalizan los caracteres y nombres no válidos en Windows, y se reserva espacio para sufijos `_01`, `_02`, etc. en publicaciones con varios videos. Los trabajos nuevos conservan su decisión de nombre al reanudarse; las carpetas de trabajos ya completados no se renombran.

El archivo global:

```text
data/jobs.json
```

mantiene la numeración, permite detectar URLs ya procesadas y reanudar trabajos incompletos.

Si una URL ya fue completada, Transcribe no vuelve a descargarla automáticamente. Si quedó interrumpida o fallida, la siguiente ejecución reutiliza el mismo trabajo.

## Transcripción

Configuración predeterminada:

- modelo: `medium`;
- idioma: detección automática;
- GPU: preferida;
- CUDA: `int8_float16`;
- batch inicial: 4;
- fallback: CPU `int8`.

El programa conserva el MP3 y utiliza FLAC mono a 16 kHz únicamente como entrada temporal de Whisper.

## Configuración

`config.json`:

```json
{
  "whisper_model": "medium",
  "language": "auto",
  "browser": "chrome",
  "browser_priority": ["chrome", "edge", "opera", "firefox"],
  "prefer_gpu": true,
  "delete_temporary_audio": true,
  "max_video_height": 720,
  "batch_size": 4
}
```

Para forzar español:

```json
"language": "es"
```

## Privacidad

Transcribe no almacena contraseñas.

Los datos sensibles de sesión quedan bajo `private/`, que está ignorado por Git. Los videos, MP3, transcripciones, logs y metadata de trabajos también quedan fuera del repositorio.
