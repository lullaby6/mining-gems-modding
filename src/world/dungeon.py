from src import content
from src.world.structure import AIR, clear_liquid, rects_overlap, solid_at, spaced, target_count


class Room:
    def __init__(self, left, top, width, height, parent=None):
        self.left, self.top = left, top
        self.right, self.bottom = left + width - 1, top + height - 1
        self.parent = parent
        self.depth = 0 if parent is None else parent.depth + 1

    @property
    def inner(self):
        return self.left + 1, self.top + 1, self.right - 1, self.bottom - 1

    @property
    def center(self):
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    @property
    def floor(self):
        return self.bottom - 1

    @property
    def outer(self):
        return self.left, self.top, self.right, self.bottom


def fits(D, room, rooms, ctx, surface, area):
    h = ctx.fg.shape[0]
    if room.left < area[0] or room.right >= area[1] or room.bottom >= h - D['floor_margin']:
        return False
    if room.top < surface[room.left] + D['min_depth']:
        return False
    if ctx.avoid_boxes:
        box = room.outer
        if any(rects_overlap(box, ab, pad=pad or 2) for ab, pad in ctx.avoid_boxes):
            return False
    return all(not rects_overlap(room.inner, o.outer) and not rects_overlap(o.inner, room.outer) for o in rooms)


def size(D, rng):
    return (int(rng.integers(D['room_width'][0], D['room_width'][1] + 1)),
            int(rng.integers(D['room_height'][0], D['room_height'][1] + 1)))


def start_room(D, ctx, rng, surface, area, others):
    fg, h = ctx.fg, ctx.fg.shape[0]
    for _ in range(D['start_tries']):
        x = int(rng.integers(*area))
        y = surface[x] + int(rng.integers(D['min_depth'], h - surface[x] - D['floor_margin']))
        if y + 1 >= h or fg[y, x] != AIR or fg[y + 1, x] == AIR:
            continue
        side = 1 if rng.random() < 0.5 else -1
        rw, rh = size(D, rng)
        left = x + 1 if side > 0 else x - rw
        room = Room(left, y + 2 - rh, rw, rh)
        if fits(D, room, others, ctx, surface, area):
            return room, (room.left if side > 0 else room.right, y, x)
    return None, None


def neighbor(D, parent, rng):
    rw, rh = size(D, rng)
    dh = D['door_height']
    if rng.random() < D['vertical_chance']:
        left = parent.left + int(rng.integers(-(rw - 4), parent.right - parent.left - 3))
        if rng.random() < 0.5:
            return Room(left, parent.top - rh + 1, rw, rh, parent), 'up'
        return Room(left, parent.bottom, rw, rh, parent), 'down'
    top = parent.top + int(rng.integers(-(rh - dh - 2), parent.bottom - parent.top - dh - 1))
    if rng.random() < 0.5:
        return Room(parent.right, top, rw, rh, parent), 'right'
    return Room(parent.left - rw + 1, top, rw, rh, parent), 'left'


def linkable(D, a, b, side):
    ai, bi = a.inner, b.inner
    if side in ('left', 'right'):
        return min(ai[3], bi[3]) - max(ai[1], bi[1]) + 1 >= D['door_height']
    return min(ai[2], bi[2]) - max(ai[0], bi[0]) + 1 >= 3


def layout(D, ctx, rng, surface, area, others, centers):
    start, entrance = start_room(D, ctx, rng, surface, area, others)
    if start is None or not spaced(start.center, centers, D['spacing']):
        return [], [], None
    rooms, links = [start], []
    target = int(rng.integers(D['rooms'][0], D['rooms'][1] + 1))
    for _ in range(D['attempts']):
        if len(rooms) >= target:
            break
        parent = rooms[int(rng.integers(len(rooms)))]
        room, side = neighbor(D, parent, rng)
        if not fits(D, room, rooms + others, ctx, surface, area) or not linkable(D, parent, room, side):
            continue
        rooms.append(room)
        links.append((parent, room, side))
    return rooms, links, entrance


def inside_any(x, y, rooms):
    return any(r.left <= x <= r.right and r.top <= y <= r.bottom for r in rooms)


def dig_exit(D, fg, far, sx, rooms, area):
    dh, h = D['door_height'], fg.shape[0]
    rows = range(far.floor - dh + 1, far.floor + 1)
    away = 1 if far.center[0] >= sx else -1
    for side in (away, -away):
        wall = far.right if side > 0 else far.left
        cells = [(wall, y) for y in rows]
        for k in range(1, D['exit']['max_tunnel'] + 1):
            x = wall + side * k
            if not (area[0] <= x < area[1]) or any(inside_any(x, y, rooms) for y in rows) or rows[-1] >= h:
                break
            if all(fg[y, x] == AIR for y in rows):
                for cx, cy in cells:
                    fg[cy, cx] = AIR
                return True
            cells += [(x, y) for y in rows]
    return False


def place_exit(D, fg, placed, rooms, area):
    """A second way out: a door at floor level in the room farthest from the entrance, with a tunnel through the rock
    to the nearest open space on that side (`exit.max_tunnel` tiles at most)."""
    start = placed[0]
    sx, sy = start.center
    order = sorted(placed[1:], key=lambda r: (r.depth, (r.center[0] - sx) ** 2 + (r.center[1] - sy) ** 2), reverse=True)
    return any(dig_exit(D, fg, far, sx, rooms, area) for far in order)


def drop_orphan_hangers(fg, rooms):
    blocks = content.blocks
    h, w = fg.shape
    for side, step in (('above', 1), ('below', -1)):
        hangers = {b.num for b in blocks if b.get('needs_support') == side and b.get('support_prune', True)}
        if not hangers:
            continue
        held = {b.num for b in blocks if b.get('solid', True)} | hangers
        for r in rooms:
            for x in range(max(0, r.left - 1), min(w, r.right + 2)):
                lo, hi = max(1, r.top - 1), min(h - 1, r.bottom + 2)
                y = lo if step > 0 else hi - 1
                while lo <= y < hi:
                    if int(fg[y, x]) in hangers and int(fg[y - step, x]) not in held:
                        while 0 <= y < h and int(fg[y, x]) in hangers:
                            fg[y, x] = AIR
                            y += step
                    else:
                        y += step


def standable(fg, x0, x1, y, taken):
    return [x for x in range(x0, x1 + 1)
            if fg[y, x] == AIR and (x, y) not in taken and solid_at(fg, x, y + 1)]


def build_platforms(D, fg, rng, room, taken):
    p, B = D['platforms'], D['blocks']
    x0, y0, x1, y1 = room.inner
    brick, vine = content.blocks[B['wall']].num, content.blocks[B['vine']].num
    levels = []
    if x1 - x0 + 1 < p['min_length'] + 2 or rng.random() >= p['chance']:
        return levels
    room_h = y1 - y0 + 1
    count = min(p['max'], (room_h - p['margin']) // p['min_gap'])
    if count <= 0:
        return levels
    count = int(rng.integers(1, count + 1))
    for i in range(count):
        y = y1 - (i + 1) * p['min_gap']
        if y - y0 < p['margin']:
            break
        length = int(rng.integers(p['min_length'], max(p['min_length'], x1 - x0 - 1) + 1))
        if rng.random() < p['side_chance']:
            px0, px1 = x0, min(x1 - 1, x0 + length - 1)
            vx = px1 + 1
        else:
            px1, px0 = x1, max(x0 + 1, x1 - length + 1)
            vx = px0 - 1
        while px0 <= px1 and (px1, y) in taken:
            px1 -= 1
        while px0 <= px1 and (px0, y) in taken:
            px0 += 1
        if px1 - px0 + 1 < p['min_length']:
            continue
        if any((x, y) in taken for x in range(px0, px1 + 1)):
            continue
        if not (x0 <= vx <= x1) or (vx, y) in taken:
            vx = px0 - 1 if vx > px1 else px1 + 1
            if not (x0 <= vx <= x1) or (vx, y) in taken:
                continue
        fg[y, px0:px1 + 1] = brick
        if rng.random() < p['gap_chance'] and px1 - px0 + 1 > p['min_length'] + 1:
            hole = int(rng.integers(px0 + 1, px1))
            fg[y, hole] = AIR
        below = y + 1
        while below <= y1 and fg[below, vx] == AIR:
            below += 1
        fg[y:below, vx] = vine
        for k in range(y, below):
            taken.add((vx, k))
        levels.append((y - 1, px0, px1))
    return levels


def build_subroom(D, fg, rng, room, taken):
    s, B = D['subroom'], D['blocks']
    x0, y0, x1, y1 = room.inner
    if (x1 - x0 + 1) < s['min_room'][0] or (y1 - y0 + 1) < s['min_room'][1]:
        return []
    if rng.random() >= s['chance']:
        return []
    brick, vine = content.blocks[B['wall']].num, content.blocks[B['vine']].num
    w = int(rng.integers(s['width'][0], s['width'][1] + 1))
    h = int(rng.integers(s['height'][0], s['height'][1] + 1))
    if w > x1 - x0 - s['margin'] or h > y1 - y0 - s['margin']:
        return []
    left = int(rng.integers(x0 + 1, x1 - w))
    top = y1 - h + 1
    if any((x, y) in taken for y in range(top, y1 + 1) for x in range(left, left + w)):
        return []
    fg[top, left:left + w] = brick
    fg[top:y1 + 1, left] = brick
    fg[top:y1 + 1, left + w - 1] = brick
    inner_x0, inner_x1 = left + 1, left + w - 2
    fg[top + 1:y1 + 1, inner_x0:inner_x1 + 1] = AIR
    if rng.random() < s['door_chance']:
        side = left if rng.random() < 0.5 else left + w - 1
        fg[y1 - 1:y1 + 1, side] = AIR
    else:
        hole = int(rng.integers(inner_x0, inner_x1 + 1))
        fg[top, hole] = AIR
        fg[top:y1 + 1, hole] = vine
        for k in range(top, y1 + 1):
            taken.add((hole, k))
    vx = left - 1 if left - 1 > x0 else left + w
    if x0 <= vx <= x1:
        below = top + 1
        while below <= y1 and fg[below, vx] == AIR:
            below += 1
        fg[top:below, vx] = vine
        for k in range(top, below):
            taken.add((vx, k))
    return [(top - 1, left, left + w - 1), (y1, inner_x0, inner_x1)]


def decorate(D, fg, rng, rooms):
    from src.world.generation import hang_column
    blocks, B = content.blocks, D['blocks']
    far = max(r.depth for r in rooms)
    chest = D['chest']
    for r in rooms:
        x0, y0, x1, y1 = r.inner
        taken = {(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
                 if fg[y, x] == blocks[B['vine']].num}
        levels = [(y1, x0, x1)] + build_platforms(D, fg, rng, r, taken) + build_subroom(D, fg, rng, r, taken)
        can_chest = r.depth >= min(chest['min_distance'], far) and r.depth > 0
        decor = D['decor']
        for ly, lx0, lx1 in levels:
            floor = standable(fg, lx0, lx1, ly, taken)
            rng.shuffle(floor)
            if can_chest and floor and rng.random() < chest['chance']:
                fg[ly, floor.pop()] = blocks[B['chest']].num
                can_chest = False
            for block_id, (lo, hi) in decor['floor'].items():
                for _ in range(int(rng.integers(lo, hi + 1))):
                    if floor:
                        fg[ly, floor.pop()] = blocks[block_id].num
        corners = [(x0, y0), (x1, y0), (x0 + 1, y0), (x1 - 1, y0), (x0, y0 + 1), (x1, y0 + 1)]
        for ly, lx0, lx1 in levels[1:]:
            corners += [(lx0, ly + 2), (lx1, ly + 2)]
        corners = [(x, y) for x, y in corners if y0 <= y <= y1 and (x, y) not in taken]
        rng.shuffle(corners)
        for block_id, (lo, hi) in decor['corner'].items():
            for _ in range(int(rng.integers(lo, hi + 1))):
                if corners:
                    x, y = corners.pop()
                    if fg[y, x] == AIR:
                        fg[y, x] = blocks[block_id].num
        walls = [(x, y) for y in range(y0, y1) for x in (x0, x1)] + [(x, y0) for x in range(x0 + 1, x1)]
        rng.shuffle(walls)
        for block_id, (lo, hi) in decor['wall'].items():
            for _ in range(int(rng.integers(lo, hi + 1))):
                if walls:
                    x, y = walls.pop()
                    if fg[y, x] == AIR:
                        fg[y, x] = blocks[block_id].num
        ceiling = [x for x in range(x0, x1 + 1) if fg[y0, x] == AIR]
        rng.shuffle(ceiling)
        for block_id, (lo, hi) in decor['ceiling'].items():
            for _ in range(int(rng.integers(lo, hi + 1))):
                if ceiling:
                    alt = D['unstable'].get(block_id)
                    kind = blocks[alt if alt and rng.random() < D['unstable_chance'] else block_id]
                    hang_column(fg, rng, ceiling.pop(), y0, kind.num, kind.decoration['body'])
        if rng.random() < D['arrow_trap_chance']:
            side = 1 if rng.random() < 0.5 else -1
            wall, inside = (r.left, x0) if side > 0 else (r.right, x1)
            rows = [y for y in range(y0 + 1, y1 + 1) if fg[y, wall] == blocks[B['wall']].num
                    and fg[y, inside] == AIR and (inside, y) not in taken]
            if rows:
                trap = D['arrow_trap']['right' if side > 0 else 'left']
                fg[rows[int(rng.integers(len(rows)))], wall] = blocks[trap].num


def place_one(D, ctx, rng, surface, area, others, centers):
    rooms, links, entrance = layout(D, ctx, rng, surface, area, others, centers)
    if not rooms:
        return []
    fg, bg, liquid, liquid_kind = ctx.fg, ctx.bg, ctx.liquid, ctx.liquid_kind
    B = D['blocks']
    brick = content.blocks[B['wall']]
    vine = content.blocks[B['vine']].num
    for r in rooms:
        fg[r.top:r.bottom + 1, r.left:r.right + 1] = brick.num
        bg[r.top:r.bottom + 1, r.left:r.right + 1] = brick.wall_num
        clear_liquid(liquid, liquid_kind, r.left, r.top, r.right, r.bottom)
    for r in rooms:
        x0, y0, x1, y1 = r.inner
        fg[y0:y1 + 1, x0:x1 + 1] = AIR
    dh = D['door_height']
    for a, b, side in links:
        if side in ('left', 'right'):
            x = b.left if side == 'right' else b.right
            low = min(a.floor, b.floor)
            high = max(a.inner[1], b.inner[1]) + dh - 1
            bottom = int(rng.integers(high, low + 1)) if rng.random() < D['raised_door_chance'] else low
            fg[bottom - dh + 1:bottom + 1, x] = AIR
            for room in (a, b):
                if bottom < room.floor:
                    col = x + 1 if room.left == x else x - 1
                    fg[room.inner[1]:room.floor + 1, col] = vine
        else:
            upper, lower = (b, a) if side == 'up' else (a, b)
            row = upper.bottom
            lo, hi = max(upper.inner[0], lower.inner[0]), min(upper.inner[2], lower.inner[2])
            x = int(rng.integers(lo, hi))
            fg[row, x:x + 2] = AIR
            fg[row:lower.floor + 1, x] = vine
    ex, ey, outside = entrance
    fg[ey - dh + 1:ey + 1, ex] = AIR
    fg[ey - dh + 1:ey + 1, outside] = AIR
    decorate(D, fg, rng, rooms)
    return rooms


def place(d, ctx, rng, count=None):
    D = d.data
    area = ctx.area(D['margin_x'])
    surface = ctx.local_surface
    target = target_count(d, ctx.biome, rng, count)
    rooms, centers, dungeons = [], [], []
    for _ in range(D['tries']):
        if len(centers) >= target:
            break
        placed = place_one(D, ctx, rng, surface, area, rooms, centers)
        if placed:
            rooms += placed
            centers.append(placed[0].center)
            dungeons.append(placed)
    # exits go last and use no rng: the rest of the world stays deterministic
    for placed in dungeons:
        place_exit(D, ctx.fg, placed, rooms, area)
    drop_orphan_hangers(ctx.fg, rooms)
    result = []
    for idx, placed in enumerate(dungeons):
        rects = [r.outer for r in placed]
        outer = (min(r[0] for r in rects), min(r[1] for r in rects),
                 max(r[2] for r in rects), max(r[3] for r in rects))
        result.append(dict(id=f'{ctx.biome.id}_{idx}', biome=ctx.biome.id, outer=outer, rects=rects))
    return result
