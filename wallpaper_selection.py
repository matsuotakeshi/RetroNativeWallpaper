"""Wallpaper-specific title deduplication and game rotation policies."""

from itertools import zip_longest
import random


def wallpaper_title_key(system, rom):
    # Ignore common filename metadata, such as region and revision tags.
    title = rom.stem.split(" (", 1)[0].split(" [", 1)[0]
    return system["id"], title.casefold()


def wallpaper_rotation_pick(catalog, playing, failed_roms):
    used = {rom for _, rom in playing} | failed_roms
    titles = {wallpaper_title_key(system, rom) for system, rom in playing}
    candidates = [
        (system, rom)
        for system, rom in catalog
        if rom not in used and wallpaper_title_key(system, rom) not in titles
    ]
    return random.choice(candidates) if candidates else None


def due_rotation_candidate(
    rotation_paths,
    tile_indices,
    paused_monitors,
    game_by_tile,
    playing,
    failed_roms,
    rotation_catalog,
):
    """Serve the longest-waiting visible tile with an available replacement."""
    due = sorted(
        (rotation_paths[index].stat().st_mtime_ns, index, monitor_index)
        for monitor_index, indices in enumerate(tile_indices)
        if monitor_index not in paused_monitors
        for index in indices
        if rotation_paths[index].is_file()
    )
    for _, index, monitor_index in due:
        system = game_by_tile[index][0]
        replacement = wallpaper_rotation_pick(rotation_catalog(system), playing, failed_roms)
        if replacement is not None:
            return index, monitor_index, replacement
    return None


def wallpaper_shuffle_candidates(catalog, playing, failed_roms):
    used = {rom for _, rom in playing}
    titles = {wallpaper_title_key(system, rom) for system, rom in playing}
    candidates = list(catalog)
    random.shuffle(candidates)
    for system, rom in candidates:
        title = wallpaper_title_key(system, rom)
        if rom in used or rom in failed_roms or title in titles:
            continue
        used.add(rom)
        titles.add(title)
        yield system, rom


def wallpaper_fill_candidates(games, limit, scanned, lists, *, scan):
    systems = {system["_config_path"]: system for system, _ in games if system.get("rom_dir")}
    seen = {wallpaper_title_key(system, rom) for system, rom in games}
    used_paths = {rom for _, rom in games}
    catalogs = [
        scanned[key]
        if key in scanned
        else lists.catalog_games(
            system, sorted(scan(system), key=lambda path: str(path).casefold()), randomize=True
        )
        for key, system in systems.items()
    ]
    extras = []
    for group in zip_longest(*catalogs):
        for game in group:
            if game is None:
                continue
            system, rom = game
            title = wallpaper_title_key(system, rom)
            if title in seen:
                continue
            path = rom.resolve()
            if path in used_paths:
                continue
            seen.add(title)
            used_paths.add(path)
            extras.append((system, path))
            if len(extras) == limit:
                return extras
    return extras
