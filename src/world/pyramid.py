import math, random
import numpy as np
from src import config, content
from src.world.goblin_settlement import dig_out, seal
from src.world.structure import AIR, shift_default, spaced, target_count

# 8 directions, for growing / shrinking a mask by whole tiles (chebyshev: diagonals count as one)
AROUND = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def rint(rng, pair):
    return int(rng.integers(pair[0], pair[1] + 1))


def shifted(m, dy, dx):
    out = np.zeros_like(m)
    h, w = m.shape
    out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = m[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def erode(m, n):
    for _ in range(n):
        k = m.copy()
        for dy, dx in AROUND:
            k &= shifted(m, dy, dx)
        m = k
    return m


def dilate(m, n):
    for _ in range(n):
        k = m.copy()
        for dy, dx in AROUND:
            k |= shifted(m, dy, dx)
        m = k
    return m


def extent(row):
    xs = np.flatnonzero(row)
    return (int(xs[0]), int(xs[-1])) if len(xs) else None


def layout(P, rng):
    # everything in local coordinates: row 0 = the apex, column `half` = the middle. A stepped triangle (each row
    # one tile wider on each side), `shell` tiles of brick all around; inside, levels of corridors cut into cells
    # (a maze: doorways between cells, vines down through the floors), and the treasure room at the top with
    # `treasure.shell` tiles of brick around it, reached by a shaft up from the highest level
    S, M, T = P['size'], P['maze'], P['treasure']
    half = rint(rng, S['half'])
    rows, cols = half + 1, 2 * half + 1
    mask = np.zeros((rows, cols), bool)
    for r in range(rows):
        mask[r, half - r:half + r + 1] = True
    inner = erode(mask, S['shell'])
    vault = erode(mask, T['shell'])

    # the treasure room: as high up as it fits with its shell
    tw, th = rint(rng, T['width']), rint(rng, T['height'])
    c0 = half - tw // 2
    c1 = c0 + tw - 1
    r0 = next((r for r in range(rows - th) if vault[r:r + th, c0:c1 + 1].all()), None)
    if r0 is None:
        return None
    rf = r0 + th - 1                        # the room's lowest air row; its floor is the `shell` rows below

    # the levels, from the bottom up, while they stay under the treasure room's floor
    ch, step = M['corridor'], M['corridor'] + 1
    bottom = max(r for r in range(rows) if inner[r].any())
    levels = []
    k = 0
    while True:
        lb = bottom - k * step
        lt = lb - ch + 1
        if lt < rf + 1 + T['shell']:
            break
        ext = extent(inner[lt])
        if ext is None or ext[1] - ext[0] + 1 < M['min_width']:
            break
        levels.append(dict(top=lt, bottom=lb, x0=ext[0], x1=ext[1], cells=cells_of(M, rng, ext)))
        k += 1
    if len(levels) < 2:
        return None
    return dict(half=half, rows=rows, cols=cols, mask=mask, inner=inner, room=(c0, r0, c1, rf), levels=levels)


def cells_of(M, rng, ext):
    # cut a level into cells, one brick between each: [(x0, x1)]
    x0, x1 = ext
    out, x = [], x0
    while x <= x1:
        w = rint(rng, M['cell_width'])
        if x + w - 1 >= x1 - M['min_last']:
            out.append((x, x1))
            break
        out.append((x, x + w - 1))
        x += w + 1
    return out


def maze(P, rng, levels):
    # a random spanning tree over the cells (every cell reachable, one way), plus a few extra links (`loops`).
    # Links: ('h', level, cell) = the doorway between cell and cell + 1; ('v', level, cell, upper cell, column)
    nodes = [(k, i) for k, lv in enumerate(levels) for i in range(len(lv['cells']))]
    parent = {n: n for n in nodes}

    def find(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    edges = []
    for k, lv in enumerate(levels):
        for i in range(len(lv['cells']) - 1):
            edges.append(('h', k, i))
        if k + 1 < len(levels):
            for i, (a0, a1) in enumerate(lv['cells']):
                for j, (b0, b1) in enumerate(levels[k + 1]['cells']):
                    lo, hi = max(a0, b0), min(a1, b1)
                    if hi >= lo:
                        edges.append(('v', k, i, j, int(rng.integers(lo, hi + 1))))
    order = rng.permutation(len(edges))
    links = []
    for e in (edges[int(i)] for i in order):
        a = (e[1], e[2])
        b = (e[1], e[2] + 1) if e[0] == 'h' else (e[1] + 1, e[3])
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
            links.append(e)
        elif rng.random() < P['maze']['loops']:
            links.append(e)
    return links


def carve(P, ctx, L, rng, ox, oy):
    fg, bg = ctx.fg, ctx.bg
    B, blocks = P['blocks'], content.blocks
    brick, vine = blocks[B['brick']], blocks[B['vine']].num
    M, T = P['maze'], P['treasure']
    mask, inner, levels = L['mask'], L['inner'], L['levels']
    rows, cols = L['rows'], L['cols']
    h, w = fg.shape

    def at(r, c):
        return oy + r, ox + c

    # the chamber around it: the pyramid stands in a cave of its own, `chamber.margin` tiles all around
    m = P['chamber']['margin']
    big = np.zeros((rows + m, cols + 2 * m), bool)
    big[m:, m:m + cols] = mask
    room = dilate(big, m)
    room[m + rows:] = False
    chamber = room & ~big
    by, bx = oy - m, ox - m
    sub = (slice(by, by + rows + m), slice(bx, bx + cols + 2 * m))
    fg[sub][chamber] = AIR
    if ctx.base.wall_num:
        bg[sub][chamber & (bg[sub] == 0)] = ctx.base.wall_num
    ctx.liquid[sub][room] = 0
    ctx.liquid_kind[sub][room] = 0
    floor = slice(bx, bx + cols + 2 * m)
    solid = np.zeros(256, bool)
    for b in blocks:
        solid[b.num] = bool(b.get('solid', True))
    under = fg[oy + rows, floor]
    under[~solid[under]] = ctx.base.num        # the chamber and the pyramid stand on rock
    ctx.liquid[oy + rows, floor] = 0
    ctx.liquid_kind[oy + rows, floor] = 0

    # the pyramid: all brick, brick back wall
    psub = (slice(oy, oy + rows), slice(ox, ox + cols))
    fg[psub][mask] = brick.num
    if brick.wall_num:
        bg[psub][mask] = brick.wall_num

    # the corridors: each level's rows, each row as wide as the inside reaches there (the ends follow the slope)
    for lv in levels:
        for r in range(lv['top'], lv['bottom'] + 1):
            ext = extent(inner[r])
            if ext:
                fg[oy + r, ox + ext[0]:ox + ext[1] + 1] = AIR
        # a brick between each two cells
        for (a0, a1), _ in zip(lv['cells'], lv['cells'][1:]):
            fg[oy + lv['top']:oy + lv['bottom'] + 1, ox + a1 + 1] = brick.num

    links = maze(P, rng, levels)
    doors, holes = set(), set()
    for e in links:
        lv = levels[e[1]]
        if e[0] == 'h':
            x = lv['cells'][e[2]][1] + 1
            fg[oy + lv['bottom'] - M['door_height'] + 1:oy + lv['bottom'] + 1, ox + x] = AIR
            doors.add((e[1], e[2]))
        else:
            x = e[4]
            fg[oy + lv['top'] - 1:oy + lv['bottom'] + 1, ox + x] = vine     # through the floor of the level above
            holes.add((e[1], x))
            holes.add((e[1] + 1, x))

    # the treasure room and the shaft up to it from the highest level (vine all the way)
    c0, r0, c1, rf = L['room']
    fg[oy + r0:oy + rf + 1, ox + c0:ox + c1 + 1] = AIR
    top = levels[-1]
    near = [(max(a0, c0 + 1), min(a1, c1 - 1)) for a0, a1 in top['cells'] if min(a1, c1 - 1) >= max(a0, c0 + 1)]
    if not near:
        return None
    lo, hi = near[int(rng.integers(len(near)))]
    sx = int(rng.integers(lo, hi + 1))
    fg[oy + rf + 1:oy + top['bottom'] + 1, ox + sx] = vine
    holes.add((len(levels) - 1, sx))

    # the chests on the room's floor, away from the shaft
    free = [c for c in range(c0, c1 + 1) if abs(c - sx) > 1]
    n = min(rint(rng, T['chests']), len(free))
    picks = sorted(free[int(i)] for i in np.linspace(0, len(free) - 1, n).round().astype(int)) if n else []
    chests = []
    for c in dict.fromkeys(picks):
        fg[oy + rf, ox + c] = blocks[B['chest']].num
        chests.append([ox + c, oy + rf])

    # the entrances: through the shell on both sides, at a level of the lower part
    E = P['entrances']
    low = max(1, int(round(len(levels) * E['levels'])))
    entrances = []
    for side in (-1, 1):
        lv = levels[int(rng.integers(low))]
        for r in range(lv['bottom'] - E['height'] + 1, lv['bottom'] + 1):
            ext = extent(inner[r])
            c = ext[0] - 1 if side < 0 else ext[1] + 1
            while 0 <= c < cols and mask[r, c]:
                fg[oy + r, ox + c] = AIR
                c += side
        entrances.append([ox + c, oy + lv['bottom']])

    decorate(P, ctx, rng, ox, oy, L, doors, holes)

    # rock around the chamber where it meets open space, and a tunnel out from each side to the nearest cave
    own = np.zeros(fg.shape, bool)
    own[sub] |= room
    seal({'shell': P['seal']}, ctx, own, rng, (bx, by, bx + cols + 2 * m - 1, oy + rows - 1))
    for side, x in ((-1, bx), (1, bx + cols + 2 * m - 1)):
        dig_out({'entrance': P['exit']}, ctx, x, oy + rows - 1, side)

    # the zone: row by row, the chamber's width there (no cave enemies in it); its own creatures only appear inside
    # the pyramid (`spawn_rects`), never in the open chamber around it
    rects, inside = [], []
    for r in range(room.shape[0]):
        ext = extent(room[r])
        if ext:
            rects.append((bx + ext[0], by + r, bx + ext[1], by + r))
        ext = extent(big[r])
        if ext:
            inside.append((bx + ext[0], by + r, bx + ext[1], by + r))
    return dict(rects=rects, spawn_rects=inside, outer=(bx, by, bx + cols + 2 * m - 1, oy + rows), chests=chests, entrances=entrances,
                treasure=(ox + c0, oy + r0, ox + c1, oy + rf), shaft=[ox + sx, oy + rf + 1],
                vault=(ox + c0 - T['shell'], oy + r0 - T['shell'], ox + c1 + T['shell'], oy + rf + T['shell']))


def decorate(P, ctx, rng, ox, oy, L, doors, holes):
    # every cell: maybe a pot, a rock or a torch on the floor, cobwebs in its top corners, an arrow trap in a closed
    # wall shooting along the floor
    fg, B, D = ctx.fg, P['blocks'], P['decor']
    blocks = content.blocks
    brick = blocks[B['brick']].num
    for k, lv in enumerate(L['levels']):
        y, top = oy + lv['bottom'], oy + lv['top']
        for i, (a0, a1) in enumerate(lv['cells']):
            spots = [ox + c for c in range(a0, a1 + 1) if fg[y, ox + c] == AIR and (k, c) not in holes]
            rng.shuffle(spots)
            for key in ('pot', 'rock', 'torch'):
                if spots and rng.random() < D[key]:
                    fg[y, spots.pop()] = blocks[B[key]].num
            for x in (ox + a0, ox + a1):
                if fg[top, x] == AIR and rng.random() < D['cobweb']:
                    fg[top, x] = blocks[B['cobweb']].num
            if rng.random() < D['arrow_trap']:
                # a wall with no doorway: the partition on the left (shoots right) or on the right
                walls = []
                if i > 0 and (k, i - 1) not in doors:
                    walls.append((ox + a0 - 1, 'right'))
                if i + 1 < len(lv['cells']) and (k, i) not in doors:
                    walls.append((ox + a1 + 1, 'left'))
                if walls:
                    x, facing = walls[int(rng.integers(len(walls)))]
                    if fg[y, x] == brick:
                        fg[y, x] = blocks[B['arrow_trap'][facing]].num


def place(d, ctx, rng, count=None):
    P = d.data
    target = target_count(d, ctx.biome, rng, count)
    placed, centers, own = [], [], []
    h, w = ctx.shape
    m = P['chamber']['margin'] + P['seal']['min'] + 1
    for _ in range(P['tries']):
        if len(placed) >= target:
            break
        L = layout(P, rng)
        if L is None:
            continue
        rows, cols = L['rows'], L['cols']
        lo, hi = P['margin_x'] + m, w - P['margin_x'] - m - cols
        if hi <= lo:
            continue
        ox = int(rng.integers(lo, hi))
        top = ctx.min_row(ox, ox + cols, P['min_depth']) + m
        bottom = h - P['floor_margin'] - rows
        if bottom <= top:
            continue
        oy = int(rng.integers(top, bottom))
        box = (ox - m, oy - m, ox + cols - 1 + m, oy + rows + 1)
        center = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
        if not spaced(center, centers, P['spacing']):
            continue
        if not ctx.box_clear(*box, P['margin_x'], P['floor_margin'], P['min_depth'], avoid_pad=P['avoid_pad'],
                             wall_pad=P['wall_pad'], extra_boxes=own, extra_pad=P['avoid_pad']):
            continue
        item = carve(P, ctx, L, rng, ox, oy)
        if item is None:
            continue
        item.update(id=f'{ctx.biome.id}_{len(placed)}', biome=ctx.biome.id)
        placed.append(item)
        centers.append(center)
        own.append(box)
    return placed


def shift(d, item, offset):
    out = shift_default(item, offset)
    for key in ('treasure', 'vault'):
        r = item[key]
        out[key] = (r[0], r[1] + offset, r[2], r[3] + offset)
    out['shaft'] = [item['shaft'][0], item['shaft'][1] + offset]
    out['chests'] = [[x, y + offset] for x, y in item['chests']]
    out['entrances'] = [[x, y + offset] for x, y in item['entrances']]
    return out


def spawn_tile(d, world, liquids, item):
    # SPAWN_IN_STRUCTURE=pyramid: just outside one of its entrances
    for x, y in item['entrances']:
        if world.get(x, y) == world.EMPTY:
            return (x, y)
    return None


# runtime: the curse and the treasure room's guards. Only the host runs it (GameScene.update_structure_scripts);
# saved per pyramid
def runtime(scene, d):
    store = scene.__dict__.setdefault('structure_runtime', {})
    r = store.get(d.id)
    if r is None or r.world is not scene.world:
        saved = (getattr(scene, 'structure_saves', None) or {}).get(d.id) or {}
        r = store[d.id] = Runtime(scene, d, saved)
    elif r.version != getattr(scene.world, 'structures_version', 0):
        r.sync()
    return r


class Runtime:
    def __init__(self, scene, d, saved):
        self.world = scene.world
        self.curses = Curses(scene, d, saved)
        self.guards = Guards(scene, d, saved)
        self.residents = Residents(scene, d, saved)
        self.version = getattr(scene.world, 'structures_version', 0)

    def sync(self):
        # the pyramids of a biome generated later (src/world/biomes.py) join the ones there were
        self.curses.sync()
        self.guards.sync()
        self.residents.sync()
        self.version = getattr(self.world, 'structures_version', 0)

    def update(self, dt):
        self.curses.update(dt)
        self.guards.update(dt)
        self.residents.update(dt)

    def to_save(self):
        out = self.curses.to_save()
        for part in (self.guards, self.residents):
            dead = part.to_save()
            if dead:
                out[part.key] = dead
        return out


def pick_kind(rng, kinds):
    # a list: any of them; a dict: by weight
    if isinstance(kinds, dict):
        return rng.choices(list(kinds), weights=list(kinds.values()))[0]
    return rng.choice(kinds)


class Guards:
    # `guards.count` mummies (any of `guards.kinds`, both picked from the seed) wait buried in the treasure room's
    # floor. They come in when a player gets within `activate_radius` tiles (out of sight) and go away while
    # resting (still buried, or not after anyone) past `deactivate_radius`; the ones killed stay dead (saved).
    # They're `kept`: the cave doesn't despawn them nor count them in its caps
    key, area = 'guards', 'treasure'     # area: the box whose middle a player gets close to

    def __init__(self, scene, d, saved):
        self.scene, self.world, self.cfg, self.d = scene, scene.world, d.get(self.key), d
        self.timer = 0.0
        self.dead = saved.get(self.key) or {}
        self.rooms = []
        self.sync()

    def sync(self):
        have = {room['id'] for room in self.rooms}
        for item in self.world.structures.get(self.d.id, ()) if self.cfg else ():
            if item['id'] in have:
                continue
            rng = random.Random(f"{self.world.seed}:{item['id']}:{self.key}")
            n = rng.randint(*self.cfg['count'])
            gone = set(self.dead.get(item['id'], ()))
            slots = [dict(index=i, kind=pick_kind(rng, self.cfg['kinds']), alive=i not in gone, entity=None)
                     for i in range(n)]
            self.rooms.append(dict(id=item['id'], item=item, treasure=tuple(item['treasure']),
                                   outer=tuple(item['outer']), slots=slots, active=False))

    def spots(self, room, n):
        # the treasure room's floor: free tiles with something solid below, spread out between the guards
        world = self.world
        x0, y0, x1, y1 = room['treasure']
        out = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
               if not world.is_solid(x, y) and world.is_solid(x, y + 1)]
        out = out or [((x0 + x1) // 2, y1)]
        return [out[(k * len(out)) // max(1, n)] for k in range(n)]

    def spawn(self, room):
        room['active'] = True
        alive = [s for s in room['slots'] if s['alive'] and s['entity'] is None and s['kind'] in content.entities]
        spots = self.spots(room, len(alive))
        t = config.TILE
        for s, (tx, ty) in zip(alive, spots):
            d = content.entities[s['kind']]
            w, h = d.size
            x, _ = self.world.tile_center(tx, ty)
            e = self.scene.add(content.entities.create(s['kind'], x - w / 2, ty * t + t - h - d.get('corner_radius', 0),
                                                       world=self.world))
            self.world.track(e, d.get('track_radius'))
            e.kept, e.aware, e.windup = True, False, None
            s['entity'] = e

    def despawn(self, room):
        room['active'] = False
        for s in room['slots']:
            e = s['entity']
            if e is not None and not e.destroyed:
                e.destroy()
            s['entity'] = None

    def update(self, dt):
        self.timer -= dt
        if self.timer > 0 or not self.rooms:
            return
        self.timer = self.cfg['check_interval']
        players = self.scene.all_players(alive_only=True)
        for room in self.rooms:
            for s in room['slots']:
                e = s['entity']
                if e is not None and (e.dead or e.dying is not None):
                    s['alive'], s['entity'] = False, None
                elif e is not None and e.destroyed:
                    s['entity'] = None
            x0, y0, x1, y1 = room[self.area]
            cx, cy = self.world.tile_center((x0 + x1) // 2, (y0 + y1) // 2)
            near = min((math.hypot(p.center_x - cx, p.center_y - cy) for p in players), default=math.inf) / config.TILE
            if not room['active']:
                if near <= self.cfg['activate_radius'] and self.world.row_loaded(y0):    # its biome is there
                    self.spawn(room)
            elif near > self.cfg['deactivate_radius'] and all(
                    getattr(s['entity'], 'dormant', None) == 'buried' or not getattr(s['entity'], 'aware', False)
                    for s in room['slots'] if s['entity'] is not None):
                self.despawn(room)

    def to_save(self):
        out = {k: v for k, v in self.dead.items()}     # a pyramid of a biome not generated this time keeps them
        for room in self.rooms:
            dead = [s['index'] for s in room['slots'] if not s['alive']]
            out.pop(room['id'], None)
            if dead:
                out[room['id']] = dead
        return out


class Residents(Guards):
    # `residents`: the corridors' own creatures, there before anyone comes in (the cave's spawning never puts
    # anything on screen, and a pyramid you walk into would look empty). Same as the guards, but spread over the
    # pyramid's corridors (`spawn_rects`, not the treasure room), at least `spacing` tiles apart
    key, area = 'residents', 'outer'

    def spots(self, room, n):
        world, item = self.world, room['item']
        vx0, vy0, vx1, vy1 = item['vault']
        free = lambda x, y: not world.is_solid(x, y) and world.block_at(x, y) is None
        out = [(x, y) for x0, y0, x1, y1 in item.get('spawn_rects') or () for y in range(y0, y1 + 1)
               for x in range(x0, x1 + 1)
               if not (vx0 <= x <= vx1 and vy0 <= y <= vy1) and free(x, y) and free(x, y - 1)
               and world.is_solid(x, y + 1)]
        rng = random.Random(f"{world.seed}:{item['id']}:{self.key}:spots")
        rng.shuffle(out)
        gap, picked = self.cfg['spacing'], []
        for x, y in out:
            if len(picked) == n:
                break
            if all(abs(x - px) + abs(y - py) >= gap for px, py in picked):
                picked.append((x, y))
        return picked


class Curses:
    def __init__(self, scene, d, saved):
        self.scene, self.world, self.d = scene, scene.world, d
        self.cfg = d.curse
        self.items = list(self.world.structures.get(d.id, ()))
        self.cursed = set(saved.get('cursed', ()))     # ids: a pyramid not generated this time keeps its curse
        self.timer = 0.0
        self.rings = {}

    def sync(self):
        have = {item['id'] for item in self.items}
        self.items += [item for item in self.world.structures.get(self.d.id, ()) if item['id'] not in have]

    def ring(self, item):
        # the treasure room's brick: every tile of its shell (the shaft isn't)
        r = self.rings.get(item['id'])
        if r is None:
            vx0, vy0, vx1, vy1 = item['vault']
            tx0, ty0, tx1, ty1 = item['treasure']
            sx, sy = item['shaft']
            r = [(x, y) for y in range(vy0, vy1 + 1) for x in range(vx0, vx1 + 1)
                 if not (tx0 <= x <= tx1 and ty0 <= y <= ty1) and not (x == sx and y >= sy)]
            self.rings[item['id']] = r
        return r

    def update(self, dt):
        self.timer -= dt
        if self.timer > 0:
            return
        self.timer = self.cfg['check_interval']
        players = self.scene.all_players(alive_only=True)
        far = self.cfg['active_radius'] * config.TILE
        brick = content.blocks[self.d.blocks['brick']].num
        for item in self.items:
            if item['id'] in self.cursed or not self.world.row_loaded(item['shaft'][1]):   # filler isn't brick
                continue
            cx, cy = self.world.tile_center(*item['shaft'])
            if not any(math.hypot(p.center_x - cx, p.center_y - cy) <= far for p in players):
                continue
            if any(self.world.get(x, y) != brick for x, y in self.ring(item)):
                self.curse(item, players)

    def curse(self, item, players):
        self.cursed.add(item['id'])
        scene, cfg, world = self.scene, self.cfg, self.world
        chest = content.blocks[self.d.blocks['chest']].num
        for x, y in item['chests']:
            if world.get(x, y) != chest:
                continue
            cx, cy = world.tile_center(x, y)
            scene.play_particles(cfg['particles'], cx, cy)
            for _ in range(random.randint(*cfg['per_chest'])):
                scene.spawn_entity(cfg['ghost'], (x, y), cfg['delay'], cfg['particles'])
        cx, cy = world.tile_center(*item['shaft'])
        scene.play_near(cfg['sound'], cx, cy)
        scene.notice_near(cfg['notice'], cx, cy, cfg['notice_radius'])

    def to_save(self):
        return {'cursed': sorted(self.cursed)}


def on_tick(d, scene, dt):
    runtime(scene, d).update(dt)


def on_save(d, scene):
    return runtime(scene, d).to_save()
