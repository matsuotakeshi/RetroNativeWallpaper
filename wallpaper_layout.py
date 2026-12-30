"""Wallpaper-specific aspect fitting and grid choice; shared geometry stays in screen_layout."""

from collections.abc import Sequence
from statistics import median

from screen_layout import fit_inside


def limit_initial_games(games, capacity, scanned, *, first_layout):
    """Keep fixed-ROM startup strict; allow truncation after a display change."""
    if len(games) > capacity:
        if not scanned:
            if first_layout:
                raise ValueError(
                    "The requested ROM count exceeds max_slots_per_monitor across these displays."
                )
            print(
                f"[wallpaper] showing {capacity} of {len(games)} requested ROMs on the current displays",
                flush=True,
            )
        games = games[:capacity]
    return games


def _wallpaper_grid_options(width, height, aspect, minimum, maximum, max_rows):
    choices = {}
    for rows in range(1, min(max_rows, height, maximum) + 1):
        for columns in range((minimum + rows - 1) // rows, min(width, maximum // rows) + 1):
            count = columns * rows
            cell_aspect = width * rows / (height * columns)
            visible = min(aspect / cell_aspect, cell_aspect / aspect)
            candidate = (round((1 - visible) * 10**12), (columns, rows))
            if count not in choices or candidate < choices[count]:
                choices[count] = candidate
    return choices


def wallpaper_grids(sizes, aspect_groups, maximum, *, max_rows=4, per_monitor=64):
    """Minimize cropping across display grids within one shared tile budget."""
    typical = median(aspect for group in aspect_groups for aspect in group)
    best_by_total = {0: (0, ())}
    for (width, height), group in zip(sizes, aspect_groups, strict=True):
        options = _wallpaper_grid_options(
            width,
            height,
            median(group) if group else typical,
            max(1, len(group)),
            min(maximum, per_monitor),
            max_rows,
        )
        next_by_total = {}
        for count, (loss, grids) in best_by_total.items():
            for extra, (extra_loss, grid) in options.items():
                total = count + extra
                if total <= maximum:
                    candidate = (loss + extra_loss, grids + (grid,))
                    if total not in next_by_total or candidate < next_by_total[total]:
                        next_by_total[total] = candidate
        best_by_total = next_by_total
    if not best_by_total:
        raise ValueError("The detected monitors cannot fit the requested wallpaper grids.")
    best_count = min(best_by_total, key=lambda count: (best_by_total[count][0], count))
    return best_by_total[best_count][1]


def fill_initial_grids(
    sizes,
    tile_indices,
    aspects,
    living,
    game_by_tile,
    limit,
    grid_settings,
    *,
    monitor_count,
    grid_picker,
    fill_candidates,
    launch,
):
    """Choose initial grids, asking the owning supervisor to launch missing cells."""
    seed_aspects = [[aspects[index] for index in indices] for indices in tile_indices]
    grids = grid_picker(sizes, seed_aspects, limit, **grid_settings)
    wanted = sum(columns * rows for columns, rows in grids)
    if wanted > len(living):
        extras = fill_candidates(wanted - len(living))
        available = len(living) + len(extras)
        if available < monitor_count:
            # With fewer titles than displays, reuse titles only for otherwise empty monitors.
            extras.extend([game_by_tile[living[0]]] * (monitor_count - available))
            available = monitor_count
        if available < wanted:
            grids = grid_picker(sizes, seed_aspects, available, **grid_settings)
        candidates = iter(extras)
        for monitor_index, (columns, rows) in enumerate(grids):
            missing = columns * rows - len(tile_indices[monitor_index])
            for _ in range(missing):
                system, rom = next(candidates)
                launch(system, rom, monitor_index)
    return grids


def redistribute_empty_monitors(
    tile_indices,
    tile_events,
    paused_monitors,
    *,
    fallback_game,
    worker_count,
    maximum,
    set_visibility,
    launch,
):
    """Reuse a live tile when possible, otherwise ask the supervisor to start one."""
    for monitor_index, indices in enumerate(tile_indices):
        if not indices:
            donor = max(tile_indices, key=len)
            if len(donor) > 1:
                moved = donor.pop()
                indices.append(moved)
                set_visibility(tile_events[moved], monitor_index in paused_monitors)
            elif worker_count() < maximum:
                system, rom = fallback_game()
                launch(system, rom, monitor_index)


def build_wallpaper_slots(width, height, aspects, rows=None):
    """Choose up to four balanced rows by the total fitted video area."""
    best = None
    best_area = -1
    available_rows = (rows,) if rows is not None else range(1, min(4, height, len(aspects)) + 1)
    for row_count in available_rows:
        columns, extra = divmod(len(aspects), row_count)
        if columns + bool(extra) > width:
            continue
        rects = []
        for row in range(row_count):
            count = columns + (row < extra)
            row_aspects = aspects[len(rects) : len(rects) + count]
            total = sum(row_aspects)
            y = height * row // row_count
            next_y = height * (row + 1) // row_count
            x = 0
            used = 0.0
            for col, aspect in enumerate(row_aspects, 1):
                used += aspect
                # Reserve one pixel per column even for very narrow games.
                next_x = width if col == count else col + round((width - count) * used / total)
                rects.append((x, y, next_x - x, next_y - y))
                x = next_x
        area = 0
        for aspect, rect in zip(aspects, rects):
            _, _, draw_width, draw_height = fit_inside(1, 1, aspect, *rect)
            area += draw_width * draw_height
        if area > best_area:
            best = rects
            best_area = area
    if best is None:
        raise ValueError("The monitor cannot fit the requested wallpaper tiles.")
    return best


def cover_wallpaper_cell(aspect, x, y, width, height):
    """Fill the backing bitmap without stretching; its bounds clip excess pixels."""
    if width / height > aspect:
        draw_width, draw_height = width, round(width / aspect)
    else:
        draw_width, draw_height = round(height * aspect), height
    return x + (width - draw_width) // 2, y + (height - draw_height) // 2, draw_width, draw_height


def tile_rectangles(
    grids: tuple[tuple[int, int], ...],
    child_rects: Sequence[tuple[int, int, int, int]],
    tile_indices: list[list[int]],
    aspects: dict[int, float],
    worker_count: int,
) -> list[tuple[int, int, int, int]]:
    """Build the published geometry, retaining placeholder slots for failed workers."""
    rects = [(0, 0, 1, 1)] * worker_count
    for monitor_index, (columns, rows) in enumerate(grids):
        x, y, width, height = child_rects[monitor_index]
        indices = tile_indices[monitor_index]
        if not indices:
            continue
        rows = min(rows, len(indices))
        monitor_aspects = [aspects[index] for index in indices]
        for index, (left, top, w, h) in zip(
            indices,
            build_wallpaper_slots(width, height, monitor_aspects, rows=rows),
            strict=True,
        ):
            rects[index] = (x + left, y + top, w, h)
        print(
            f"[wallpaper] monitor={monitor_index + 1} size={width}x{height} "
            f"grid={columns}x{rows} tiles={[index + 1 for index in indices]} "
            f"aspects={[round(a, 3) for a in monitor_aspects]}",
            flush=True,
        )
    return rects
