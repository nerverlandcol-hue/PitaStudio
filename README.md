# PitaStudio

Sal en vivo en **Kick (vía OBS)** y **TikTok LIVE Studio** con un solo clic, y abre los chats de las dos plataformas.

## Descargar
**[Descargar PitaStudio.exe](https://github.com/nerverlandcol-hue/PitaStudio/releases/latest/download/PitaStudio.exe)**. Es un solo archivo y no necesita instalación. La app se actualiza sola cuando sale una versión nueva.

## Requisitos
- Windows 10/11 con WebView2 (ya viene en Windows 11)
- OBS 28 o superior con el servidor WebSocket activado (Herramientas → Ajustes del servidor WebSocket)
- TikTok LIVE Studio

## Desarrollo
```
pip install -r requirements.txt
python pitastudio.py
```

## Publicar una versión
1. `.\build.ps1 -Version 1.0.1`: sube el número de versión y compila `dist\PitaStudio.exe`.
2. En GitHub Desktop haz Commit y luego Push.
3. En la página de release que se abre, sube `PitaStudio.exe` (siempre con ese nombre) y pulsa **Publish release**.
