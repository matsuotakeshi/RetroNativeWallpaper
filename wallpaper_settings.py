"""Standalone RetroNativeWallpaper editor using the saver JSON controls."""

import argparse
from pathlib import Path

from launch_options import load_config
from settings_dialog import show_settings_dialog
from wallpaper_config import default_profile, initialize_profile, profile_path, systems_directory
from wallpaper_startup import LAUNCH_FLAG, launch_wallpaper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=default_profile())
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--import-saver", type=Path, help="Copy an existing Saver config into a new profile"
    )
    mode.add_argument(LAUNCH_FLAG, action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.profile.resolve()
    if args.launch_wallpaper:
        try:
            launch_wallpaper(root)
        except OSError:
            return 1
        return 0
    try:
        config_path = initialize_profile(root, args.import_saver)
        for path in systems_directory(root, load_config(config_path)).glob("*.json"):
            profile_path(root, path)
        show_settings_dialog(root, config_path, wallpaper=True)
    except (OSError, ValueError) as exc:
        from tkinter import messagebox

        messagebox.showerror("RetroNativeWallpaper — 設定", str(exc))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
