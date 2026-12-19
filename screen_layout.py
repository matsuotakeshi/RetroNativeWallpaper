"""Screen-slot geometry; no monitor enumeration, windows, drawing or power APIs.

Thresholds, cap reduction order, integer rounding and the single-window special
case intentionally match the existing saver layout.
"""

from statistics import median


def _cell_rect(x0, y0, x1, y1, gap_pixels):
    return (
        x0 + gap_pixels,
        y0 + gap_pixels,
        max(1, x1 - x0 - gap_pixels * 2),
        max(1, y1 - y0 - gap_pixels * 2),
    )


def auto_grid_for_monitor(width: int, height: int):
    # Same layout family used by the established RetroArch-based saver.
    if width >= 3800 and height >= 2000:
        return 4, 4
    if width >= 3300 and height >= 1300:
        return 4, 3
    if width >= 2500 and height >= 1300:
        return 3, 3
    if width >= 2500 and height >= 1000:
        return 4, 2
    return 2, 2


def build_monitor_slots(monitor_rects, virtual_left, virtual_top, gap_pixels=0,
                        max_slots_per_monitor=16):
    slots = []

    for monitor_index, (left, top, right, bottom) in enumerate(monitor_rects):
        width = right - left
        height = bottom - top
        cols, rows = auto_grid_for_monitor(width, height)

        requested = cols * rows
        if requested > max_slots_per_monitor:
            # Conservative fallback if a future display rule exceeds the cap.
            while cols * rows > max_slots_per_monitor and cols > 1:
                cols -= 1
            while cols * rows > max_slots_per_monitor and rows > 1:
                rows -= 1

        local_left = left - virtual_left
        local_top = top - virtual_top

        print(
            f"[display] monitor {monitor_index} rect=({left}, {top}, {right}, {bottom}) "
            f"auto layout={cols}x{rows} slots={cols * rows}"
        )

        for row in range(rows):
            y0 = local_top + (height * row) // rows
            y1 = local_top + (height * (row + 1)) // rows

            for col in range(cols):
                x0 = local_left + (width * col) // cols
                x1 = local_left + (width * (col + 1)) // cols

                slots.append(_cell_rect(x0, y0, x1, y1, gap_pixels))

    print(f"[display] total slots={len(slots)}")
    return slots


def build_windowed_slots(width: int, height: int, count: int, gap_pixels=0):
    if count <= 1:
        return [(0, 0, width, height)]

    if count <= 4:
        cols, rows = 2, 2
    else:
        cols = 4
        rows = (count + cols - 1) // cols

    rects = []
    for n in range(count):
        col = n % cols
        row = n // cols
        x0 = (width * col) // cols
        x1 = (width * (col + 1)) // cols
        y0 = (height * row) // rows
        y1 = (height * (row + 1)) // rows
        rects.append(_cell_rect(x0, y0, x1, y1, gap_pixels))
    return rects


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
        options = _wallpaper_grid_options(width, height, median(group) if group else typical,
                                          max(1, len(group)), min(maximum, per_monitor), max_rows)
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
            row_aspects = aspects[len(rects):len(rects) + count]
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


def fit_inside( src_w: int, src_h: int, display_aspect: float,
                x: int, y: int, w: int, h: int):
    if src_w <= 0 or src_h <= 0:
        return x, y, w, h

    # libretro framebuffer pixels are not necessarily square.
    # Prefer the core-reported display aspect ratio (SNES is typically
    # close to 4:3) and only fall back to raw framebuffer dimensions when
    # the core does not provide one.
    aspect = float(display_aspect) if display_aspect and display_aspect > 0 else (src_w / src_h)
    slot_aspect = w / h if h > 0 else aspect

    if slot_aspect > aspect:
        draw_h = h
        draw_w = max(1, int(round(h * aspect)))
    else:
        draw_w = w
        draw_h = max(1, int(round(w / aspect)))

    return x + (w - draw_w) // 2, y + (h - draw_h) // 2, draw_w, draw_h
