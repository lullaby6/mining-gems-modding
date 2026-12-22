import math
import numpy as np
from src import content
from src.world.structure import AIR, ensure_backwall, shift_default, spaced, target_count


def rint(rng, pair):
    return int(rng.integers(pair[0], pair[1] + 1))


def plan(G, ctx, rng, area):
    # a closed cave the goblins made their own: their low entrance tunnel on one end, the treasure room dug into
    # the rock on the other (the far end), their tower in the middle
    h = ctx.shape[0]
    C, E, T = G['cave'], G['entrance'], G['treasure']
    length, height = rint(rng, C['length']), rint(rng, C['height'])
    ent_len, shell = rint(rng, E['length']), T['shell']
    tw, th = rint(rng, T['width']), rint(rng, T['height'])
    side = 1 if rng.random() < 0.5 else -1               # where the entrance is (-1: left end)
    span = ent_len + length + 2 * shell + tw
    x0 = int(rng.integers(area[0], max(area[0] + 1, area[1] - span)))
    fy_min = ctx.min_row(x0, x0 + span, G['min_depth']) + height + C['floor_bumps'] + 3
    fy_max = h - G['floor_margin'] - shell - 2
    if fy_max <= fy_min:
        return None
    fy = int(rng.integers(fy_min, fy_max + 1))
    if side < 0:
        ent = (x0, x0 + ent_len - 1)
        cave = (ent[1] + 1, ent[1] + length)
        shell_x = (cave[1] + 1, cave[1] + 2 * shell + tw)
        room = (cave[1] + 1 + shell, cave[1] + shell + tw)
    else:
        shell_x = (x0, x0 + 2 * shell + tw - 1)
        room = (x0 + shell, x0 + shell + tw - 1)
        cave = (shell_x[1] + 1, shell_x[1] + length)
        ent = (cave[1] + 1, cave[1] + ent_len)
    return dict(side=side, fy=fy, height=height, ent=ent, cave=cave, shell_x=shell_x, room=room, tw=tw, th=th)


def boxes(G, p):
    fy, shell = p['fy'], G['treasure']['shell']
    top = fy - p['height'] - G['cave']['floor_bumps'] - G['cave']['wobble'] - 2
    cave = (p['cave'][0] - 1, top, p['cave'][1] + 1, fy + 2)
    ent = (p['ent'][0], fy - G['entrance']['height'] - 1, p['ent'][1], fy + 2)
    room = (p['shell_x'][0], fy - p['th'] - shell, p['shell_x'][1], fy + shell)
    return [cave, ent, room]


def walk(rng, n, lo, hi, change):
    # a random walk between lo and hi that only moves now and then: the floor bumps and the ceiling wobble
    v, out = 0, []
    for _ in range(n):
        if rng.random() < change:
            v = min(hi, max(lo, v + (1 if rng.random() < 0.5 else -1)))
        out.append(v)
    return out


def profile(G, p, rng, tower):
    # per column of the cave: how much the floor rises (0 or more) and how many tiles of air stand over it. The
    # ceiling is a dome, low at both ends; flat floor and enough room at the tower and by both ends
    C, (cx0, cx1) = G['cave'], p['cave']
    n = cx1 - cx0 + 1
    bumps = walk(rng, n, 0, C['floor_bumps'], C['change'])
    wobble = walk(rng, n, -C['wobble'], C['wobble'], C['change'])
    tx, t_h = tower
    floor, air = {}, {}
    for i in range(n):
        x = cx0 + i
        t = (i + 0.5) / n
        dome = math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2))
        f = bumps[i]
        if abs(x - tx) <= 3 or i < C['flat_ends'] or i >= n - C['flat_ends']:
            f = 0
        a = max(C['end_height'], round(C['end_height'] + (p['height'] - C['end_height']) * dome) + wobble[i])
        if abs(x - tx) <= 2:
            a = max(a, t_h + 3)
        floor[x], air[x] = f, a
    return floor, air


def carve(G, ctx, p, rng):
    fg, bg, base = ctx.fg, ctx.bg, ctx.base
    B = G['blocks']
    blocks = content.blocks
    wood, brick, ladder = blocks[B['wood']], blocks[B['brick']], blocks[B['ladder']]
    chest_num, torch_num = blocks[B['chest']].num, blocks[B['torch']].num
    cave_wall = base.wall_num or 0
    fy, side = p['fy'], p['side']
    cx0, cx1 = p['cave']
    rects = boxes(G, p)
    x_lo, y_lo = min(r[0] for r in rects), min(r[1] for r in rects)
    x_hi, y_hi = max(r[2] for r in rects), max(r[3] for r in rects)
    ensure_backwall(bg, x_lo, y_lo, x_hi, y_hi, cave_wall)
    own = np.zeros(fg.shape, dtype=bool)          # every tile that is theirs: carved or built
    taken = set()

    # 1. The cave itself: natural rock all around, an uneven floor and a low dome of a ceiling
    TW = G['tower']
    t_h = rint(rng, TW['height'])
    lo, hi = cx0 + TW['margin'], cx1 - TW['margin']
    tx = int(rng.integers(lo, hi + 1)) if hi >= lo else (cx0 + cx1) // 2
    floor, air = profile(G, p, rng, (tx, t_h))
    stand = {}
    for x in range(cx0, cx1 + 1):
        s = fy - floor[x]
        fg[s - air[x] + 1:s + 1, x] = AIR
        own[s - air[x] + 1:s + 1, x] = True
        stand[x] = s

    # 2. The entrance: a low tunnel (goblins are short) framed with wooden beams and posts, like the mineshafts
    E = G['entrance']
    ex0, ex1 = p['ent']
    top = fy - E['height']
    fg[top + 1:fy + 1, ex0:ex1 + 1] = AIR
    own[top:fy + 1, ex0:ex1 + 1] = True
    for x in range(ex0, ex1 + 1, E['arch_spacing']):
        fg[top, x] = wood.num
        if wood.wall_num:
            bg[top + 1:fy + 1, x] = wood.wall_num
    mouth = ex1 if side < 0 else ex0
    fg[top, mouth] = wood.num
    if wood.wall_num:
        bg[top + 1:fy + 1, mouth] = wood.wall_num
    outer_x = ex0 if side < 0 else ex1

    # 3. Their tower in the middle: brick legs, a ladder up the middle and an open wooden lookout on top (nothing
    # in front of the archer up there: it sees and shoots over the edge)
    tt = fy - t_h
    fg[tt, tx - 2:tx + 3] = wood.num
    fg[tt + 1:fy, tx - 1] = brick.num
    fg[tt + 1:fy, tx + 1] = brick.num
    fg[tt:fy + 1, tx] = ladder.num
    own[tt - 1:fy + 1, tx - 2:tx + 3] = True
    if wood.wall_num:
        bg[tt + 1:fy + 1, tx] = wood.wall_num
    for y in range(tt - 1, fy + 1):
        for x in range(tx - 2, tx + 3):
            taken.add((x, y))
    tower_spot = (tx + 1, tt - 1)

    # Wooden props every few columns, like the mineshafts: a post in the back from floor to ceiling and a beam set
    # into the ceiling, so the place doesn't cave in
    PL = G['pillars']
    x = cx0 + PL['end_gap'] + rint(rng, PL['spacing']) // 2
    while x <= cx1 - PL['end_gap']:
        if abs(x - tx) > 3:
            ceil = stand[x] - air[x]
            if wood.wall_num:
                bg[ceil + 1:stand[x] + 1, x] = wood.wall_num
            half = PL['beam_width'] // 2
            for bx in range(max(cx0, x - half), min(cx1, x + half) + 1):
                by = stand[bx] - air[bx]
                fg[by, bx] = wood.num
                own[by, bx] = True
        x += rint(rng, PL['spacing'])

    # 4. The treasure room at the far end, dug into the rock and walled in by `shell` rows of brick, with one
    # low doorway to the cave that they guard
    T = G['treasure']
    shell, th = T['shell'], p['th']
    sx0, sx1 = p['shell_x']
    rx0, rx1 = p['room']
    fg[fy - th - shell + 1:fy + shell + 1, sx0:sx1 + 1] = brick.num
    own[fy - th - shell + 1:fy + shell + 1, sx0:sx1 + 1] = True
    fg[fy - th + 1:fy + 1, rx0:rx1 + 1] = AIR
    door_x = (sx1 - shell + 1, sx1) if side > 0 else (sx0, sx0 + shell - 1)
    fg[fy - T['door_height'] + 1:fy + 1, door_x[0]:door_x[1] + 1] = AIR
    # chests from the wall across from the door, a torch by the door
    far = list(range(rx1, rx0 - 1, -1)) if side < 0 else list(range(rx0, rx1 + 1))
    n_chests = min(rint(rng, T['chests']), len(far) - 1)
    chests = [(x, fy) for x in far[:n_chests]]
    for x, y in chests:
        fg[y, x] = chest_num
    for x in far[n_chests:][-G['decor']['treasure_torches']:]:
        fg[fy, x] = torch_num
    door = ((door_x[0] + door_x[1]) // 2, fy)

    # The rock around it: only a thin, uneven skin where their cave meets open space, so it closes on the caves
    # around it without cutting a box out of them. Then the tunnel out to the nearest cave
    seal(G, ctx, own, rng, (x_lo, y_lo, x_hi, y_hi))
    dig_out(G, ctx, outer_x, fy, side)

    # Glowing lichen, mostly on the ceiling, so the cave isn't a dark hole even far from the torches
    L = G['lichen']
    lichen_num = blocks[L['block']].num
    for x in range(cx0, cx1 + 1):
        y = stand[x] - air[x] + 1
        if abs(x - tx) > 2 and fg[y, x] == AIR and rng.random() < L['ceiling']:
            fg[y, x] = lichen_num
    for x, step in ((cx0, 1), (cx1, -1)):
        for y in range(stand[x] - air[x] + 2, stand[x]):
            if fg[y, x] == AIR and fg[y, x - step] != AIR and rng.random() < L['walls']:
                fg[y, x] = lichen_num

    # 5. Their things on the floor: torches, pots and rocks (no cobwebs: the goblins keep it tidy)
    D = G['decor']
    keep = set(range(cx1 - 1, cx1 + 1) if side < 0 else range(cx0, cx0 + 2))      # by the treasure door
    keep |= set(range(cx0, cx0 + 2) if side < 0 else range(cx1 - 1, cx1 + 1))     # by the entrance
    spots = [x for x in range(cx0, cx1 + 1) if (x, stand[x]) not in taken and x not in keep]
    rng.shuffle(spots)
    for _ in range(rint(rng, D['torches'])):
        if spots:
            x = spots.pop()
            fg[stand[x], x] = torch_num
    for block_id, pair in D['floor'].items():
        num = blocks[block_id].num
        for _ in range(rint(rng, pair)):
            if spots:
                x = spots.pop()
                fg[stand[x], x] = num

    # 6. Who lives here, and where each one waits: guards by the treasure door, the miner a bit behind them,
    # an archer up the tower
    goblins = roster(G, rng)
    guard_x = cx1 - 1 if side < 0 else cx0 + 1
    miner_x = cx1 - 4 if side < 0 else cx0 + 4
    order = sorted(spots, key=lambda x: abs(x - guard_x))
    homes, on_tower = [], False
    for kind, role in goblins:
        if role == 'archer' and not on_tower:
            homes.append([kind, list(tower_spot)])
            on_tower = True
        elif role == 'miner':
            homes.append([kind, [miner_x, stand[miner_x]]])
        else:
            x = order.pop(0) if order else guard_x
            homes.append([kind, [x, stand[x]]])
    for _, (x, y) in homes:
        if (x, y) != tower_spot:
            fg[y, x] = AIR

    center = ((cx0 + cx1) // 2, stand[(cx0 + cx1) // 2])
    return dict(rects=rects, outer=(x_lo, y_lo, x_hi, y_hi), interior=(cx0, fy - p['height'], cx1, fy),
                chests=[list(c) for c in chests], door=list(door), home=list(center), entrance=[outer_x, fy],
                goblins=homes, treasure=(rx0, fy - th + 1, rx1, fy), tower=list(tower_spot),
                vault=(sx0, fy - th - shell + 1, sx1, fy + shell))


def seal(G, ctx, own, rng, box):
    # `shell.min` rows of rock around everything that is theirs (where it's open: solid rock and ores stay as they
    # are), and a ragged extra row on top with `shell.extra` odds
    S = G['shell']
    fg, h, w = ctx.fg, ctx.fg.shape[0], ctx.fg.shape[1]
    pad = S['min'] + 2
    x0, y0 = max(0, box[0] - pad), max(0, box[1] - pad)
    x1, y1 = min(w - 1, box[2] + pad), min(h - 1, box[3] + pad)
    cur = own[y0:y1 + 1, x0:x1 + 1].copy()
    mine = cur.copy()
    rock = np.zeros_like(cur)
    for d in range(1, S['min'] + 2):
        grow = cur.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            ys, yd = (slice(dy, None), slice(None, -dy)) if dy > 0 else (slice(None, dy), slice(-dy, None)) \
                if dy < 0 else (slice(None), slice(None))
            xs, xd = (slice(dx, None), slice(None, -dx)) if dx > 0 else (slice(None, dx), slice(-dx, None)) \
                if dx < 0 else (slice(None), slice(None))
            grow[ys, xs] |= cur[yd, xd]
        ring = grow & ~cur
        if d > S['min']:
            ring &= rng.random(ring.shape) < S['extra']
        rock |= ring
        cur = grow
    solid = np.zeros(256, dtype=bool)
    for b in content.blocks:
        solid[b.num] = bool(b.get('solid'))
    sub = fg[y0:y1 + 1, x0:x1 + 1]
    sub[rock & ~solid[sub]] = ctx.base.num
    wet = rock | mine
    ctx.liquid[y0:y1 + 1, x0:x1 + 1][wet] = 0
    ctx.liquid_kind[y0:y1 + 1, x0:x1 + 1][wet] = 0


def roster(G, rng):
    # at least one miner, one archer and one melee goblin; up to `total`. Miners are usually one, at most two
    R = G['goblins']
    total = rint(rng, R['total'])
    counts = list(range(R['miners']['count'][0], R['miners']['count'][1] + 1))
    w = R['miners']['weights']
    miners = counts[int(rng.choice(len(counts), p=[x / sum(w) for x in w]))]
    out = [(R['miner'], 'miner')] * miners + [(R['archer'], 'archer'), (melee(R, rng), 'melee')]
    ew = R['extra_weights']
    roles = list(ew)
    probs = [ew[r] / sum(ew.values()) for r in roles]
    while len(out) < total:
        role = roles[int(rng.choice(len(roles), p=probs))]
        out.append((R['archer'], 'archer') if role == 'archer' else (melee(R, rng), 'melee'))
    return out


def melee(R, rng):
    return R['melee'][int(rng.integers(len(R['melee'])))]


def dig_out(G, ctx, x, fy, side):
    # from the outer end of the entrance, a tunnel as low as it to the nearest cave, if there's one close enough
    E = G['entrance']
    fg, bg, kind, base = ctx.fg, ctx.bg, ctx.liquid_kind, ctx.base
    w = fg.shape[1]
    rows = range(fy - E['height'] + 1, fy + 1)
    cells = []
    for k in range(1, E['max_tunnel'] + 1):
        cx = x + side * k
        if not (1 <= cx < w - 1) or any(kind[y, cx] != 0 or int(bg[y, cx]) in ctx.forbidden_walls
                                        for y in range(fy - 1, fy + 1)):
            return False
        if fg[fy, cx] == AIR and fg[fy - 1, cx] == AIR:
            for tx, ty in cells:
                fg[ty, tx] = AIR
                if base.wall_num and bg[ty, tx] == 0:
                    bg[ty, tx] = base.wall_num
            return True
        cells += [(cx, y) for y in rows]
    return False


def place(d, ctx, rng, count=None):
    G = d.data
    area = ctx.area(G['margin_x'])
    target = target_count(d, ctx.biome, rng, count)
    placed, centers, own = [], [], []
    for _ in range(G['tries']):
        if len(placed) >= target:
            break
        p = plan(G, ctx, rng, area)
        if p is None:
            continue
        rects = boxes(G, p)
        x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
        x1, y1 = max(r[2] for r in rects), max(r[3] for r in rects)
        center = ((x0 + x1) // 2, (y0 + y1) // 2)
        if not spaced(center, centers, G['spacing']):
            continue
        if not ctx.box_clear(x0 - 1, y0 - 1, x1 + 1, y1 + 1, G['margin_x'], G['floor_margin'], G['min_depth'],
                             avoid_pad=G.get('avoid_pad', 8), wall_pad=G.get('wall_pad', 2),
                             extra_boxes=own, extra_pad=G.get('avoid_pad', 8)):
            continue
        item = carve(G, ctx, p, rng)
        item.update(id=f'{ctx.biome.id}_{len(placed)}', biome=ctx.biome.id)
        placed.append(item)
        centers.append(center)
        own.append(item['outer'])
    return placed


def shift(d, item, offset):
    out = shift_default(item, offset)
    for key in ('door', 'home', 'entrance', 'tower'):
        if key in item:
            out[key] = [item[key][0], item[key][1] + offset]
    if 'vault' in item:
        v = item['vault']
        out['vault'] = (v[0], v[1] + offset, v[2], v[3] + offset)
    out['chests'] = [[x, y + offset] for x, y in item['chests']]
    out['goblins'] = [[kind, [x, y + offset]] for kind, (x, y) in item['goblins']]
    t = item['treasure']
    out['treasure'] = (t[0], t[1] + offset, t[2], t[3] + offset)
    return out


def spawn_tile(d, world, liquids, item):
    # SPAWN_IN_STRUCTURE=goblin_settlement: at the outer end of the entrance, outside their sight
    x, y = item['entrance']
    return (x, y) if world.get(x, y) == world.EMPTY else None


# runtime: one hive of goblins per settlement (src/entities/goblin.py)
def on_tick(d, scene, dt):
    from src.entities.goblin import hives
    hives(scene, d).update(dt)


def on_save(d, scene):
    from src.entities.goblin import hives
    return hives(scene, d).to_save()
