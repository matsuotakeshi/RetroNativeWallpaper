# RetroNativeWallpaper

[日本語](README.ja.md) · [Website](https://retronativewallpaper.site/) · [Releases](https://github.com/matsuotakeshi/RetroNativeWallpaper/releases)

RetroNativeWallpaper runs retro games silently as live wallpaper behind the Windows desktop icons. It arranges game tiles across connected monitors, can pause on covered displays, and can rotate games from your configured ROM folders.

RetroNativeWallpaper began as a branch of [RetroNativeSaver](https://github.com/matsuotakeshi/RetroNativeSaver). It has its own Windows executables, settings profile, and releases.

Current version: **v0.2.0**.

## Get started

1. Extract the Windows x64 ZIP. Keep both EXE files and the `_internal` folder together.
2. Open `RetroNativeWallpaperSettings.exe`. Enable a system, select a software-rendered libretro core DLL and your ROM folder, then save. Supply a BIOS if your core requires one.
3. Double-click `RetroNativeWallpaper.exe` in File Explorer to start the wallpaper without opening a console. Use the Windows notification area icon to open settings, reload them, choose **Shuffle All Tiles**, or stop the wallpaper.

**Shuffle All Tiles** picks different games across monitors even when automatic rotation is off. Tiles keep their game if there are too few eligible alternatives. Games pinned with `--rom` stay in place.

Use your own libretro cores, ROMs, and BIOS files. The packaged app runs without a separate installation of Python, RetroArch, or RetroNativeSaver.

- `Ctrl+Alt+Shift+R` reloads settings.
- `Ctrl+Alt+Shift+L` opens the favorites and blacklist dialog.
- To use `Ctrl+C` for stop confirmation, launch from Command Prompt with `start /wait "" RetroNativeWallpaper.exe`.

See the [English guide](https://retronativewallpaper.site/guide.html) or [日本語ガイド](README.ja.md) for configuration, playback rules, and automatic rotation.

## Build on Windows

Run `python -m pip install -r requirements.txt`, then `build_wallpaper.bat`. The build produces both apps and their runtime files in `dist\RetroNativeWallpaper`. Use `RetroNativeWallpaper.exe --version` to identify the build. To run from source, use `python native_wallpaper.py` or `python wallpaper_settings.py`.

See [LICENSE](LICENSE), [COPYRIGHT](COPYRIGHT), and [third-party notices](THIRD_PARTY_NOTICES.md).
