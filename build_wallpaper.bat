@echo off
setlocal
cd /d "%~dp0"
python -m PyInstaller --noconfirm RetroNativeWallpaper.spec
if errorlevel 1 exit /b 1
for %%F in (README.md LICENSE COPYRIGHT THIRD_PARTY_NOTICES.md) do (
    copy /y "%%F" "dist\RetroNativeWallpaper\%%F" >nul
    if errorlevel 1 exit /b 1
)
copy /y "docs\wallpaper-prototype.ja.md" "dist\RetroNativeWallpaper\README.ja.md" >nul
if errorlevel 1 exit /b 1
exit /b 0
