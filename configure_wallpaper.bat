@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0dist\RetroNativeWallpaperSettings\RetroNativeWallpaperSettings.exe" (
    "%~dp0dist\RetroNativeWallpaperSettings\RetroNativeWallpaperSettings.exe" %*
) else (
    python "%~dp0wallpaper_settings.py" %*
)
