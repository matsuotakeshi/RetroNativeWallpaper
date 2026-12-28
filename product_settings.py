"""Wallpaper-only configuration schema."""

from settings_field import Field


WALLPAPER_BRIGHTNESS = Field(("wallpaper_brightness",), "壁紙の輝度（%）", 100, "int", 0, 100)
WALLPAPER_CYCLE = Field(("cycle_enabled",), "ROMの自動切り替えを有効にする", False, "bool")
WALLPAPER_PAUSE_COVERED = Field(
    ("wallpaper_pause_when_covered",), "覆われたモニターの壁紙を一時停止する", True, "bool"
)
WALLPAPER_DESKTOP_ONLY = Field(
    ("wallpaper_desktop_only",), "デスクトップ表示時のみ再生する", False, "bool"
)
WALLPAPER_PAUSE_APPS = Field(
    ("wallpaper_pause_on_foreground_apps",), "指定アプリが前面にあるとき一時停止する", False, "bool"
)
WALLPAPER_PAUSE_BATTERY = Field(
    ("wallpaper_pause_on_battery",), "バッテリー駆動中は一時停止する", False, "bool"
)
WALLPAPER_PAUSE_REMOTE = Field(
    ("wallpaper_pause_on_remote_desktop",),
    "リモートデスクトップ接続中は一時停止する",
    False,
    "bool",
)
WALLPAPER_FOREGROUND_APPS = Field(
    ("wallpaper_foreground_apps",), "停止対象のEXE名（1行に1つ）", (), "executables"
)
WALLPAPER_PLAYBACK = (
    WALLPAPER_DESKTOP_ONLY,
    WALLPAPER_PAUSE_BATTERY,
    WALLPAPER_PAUSE_REMOTE,
    WALLPAPER_PAUSE_APPS,
    WALLPAPER_FOREGROUND_APPS,
)


PRODUCT_FIELDS = (
    WALLPAPER_BRIGHTNESS,
    WALLPAPER_CYCLE,
    WALLPAPER_PAUSE_COVERED,
    *WALLPAPER_PLAYBACK,
)
