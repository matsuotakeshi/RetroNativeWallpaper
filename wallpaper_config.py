"""Savers and wallpaper share a JSON schema, while wallpaper owns its profile."""

import json
import os
from pathlib import Path

from launch_options import load_config
from rom_catalog import scan_roms
from system_config import load_system_configs, read_system_config


ASSETS = Path(__file__).resolve().parent


def default_profile():
    return (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        / "RetroNativeWallpaper"
    )


def profile_path(root, value):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Editable wallpaper settings must stay inside {root}: {value}")
    return path


def write_new_json(path, data):
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    try:
        with path.open("x", encoding="utf-8") as output:
            output.write(payload)
    except FileExistsError:
        pass


def initialize_profile(root, import_from=None):
    root = root.resolve()
    if any(
        (root / filename).exists()
        for filename in ("native_saver.py", "RetroNativeSaver.scr", "RetroNativeSaver.exe")
    ):
        raise ValueError("Use a wallpaper profile outside the RetroNativeSaver installation.")
    config_path = profile_path(root, "config.json")
    if config_path.is_file():
        if import_from:
            raise ValueError(f"The wallpaper profile already exists: {config_path}")
        return config_path
    source = Path(import_from).resolve() if import_from else ASSETS / "config.example.json"
    config = load_config(source)
    source_systems = (
        source.parent / config.get("systems_dir", "systems")
        if import_from
        else ASSETS / "systems.example"
    )
    if not source_systems.is_dir():
        raise ValueError(f"System settings directory not found: {source_systems}")
    destination = profile_path(root, "systems")
    destination.mkdir(parents=True, exist_ok=True)
    for path in sorted(source_systems.glob("*.json")):
        data = load_config(path)
        if import_from:
            for key in ("rom_dir", "core", "system_dir", "assets_dir"):
                if data.get(key):
                    data[key] = str((source.parent / data[key]).resolve())
        write_new_json(profile_path(root, destination / path.name), data)
    if import_from:
        for key in ("system_dir", "assets_dir"):
            if config.get(key):
                config[key] = str((source.parent / config[key]).resolve())
    else:
        config.update(
            overlay={**config.get("overlay", {}), "enabled": False}, max_slots_per_monitor=64
        )
    config.update(systems_dir="systems", save_dir="save", cycle_enabled=False, fade_enabled=False)
    write_new_json(config_path, config)
    return config_path


def systems_directory(root, config):
    return profile_path(root, config.get("systems_dir", "systems"))


def prepare_system(system, base):
    system = dict(system, isolated_save_dir=True)
    for key in ("rom_dir", "core", "system_dir", "assets_dir"):
        if system.get(key):
            system[key] = str((base / system[key]).resolve())
    return system


def wallpaper_systems(root, systems_dir):
    for system in load_system_configs(systems_dir):
        if (
            not system.get("enabled", True)
            or system.get("render_backend", "software") != "software"
        ):
            continue
        if system.get("rom_dir") and system.get("core"):
            yield prepare_system(system, root)


def wallpaper_worker_config(config, profile, fps, cycle):
    """Prepare a private worker config without mutating the persisted profile."""
    cfg = dict(
        config,
        fade_enabled=False,
        independent_max_fps=fps,
        save_dir=str(profile / "save"),
        overlay={"enabled": False, **config.get("overlay", {})},
    )
    cfg.update(cycle)
    for key in ("system_dir", "assets_dir"):
        if cfg.get(key):
            cfg[key] = str((profile / cfg[key]).resolve())
    return cfg


def wallpaper_worker_spec(
    system,
    rom,
    index,
    cfg,
    cycle,
    fixed_roms,
    *,
    parent,
    icons,
    x,
    y,
    geometry_tag,
    log_path,
    brightness,
    playback_event,
    visibility_event,
    rotation_path,
    gate,
    workspace_path,
    duration_seconds,
):
    """Prepare the serializable tile payload; no event or process is owned here."""
    rotate = bool(cycle["cycle_enabled"] and rom not in fixed_roms and system.get("rom_dir"))
    return dict(
        system=system,
        rom=str(rom),
        index=index,
        cfg=dict(cfg, cycle_enabled=rotate),
        parent=parent,
        insert_after=icons,
        rect=(x, y, 1, 1),
        wallpaper_geometry=geometry_tag,
        title=rom.stem,
        log=log_path,
        brightness=brightness,
        playback_event=playback_event,
        visibility_event=visibility_event,
        duration=duration_seconds(cfg, system=system) if rotate else 0,
        rotation_due=str(rotation_path) if rotate else None,
        gate=str(gate),
        hide_cursor=False,
        content_dir=str(workspace_path),
    )


def configured_games(root, config, explicit_systems, explicit_roms, limit):
    """Return the seed games and any scanned catalogs for wallpaper auto-fill."""
    from wallpaper_lists import WallpaperLists

    lists = WallpaperLists(root)
    if explicit_systems or explicit_roms:
        if (
            not explicit_systems
            or not explicit_roms
            or len(explicit_systems) not in (1, len(explicit_roms))
        ):
            raise ValueError("Specify --rom together with one --system-config or one per ROM.")
        systems = [
            prepare_system(read_system_config(path.resolve()), path.resolve().parent.parent)
            for path in explicit_systems
        ]
        if len(systems) == 1:
            systems *= len(explicit_roms)
        roms = [rom.resolve() for rom in explicit_roms]
        if len(set(roms)) != len(roms) or len(roms) > limit:
            raise ValueError(f"Specify at most {limit} distinct ROMs.")
        games = []
        used_roms = set(roms)
        for system, rom in zip(systems, roms, strict=True):
            if system.get("render_backend", "software") != "software":
                raise ValueError(f"A software-rendered core is required: {system['_config_path']}")
            if not rom.is_file():
                raise ValueError(f"ROM not found: {rom}")
            if lists.blocked(system, rom):
                print(f"[wallpaper] blacklist excludes {system['id']} / {rom.name}", flush=True)
                if not system.get("rom_dir"):
                    continue
                replacement = next(
                    (
                        (machine, path)
                        for machine, candidate in lists.catalog_games(system, scan_roms(system))
                        if (path := candidate.resolve()) not in used_roms
                    ),
                    None,
                )
                if replacement is None:
                    continue
                games.append(replacement)
                used_roms.add(replacement[1])
            else:
                games.extend(lists.catalog_games(system, [rom]))
        if not games:
            raise ValueError(
                "No requested ROM could be used after applying the wallpaper blacklist."
            )
        return games, {}

    games = []
    catalogs = {}
    for system in wallpaper_systems(root, systems_directory(root, config)):
        catalog = lists.catalog_games(
            system, sorted(scan_roms(system), key=lambda path: str(path).casefold()), randomize=True
        )
        if catalog:
            catalogs[system["_config_path"]] = catalog
            machine, path = catalog[0]
            games.append((machine, path.resolve()))
            if len(games) == limit:
                break
    if not games:
        raise ValueError(
            f"No enabled software-rendered system with ROMs. Open the wallpaper settings: {root}"
        )
    return games, catalogs


def display_settings(config):
    from settings_store import FIELDS
    from tile_layout import MAX_TILES

    values = (
        ("independent_max_fps", 30),
        ("tile_rows", 0),
        ("max_slots_per_monitor", MAX_TILES),
        ("wallpaper_brightness", 100),
        ("wallpaper_pause_when_covered", True),
    )
    return [FIELDS[(key,)].parse(config.get(key, default)) for key, default in values]


def wallpaper_cycle_settings(config):
    from settings_store import FIELDS, get_value

    enabled = FIELDS[("cycle_enabled",)].parse(config.get("cycle_enabled", False))
    values = {"cycle_enabled": enabled}
    if enabled:
        for name in ("cycle_seconds", "independent_jitter_seconds"):
            field = FIELDS[(name,)]
            values[name] = field.parse(get_value(config, field))
    return values


def load_wallpaper_settings(profile, config_path, explicit_systems, explicit_roms, limit):
    """Validate the whole profile before selecting games for a new session."""
    from wallpaper_pause import PlaybackRules

    config = load_config(config_path)
    display_settings(config)
    wallpaper_cycle_settings(config)
    PlaybackRules.from_config(config)
    if not isinstance(config.get("overlay", {}), dict):
        raise ValueError("overlay must be a JSON object.")
    games, scanned = configured_games(profile, config, explicit_systems, explicit_roms, limit)
    return config, games, scanned
