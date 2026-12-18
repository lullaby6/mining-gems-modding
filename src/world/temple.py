import math
import numpy as np
from src import content
from src.world.structure import AIR, clear_liquid, rect_center, spaced, target_count


def _fits(T, ctx, ox0, oy0, ox1, oy1, placed, centers):
    pad = T.get('avoid_pad', 8)
    ok = ctx.box_clear(ox0, oy0, ox1, oy1, T['margin_x'], T['bottom_margin'], T['min_depth'],
                       avoid_pad=pad, arena_pad=T.get('arena_pad', 12), wall_pad=T.get('wall_pad', 0),
                       extra_boxes=[p['outer'] for p in placed], extra_pad=pad)
    return ok and spaced(rect_center((ox0, oy0, ox1, oy1)), centers, T['spacing'])


def _build_one(T, ctx, rng, idx, x0, y0):
    from src.world.generation import carve_worm, grow_vein
    fg, bg, liquid, liquid_kind, base = ctx.fg, ctx.bg, ctx.liquid, ctx.liquid_kind, ctx.base
    h, w = fg.shape
    block = content.blocks[T['block']]
    torch = content.blocks[T['torch']] if T.get('torch') else None
    chest = content.blocks[T['chest']]
    iw, ih, wall, dh, dome = T['width'], T['height'], T['wall'], T['door_height'], T['dome']
    x1, y1 = x0 + iw - 1, y0 + ih - 1
    ox0, oy0, ox1, oy1 = x0 - wall, y0 - wall, x1 + wall, y1 + wall

    # Side corridors + short curved tunnels into surrounding caves
    tun = T['tunnel']
    for side in (-1, 1):
        start = ox0 - 1 if side < 0 else ox1 + 1
        for k in range(T['corridor']):
            x = start + side * k
            if 1 <= x < w - 1:
                fg[y1 - dh + 1:y1 + 1, x] = AIR
                if y1 + 1 < h and fg[y1 + 1, x] == AIR:
                    fg[y1 + 1, x] = base.num
        end = start + side * (T['corridor'] - 1)
        angle = -tun['rise'] if side > 0 else math.pi + tun['rise']
        carve_worm(fg, rng, end, y1 - 1, angle=angle, length=int(rng.integers(*tun['length'])),
                   radius=tuple(tun['radius']), flatten=tun['flatten'], min_row=2)

    # Clear nearby liquids so the temple never floods through its tunnels
    pad = T['corridor'] + tun['length'][1] // 2
    clear_liquid(liquid, liquid_kind, ox0 - pad, oy0 - pad // 2, ox1 + pad, oy1 + pad // 2)

    # Solid outer brick shell + dark brick back wall
    fg[oy0:oy1 + 1, ox0:ox1 + 1] = block.num
    bg[oy0:oy1 + 1, ox0:ox1 + 1] = block.wall_num

    # Quarter-circle dome interior
    profile = [max(0, round(dome - math.sqrt(max(0.0, dome * dome - (dome - dy - 0.5) ** 2)))) if dy < dome else 0
               for dy in range(ih)]
    for dy, inset in enumerate(profile):
        fg[y0 + dy, x0 + inset:x1 - inset + 1] = AIR

    # Open side doors
    doors = [(x, y) for x in (*range(ox0, x0), *range(x1 + 1, ox1 + 1)) for y in range(y1 - dh + 1, y1 + 1)]
    for x, y in doors:
        fg[y, x] = AIR

    pl = T['platforms']
    vine = content.blocks[pl['vine']].num
    lichen = T['lichen']
    lichen_num = content.blocks[lichen['block']].num
    platforms = []

    # Side platforms with vines & torches
    for k, rows in enumerate(pl['rows']):
        y = y1 - rows
        inset = profile[y - y0]
        length = int(rng.integers(pl['length'][k][0], pl['length'][k][1] + 1))
        for side in (-1, 1):
            near_wall = x0 + inset if side < 0 else x1 - inset
            tip = near_wall - side * (length - 1)
            xs = range(min(near_wall, tip), max(near_wall, tip) + 1)
            fg[y, xs.start:xs.stop] = block.num
            platforms.append((xs.start, xs.stop - 1, y - 1))
            vx = tip - side
            below = y + 1
            while below <= y1 and fg[below, vx] == AIR:
                below += 1
            fg[y:below, vx] = vine
            if pl.get('torch') and torch is not None and fg[y - 1, near_wall - side] == AIR:
                fg[y - 1, near_wall - side] = torch.num
            for x in xs:
                if fg[y + 1, x] == AIR and rng.random() < lichen['under_platforms']:
                    fg[y + 1, x] = lichen_num

    # High center platform with vines down both sides (leaves the central chest floor clear)
    cp = T.get('center_platform')
    if cp:
        y = y1 - cp['row']
        length = int(rng.integers(cp['length'][0], cp['length'][1] + 1))
        left = (x0 + x1 + 1) // 2 - length // 2
        fg[y, left:left + length] = block.num
        platforms.append((left, left + length - 1, y - 1))
        for vx in (left - 1, left + length):
            below = y + 1
            while below <= y1 and fg[below, vx] == AIR:
                below += 1
            fg[y:below, vx] = vine
        for x in range(left, left + length):
            if fg[y + 1, x] == AIR and rng.random() < lichen['under_platforms']:
                fg[y + 1, x] = lichen_num

    # Centerpiece trapped chest (optionally flanked by torches)
    cx, cy = (x0 + x1) // 2, y1
    fg[cy, cx] = chest.num
    td = T.get('chest_torches', 0)
    if td and torch is not None:
        for tx in (cx - td, cx + td):
            if x0 < tx < x1 and fg[y1, tx] == AIR:
                fg[y1, tx] = torch.num

    # Glowing lichen on dome, walls, floor and back-wall patches
    inside = np.zeros_like(fg, bool)
    inside[y0:y1 + 1, x0:x1 + 1] = True
    free = inside & (fg == AIR)
    ceiling = free.copy()
    ceiling[1:] &= fg[:-1] == block.num
    walls = free & ~ceiling
    walls[:, 1:-1] &= (fg[:, :-2] == block.num) | (fg[:, 2:] == block.num)
    walls[y1 - dh:y1 + 1] = False
    floor = free.copy()
    floor[:-1] &= fg[1:] == block.num
    floor[:y1] = False
    for cells, count in ((ceiling, lichen['ceiling']), (walls, lichen['walls']), (floor, lichen['floor'])):
        ys, xs = np.nonzero(cells)
        for i in rng.choice(len(xs), size=min(count, len(xs)), replace=False) if len(xs) else []:
            fg[ys[i], xs[i]] = lichen_num
    bw = lichen.get('back_wall')
    if bw:
        box = fg[y0:y1 + 1, x0:x1 + 1]
        space = bw['spacing'] * bw['spacing']
        lo, hi = bw['cluster']
        open_cells = box == AIR
        available = open_cells.copy()
        lit_mask = (box == lichen_num) if torch is None else ((box == torch.num) | (box == lichen_num))
        ly, lx = np.nonzero(lit_mask)
        ys, xs = np.nonzero(open_cells)
        for i in rng.permutation(len(xs)):
            x, y = int(xs[i]), int(ys[i])
            if y >= ih - 2 or not available[y, x]:
                continue
            if len(lx) and np.min((lx - x) ** 2 + (ly - y) ** 2) < space:
                continue
            grow_vein(box, rng, x, y, int(rng.integers(lo, hi + 1)), lichen_num, available, open_cells)
            ly, lx = np.append(ly, y), np.append(lx, x)

    # Rocks & cobwebs for atmosphere
    decor = T['decor']
    rock = content.blocks[decor['floor']['block']].num
    on_floor = inside & (fg == AIR)
    on_floor[:-1] &= fg[1:] == block.num
    on_floor[y1, max(x0, cx - 2):min(x1 + 1, cx + 3)] = False
    ys, xs = np.nonzero(on_floor)
    for i in rng.choice(len(xs), size=min(decor['floor']['count'], len(xs)), replace=False) if len(xs) else []:
        fg[ys[i], xs[i]] = rock

    web = content.blocks[decor['corner']['block']].num
    corners = inside & (fg == AIR)
    corners[1:] &= fg[:-1] == block.num
    corners[:, 1:-1] &= (fg[:, :-2] == block.num) | (fg[:, 2:] == block.num)
    ys, xs = np.nonzero(corners)
    for i in rng.choice(len(xs), size=min(decor['corner']['count'], len(xs)), replace=False) if len(xs) else []:
        fg[ys[i], xs[i]] = web

    return {
        'id': f'{ctx.biome.id}_{idx}',
        'biome': ctx.biome.id,
        'interior': (x0, y0, x1, y1),
        'outer': (ox0, oy0, ox1, oy1),
        'doors': doors,
        'chest': (cx, cy),
        'platforms': platforms,
    }


def place(d, ctx, rng, count=None):
    T = d.data
    h, w = ctx.shape
    iw, ih, wall = T['width'], T['height'], T['wall']
    target = target_count(d, ctx.biome, rng, count)
    placed, centers = [], []
    min_x = T['margin_x'] + wall
    max_x = w - T['margin_x'] - wall - iw
    if max_x <= min_x:
        return placed
    min_y_base = T['min_depth'] + wall
    max_y = h - T['bottom_margin'] - wall - ih
    if max_y <= min_y_base:
        return placed
    for _ in range(T['tries']):
        if len(placed) >= target:
            break
        x0 = int(rng.integers(min_x, max_x + 1))
        lo_y = ctx.min_row(x0 - wall, x0 + iw + wall - 1, T['min_depth']) + wall
        if lo_y >= max_y:
            continue
        y0 = int(rng.integers(lo_y, max_y + 1))
        ox0, oy0, ox1, oy1 = x0 - wall, y0 - wall, x0 + iw - 1 + wall, y0 + ih - 1 + wall
        if not _fits(T, ctx, ox0, oy0, ox1, oy1, placed, centers):
            continue
        item = _build_one(T, ctx, rng, len(placed), x0, y0)
        placed.append(item)
        centers.append(rect_center(item['outer']))
    return placed


def spawn_tile(d, world, liquids, item):
    x0, _, _, y1 = item['interior']
    return x0 + 2, y1
