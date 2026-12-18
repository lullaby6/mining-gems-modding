from src import content
from src.world.structure import (AIR, clear_liquid, ensure_backwall, rects_overlap, solid_at,
                                 spaced, target_count)


class Corridor:
    def __init__(self, left, right, top, bottom):
        self.left, self.right = left, right
        self.top, self.bottom = top, bottom

    @property
    def floor(self):
        return self.bottom - 1

    @property
    def height(self):
        return self.bottom - self.top - 1

    @property
    def rect(self):
        return (self.left, self.top, self.right, self.bottom)


class Shaft:
    def __init__(self, mx, top, bottom, half, ladder_top):
        self.mx = mx
        self.top, self.bottom = top, bottom
        self.half = half
        self.ladder_top = ladder_top

    @property
    def left(self):
        return self.mx - self.half - 1

    @property
    def right(self):
        return self.mx + self.half + 1

    @property
    def rect(self):
        return (self.left, self.top, self.right, self.bottom)


def overlaps(a, b, pad=0):
    return rects_overlap(a.rect, b.rect, pad)


def box_clear(M, ctx, x0, y0, x1, y1, placed_boxes):
    return ctx.box_clear(x0, y0, x1, y1, M['margin_x'], M['floor_margin'], M['min_depth'],
                         avoid_pad=M.get('avoid_pad', 8), wall_pad=M.get('wall_pad', 2),
                         extra_boxes=placed_boxes, extra_pad=M.get('self_pad', 3))


def shaft_fits(sx, st, sb, half, corridors, shafts, margin):
    sbox = (sx - half - 1, st, sx + half + 1, sb)
    for os in shafts:
        if abs(sx - os.mx) < margin and st <= os.bottom + 1 and os.top <= sb + 1:
            return False
    for c in corridors:
        if rects_overlap(sbox, c.rect, pad=0):
            if not (c.left + 3 <= sx <= c.right - 3 and st <= c.top and c.bottom <= sb):
                return False
    return True


def build_layout(M, ctx, rng, area, centers, placed_boxes):
    h = ctx.shape[0]
    half = M['shaft_width'] // 2
    bl = M['branch_length']
    ch = M['corridor_height']
    lg = M['level_gap']
    margin = M['side_shaft_margin']
    shaft_sp = M['shaft_spacing']
    n_levels = int(rng.integers(M['levels'][0], M['levels'][1] + 1))

    mx = int(rng.integers(area[0] + bl[0] + 4, area[1] - bl[0] - 4))
    min_top = int(ctx.local_surface[mx]) + M['min_depth']
    est_span = n_levels * lg[1] + ch[1]
    max_top = h - M['floor_margin'] - est_span
    if max_top <= min_top:
        return None
    top_y = int(rng.integers(min_top, max_top + 1))
    if not spaced((mx, top_y + est_span // 2), centers, M['spacing']):
        return None

    corridors = []
    y = top_y
    for _ in range(n_levels):
        height = int(rng.integers(ch[0], ch[1] + 1))
        bottom = y + height + 1
        left_len = int(rng.integers(bl[0], bl[1] + 1))
        right_len = int(rng.integers(bl[0], bl[1] + 1))
        c_left, c_right = mx - left_len, mx + right_len
        while c_left < mx - half - 5 and not box_clear(M, ctx, c_left, y, mx + half + 1, bottom, placed_boxes):
            c_left += 3
        while c_right > mx + half + 5 and not box_clear(M, ctx, mx - half - 1, y, c_right, bottom, placed_boxes):
            c_right -= 3
        if not box_clear(M, ctx, c_left, y, c_right, bottom, placed_boxes):
            break
        corridors.append(Corridor(c_left, c_right, y, bottom))
        gap = max(height + 4, int(rng.integers(lg[0], lg[1] + 1)))
        y += gap

    if len(corridors) < 2:
        return None

    shafts = [Shaft(mx, corridors[0].top, corridors[-1].bottom, half, corridors[0].floor)]

    # 1. Secondary branching ladder shafts with additional galleries going up or down
    target_branches = int(rng.integers(M['side_shafts'][0], M['side_shafts'][1] + 1))
    branches = 0
    for _ in range(target_branches * 5):
        if branches >= target_branches:
            break
        host = corridors[int(rng.integers(len(corridors)))]
        going_down = bool(rng.random() < 0.5)
        lo, hi = host.left + margin, host.right - margin
        if lo > hi:
            continue
        sx = int(rng.integers(lo, hi + 1))
        extra_n = int(rng.integers(M['side_shaft_levels'][0], M['side_shaft_levels'][1] + 1))
        extras = []
        cur_y = host.top
        for _ in range(extra_n):
            eh = int(rng.integers(ch[0], ch[1] + 1))
            gap = max(eh + 4, int(rng.integers(lg[0], lg[1] + 1)))
            ny = cur_y + gap if going_down else cur_y - gap
            nb = ny + eh + 1
            el = int(rng.integers(bl[0] // 2 + 5, bl[1] + 1))
            er = int(rng.integers(bl[0] // 2 + 5, bl[1] + 1))
            ec = Corridor(sx - el, sx + er, ny, nb)
            if (box_clear(M, ctx, ec.left, ec.top, ec.right, ec.bottom, placed_boxes)
                    and all(not overlaps(ec, other, pad=1) for other in corridors + extras)
                    and all(not overlaps(ec, s, pad=1) for s in shafts)):
                extras.append(ec)
                cur_y = ny
            else:
                break
        if not extras:
            continue
        group = [host] + extras
        st = min(c.top for c in group)
        sb = max(c.bottom for c in group)
        lt = min(c.floor for c in group)
        if (box_clear(M, ctx, sx - half - 1, st, sx + half + 1, sb, placed_boxes)
                and shaft_fits(sx, st, sb, half, corridors + extras, shafts, shaft_sp)):
            corridors += extras
            shafts.append(Shaft(sx, st, sb, half, lt))
            branches += 1

    # 2. Extra vertical connecting ladder shafts between overlapping galleries (loops & extra climbs)
    target_links = int(rng.integers(M['connect_shafts'][0], M['connect_shafts'][1] + 1))
    links = 0
    ordered = sorted(corridors, key=lambda c: c.top)
    pairs = []
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            ol = max(a.left, b.left) + margin
            oh = min(a.right, b.right) - margin
            if ol <= oh and b.top - a.bottom <= lg[1] * 2:
                pairs.append((a, b, ol, oh))
    rng.shuffle(pairs)
    for a, b, ol, oh in pairs:
        if links >= target_links:
            break
        for _ in range(4):
            sx = int(rng.integers(ol, oh + 1))
            st, sb, lt = a.top, b.bottom, a.floor
            if (box_clear(M, ctx, sx - half - 1, st, sx + half + 1, sb, placed_boxes)
                    and shaft_fits(sx, st, sb, half, corridors, shafts, shaft_sp)):
                shafts.append(Shaft(sx, st, sb, half, lt))
                links += 1
                break

    if len(corridors) < 3 or len(shafts) < 2:
        return None
    return corridors, shafts


def carve_mineshaft(M, ctx, corridors, shafts, rng, area):
    fg, bg, liquid, liquid_kind, base = ctx.fg, ctx.bg, ctx.liquid, ctx.liquid_kind, ctx.base
    B = M['blocks']
    wood = content.blocks[B['wood']]
    ladder = content.blocks[B['ladder']]
    stone_num = base.num
    cave_wall = base.wall_num or 0
    w = fg.shape[1]

    # 1. Clear liquids and carve stone shaft framing (keeping natural cave backwall)
    for s in shafts:
        x0, x1 = s.left, s.right
        clear_liquid(liquid, liquid_kind, x0, s.top, x1, s.bottom)
        ensure_backwall(bg, x0, s.top, x1, s.bottom, cave_wall)
        fg[s.top:s.bottom + 1, x0:x1 + 1] = stone_num
        fg[s.top + 1:s.bottom, s.mx - s.half:s.mx + s.half + 1] = AIR

    # 2. Carve stone horizontal galleries (max 4 tall), preserving natural cave background
    open_ends = []
    for c in corridors:
        clear_liquid(liquid, liquid_kind, c.left, c.top, c.right, c.bottom)
        ensure_backwall(bg, c.left, c.top, c.right, c.bottom, cave_wall)
        for side, ex in ((-1, c.left - 1), (1, c.right + 1)):
            if 1 <= ex < w - 1 and (fg[c.top + 1:c.bottom, ex] == AIR).any():
                open_ends.append((c, side))
        fg[c.top + 1:c.bottom, c.left:c.right + 1] = AIR
        fg[c.bottom, c.left:c.right + 1] = stone_num
        fg[c.top, c.left:c.right + 1] = stone_num

    # 3. Periodic wooden ceiling beams with a wood_background support pillar going down to the stone floor
    spacing = M['beam_spacing']
    for c in corridors:
        for x in range(c.left + 2, c.right - 1, spacing):
            if any(s.left - 1 <= x <= s.right + 1 and s.top <= c.bottom and c.top <= s.bottom for s in shafts):
                continue
            fg[c.top, x] = wood.num
            bg[c.top:c.bottom, x] = wood.wall_num

    # 4. Shaft landings, wooden frame headers/pillars, and continuous central ladder column
    taken = set()
    for s in shafts:
        fg[s.bottom, s.mx - s.half:s.mx + s.half + 1] = stone_num
        fg[s.top, s.mx - s.half:s.mx + s.half + 1] = stone_num
        for c in corridors:
            if c.left <= s.mx <= c.right and s.top <= c.top and c.bottom <= s.bottom:
                if c.left < s.mx - s.half:
                    fg[c.top + 1:c.bottom, s.left] = AIR
                if c.right > s.mx + s.half:
                    fg[c.top + 1:c.bottom, s.right] = AIR
                if c.top > s.top:
                    fg[c.top, s.mx - s.half:s.mx + s.half + 1] = AIR
                fg[c.top, s.left] = wood.num
                fg[c.top, s.right] = wood.num
                bg[c.top:c.bottom, s.left] = wood.wall_num
                bg[c.top:c.bottom, s.right] = wood.wall_num
                fg[c.bottom, s.mx - s.half:s.mx + s.half + 1] = stone_num
                for lx in range(s.mx - s.half, s.mx + s.half + 1):
                    taken.add((lx, c.floor))
                    taken.add((lx, c.floor - 1))
        fg[s.ladder_top:s.bottom, s.mx] = ladder.num
        for y in range(s.top, s.bottom + 1):
            for x in range(s.mx - s.half, s.mx + s.half + 1):
                taken.add((x, y))

    # 5. Ensure at least one corridor opens out into the surrounding caves
    if not open_ends:
        dig_entrance(M, ctx, corridors, area)

    # 6. Decorate with chests, pots, rocks, cobwebs, and subtle glow lichen
    decorate(M, fg, rng, corridors, taken)


def dig_entrance(M, ctx, corridors, area):
    fg, bg, liquid_kind, base, forbidden = ctx.fg, ctx.bg, ctx.liquid_kind, ctx.base, ctx.forbidden_walls
    max_t = M['exit_max_tunnel']
    cave_wall = base.wall_num or 0
    for c in corridors:
        rows = range(c.floor - 2, c.floor + 1)
        for side in (-1, 1):
            start = c.left - 1 if side < 0 else c.right + 1
            cells = []
            for k in range(max_t):
                x = start + side * k
                if not (area[0] <= x < area[1]):
                    break
                if any(int(bg[y, x]) in forbidden or liquid_kind[y, x] != 0 for y in rows):
                    break
                if all(fg[y, x] == AIR for y in rows):
                    for cx, cy in cells:
                        fg[cy, cx] = AIR
                        if cave_wall and bg[cy, cx] == 0:
                            bg[cy, cx] = cave_wall
                    for cx, _ in cells:
                        if fg[c.bottom, cx] == AIR:
                            fg[c.bottom, cx] = base.num
                    return True
                cells += [(x, y) for y in rows]
    return False


def grow_web(fg, rng, x, y, size, web_num, c, taken):
    cells = [(x, y)]
    fg[y, x] = web_num
    for _ in range(size - 1):
        cx, cy = cells[int(rng.integers(len(cells)))]
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        rng.shuffle(dirs)
        for dx, dy in dirs:
            nx, ny = cx + dx, cy + dy
            if (c.left <= nx <= c.right and c.top + 1 <= ny <= c.floor
                    and fg[ny, nx] == AIR and (nx, ny) not in taken):
                fg[ny, nx] = web_num
                cells.append((nx, ny))
                break


def decorate(M, fg, rng, corridors, taken):
    blocks, B = content.blocks, M['blocks']
    chest_cfg = M['chest']
    decor = M['decor']
    wood_num = blocks[B['wood']].num
    chest_num = blocks[B['chest']].num
    web_num = blocks['cobweb'].num

    # Chests across the mineshaft, biased toward corridor ends and spaced apart
    all_floor = []
    for c in corridors:
        mid = (c.left + c.right) / 2
        for x in range(c.left + 1, c.right):
            if fg[c.floor, x] == AIR and (x, c.floor) not in taken and solid_at(fg, x, c.bottom):
                all_floor.append((abs(x - mid), x, c.floor))
    all_floor.sort(reverse=True)
    split = max(1, len(all_floor) * 3 // 5)
    outer_spots = [(x, y) for _, x, y in all_floor[:split]]
    inner_spots = [(x, y) for _, x, y in all_floor[split:]]
    rng.shuffle(outer_spots)
    rng.shuffle(inner_spots)
    candidates = outer_spots + inner_spots
    target_chests = int(rng.integers(chest_cfg['count'][0], chest_cfg['count'][1] + 1))
    min_sp = chest_cfg['min_spacing'] ** 2
    placed_chests = []
    for x, y in candidates:
        if len(placed_chests) >= target_chests:
            break
        if all((x - px) ** 2 + (y - py) ** 2 >= min_sp for px, py in placed_chests):
            fg[y, x] = chest_num
            taken.add((x, y))
            placed_chests.append((x, y))

    # Floor decor (pots & rocks), cobweb clusters near wood beams/corners, and sparse glow_lichen
    web_cfg = decor['cobweb']
    for c in corridors:
        floor = [x for x in range(c.left + 1, c.right)
                 if fg[c.floor, x] == AIR and (x, c.floor) not in taken and solid_at(fg, x, c.bottom)]
        rng.shuffle(floor)
        for block_id, (lo, hi) in decor['floor'].items():
            num = blocks[block_id].num
            for _ in range(int(rng.integers(lo, hi + 1))):
                if floor:
                    fx = floor.pop()
                    fg[c.floor, fx] = num
                    taken.add((fx, c.floor))

        ceil_spots = [(x, c.top + 1) for x in range(c.left, c.right + 1)
                      if fg[c.top + 1, x] == AIR and (x, c.top + 1) not in taken]
        beam_spots = [(x, y) for x, y in ceil_spots
                      if fg[c.top, x] == wood_num or (x > c.left and fg[c.top, x - 1] == wood_num)
                      or (x < c.right and fg[c.top, x + 1] == wood_num) or x in (c.left, c.right)]
        side_spots = [(x, y) for y in range(c.top + 1, c.floor + 1) for x in (c.left, c.left + 1, c.right - 1, c.right)
                      if c.left <= x <= c.right and fg[y, x] == AIR and (x, y) not in taken]
        rng.shuffle(beam_spots)
        rng.shuffle(ceil_spots)
        rng.shuffle(side_spots)
        ceil_pool = beam_spots + ceil_spots
        n_webs = int(rng.integers(web_cfg['clusters'][0], web_cfg['clusters'][1] + 1))
        for _ in range(n_webs):
            pool = ceil_pool if (ceil_pool and rng.random() < web_cfg['ceiling_chance']) else (side_spots or ceil_pool)
            while pool:
                wx, wy = pool.pop(0)
                if fg[wy, wx] == AIR and (wx, wy) not in taken:
                    sz = int(rng.integers(web_cfg['size'][0], web_cfg['size'][1] + 1))
                    grow_web(fg, rng, wx, wy, sz, web_num, c, taken)
                    break

        wall_spots = [(x, y) for y in range(c.top + 1, min(c.top + 3, c.floor + 1)) for x in range(c.left + 1, c.right)
                      if fg[y, x] == AIR and (x, y) not in taken]
        rng.shuffle(wall_spots)
        for block_id, (lo, hi) in decor.get('wall', {}).items():
            num = blocks[block_id].num
            for _ in range(int(rng.integers(lo, hi + 1))):
                while wall_spots:
                    lx, ly = wall_spots.pop()
                    if fg[ly, lx] == AIR and (lx, ly) not in taken:
                        fg[ly, lx] = num
                        break


def place(d, ctx, rng, count=None):
    M = d.data
    area = ctx.area(M['margin_x'])
    target = target_count(d, ctx.biome, rng, count)
    centers, placed, placed_boxes = [], [], []
    for _ in range(M['tries']):
        if len(placed) >= target:
            break
        res = build_layout(M, ctx, rng, area, centers, placed_boxes)
        if res is None:
            continue
        corridors, shafts = res
        carve_mineshaft(M, ctx, corridors, shafts, rng, area)
        rects = [c.rect for c in corridors] + [s.rect for s in shafts]
        outer = (min(r[0] for r in rects), min(r[1] for r in rects),
                 max(r[2] for r in rects), max(r[3] for r in rects))
        cx = shafts[0].mx
        cy = (shafts[0].top + shafts[0].bottom) // 2
        centers.append((cx, cy))
        placed_boxes.extend(rects)
        placed.append(dict(id=f'{ctx.biome.id}_{len(placed)}', biome=ctx.biome.id, outer=outer, rects=rects))
    return placed
