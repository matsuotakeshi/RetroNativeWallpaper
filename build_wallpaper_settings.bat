@echo off
setlocal
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onedir --windowed ^
  --name RetroNativeWallpaperSettings ^
  --add-data "config.example.json;." ^
  --add-data "systems.example;systems.example" ^
  wallpaper_settings.py
if errorlevel 1 exit /b 1
copy /y "LICENSE" "dist\RetroNativeWallpaperSettings\LICENSE" >nul
if errorlevel 1 exit /b 1
copy /y "COPYRIGHT" "dist\RetroNativeWallpaperSettings\COPYRIGHT" >nul
exit /b %errorlevel%
