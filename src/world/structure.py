import numpy as np
from src import config, content

AIR = 0


def rects_overlap(a, b, pad=0):
    return (a[0] - pad <= b[2] and b[0] - pad <= a[2]
            and a[1] - pad <= b[3] and b[1] - pad <= a[3])


def rect_center(rect):
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def spaced(center, centers, min_dist):
    x, y = center
    d2 = min_dist * min_dist
    return all((x - cx) ** 2 + (y - cy) ** 2 >= d2 for cx, cy in centers)


def solid_at(fg, x, y):
    block = content.blocks.by_num.get(int(fg[y, x]))
    return bool(block is not None and block.get('solid'))


def ensure_backwall(bg, x0, y0, x1, y1, wall_num):
    if not wall_num:
        return
    h, w = bg.shape
    y0, y1 = max(0, y0), min(h - 1, y1)
    x0, x1 = max(0, x0), min(w - 1, x1)
    if x0 <= x1 and y0 <= y1:
        sub = bg[y0:y1 + 1, x0:x1 + 1]
        sub[sub == 0] = wall_num


def clear_liquid(liquid, liquid_kind, x0, y0, x1, y1):
    h, w = liquid.shape
    y0, y1 = max(0, y0), min(h - 1, y1)
    x0, x1 = max(0, x0), min(w - 1, x1)
    if x0 <= x1 and y0 <= y1:
        liquid[y0:y1 + 1, x0:x1 + 1] = 0
        liquid_kind[y0:y1 + 1, x0:x1 + 1] = 0


def item_boxes(item):
    if item.get('rects'):
        return item['rects']
    if 'outer' in item:
        return (item['outer'],)
    return ()


def shift_rect(rect, offset):
    return (rect[0], rect[1] + offset, rect[2], rect[3] + offset)


def shift_default(item, offset):
    out = dict(item)
    for key in ('outer', 'interior'):
        if key in out and out[key] is not None:
            out[key] = shift_rect(out[key], offset)
    for key in ('rects', 'spawn_rects'):
        if key in out:
            out[key] = [shift_rect(r, offset) for r in out[key]]
    for key in ('doors', 'gate'):
        if key in out:
            out[key] = [(x, y + offset) for x, y in out[key]]
    for key in ('chest', 'spawn'):
        if key in out and out[key] is not None:
            out[key] = (out[key][0], out[key][1] + offset)
    if 'platforms' in out:
        out['platforms'] = [(px0, px1, py + offset) for px0, px1, py in out['platforms']]
    return out


def shift_item(struct_def, item, offset):
    fn = struct_def.hook('shift') if struct_def is not None else None
    return fn(struct_def, item, offset) if fn else shift_default(item, offset)


def shift_all(placed, offset):
    return {
        sid: [shift_item(content.structures.get(sid), item, offset) for item in items]
        for sid, items in placed.items()
    }


def merge_placed(total, shifted):
    for sid, items in shifted.items():
        total.setdefault(sid, []).extend(items)
    return total


def protected_walls():
    walls = set()
    arena_blk = content.blocks.get(config.ARENA['block'])
    if arena_blk is not None and arena_blk.wall_num:
        walls.add(arena_blk.wall_num)
    for d in content.structures:
        for bid in d.get('protect_walls', ()):
            blk = content.blocks.get(bid)
            if blk is not None and blk.wall_num:
                walls.add(blk.wall_num)
    return walls


def biome_count(d, biome):
    counts = biome.get('structures') or {}
    if d.id in counts:
        return counts[d.id]
    key = d.get('biome_key')
    if key and biome.get(key) is not None:
        return biome.get(key)
    return d.get('count', [0, 0])


def target_count(d, biome, rng, count=None):
    c = biome_count(d, biome) if count is None else count
    if isinstance(c, int):
        return max(0, c)
    if not c or c[1] <= 0:
        return 0
    return int(rng.integers(c[0], c[1] + 1))


def structure_rng(d, ctx):
    salt = d.get('rng_salt')
    if salt is not None:
        return np.random.default_rng([ctx.seed, ctx.biome_index, int(salt)])
    return ctx.rng


class StructureContext:
    """Shared per-biome generation context passed to every structure script (`data/structures/*.json`)."""

    def __init__(self, fg, bg, liquid, liquid_kind, surface, base, biome, biome_index, seed, rng, first=False, arena=None):
        self.fg = fg
        self.bg = bg
        self.liquid = liquid
        self.liquid_kind = liquid_kind
        self.surface = surface
        self.local_surface = surface if first else np.zeros(fg.shape[1], int)
        self.base = base
        self.biome = biome
        self.biome_index = biome_index
        self.seed = seed
        self.rng = rng
        self.first = first
        self.arena = None
        self.placed = {}
        self.avoid_boxes = []           # (box, pad) pairs from arena + previously placed structures
        self.forbidden_walls = protected_walls()
        if arena is not None:
            self.set_arena(arena)

    @property
    def shape(self):
        return self.fg.shape

    def set_arena(self, arena):
        self.arena = arena
        if arena is not None:
            self.avoid_boxes.append((arena['outer'], None))

    def area(self, margin_x):
        return margin_x, self.fg.shape[1] - margin_x

    def min_row(self, x0, x1, min_depth):
        if not self.first:
            return min_depth
        return int(self.surface[x0:x1 + 1].max()) + min_depth

    def in_bounds(self, x0, y0, x1, y1, margin_x, bottom_margin, min_depth, top_margin=2):
        h, w = self.fg.shape
        if x0 < margin_x or x1 >= w - margin_x or y0 < top_margin or y1 >= h - bottom_margin:
            return False
        return y0 >= self.min_row(x0, x1, min_depth)

    def walls_clear(self, x0, y0, x1, y1, pad=0, forbidden=None):
        walls = self.forbidden_walls if forbidden is None else forbidden
        if not walls:
            return True
        h, w = self.bg.shape
        sub = self.bg[max(0, y0 - pad):min(h, y1 + pad + 1), max(0, x0 - pad):min(w, x1 + pad + 1)]
        return not any((sub == num).any() for num in walls if num)

    def box_clear(self, x0, y0, x1, y1, margin_x, bottom_margin, min_depth,
                  avoid_pad=8, arena_pad=None, wall_pad=2, extra_boxes=(), extra_pad=3,
                  forbidden=None, top_margin=2):
        if not self.in_bounds(x0, y0, x1, y1, margin_x, bottom_margin, min_depth, top_margin=top_margin):
            return False
        box = (x0, y0, x1, y1)
        if arena_pad is not None and self.arena is not None and rects_overlap(box, self.arena['outer'], pad=arena_pad):
            return False
        for ab, other_pad in self.avoid_boxes:
            pad = avoid_pad if other_pad is None else other_pad
            if rects_overlap(box, ab, pad=pad):
                return False
        if any(rects_overlap(box, eb, pad=extra_pad) for eb in extra_boxes):
            return False
        return self.walls_clear(x0, y0, x1, y1, pad=wall_pad, forbidden=forbidden)

    def register(self, d, items):
        items = list(items or ())
        self.placed[d.id] = items
        if d.get('avoid', True):
            pad = d.get('avoid_pad')
            for item in items:
                for box in item_boxes(item):
                    self.avoid_boxes.append((box, pad))
        for bid in d.get('protect_walls', ()):
            blk = content.blocks.get(bid)
            if blk is not None and blk.wall_num:
                self.forbidden_walls.add(blk.wall_num)
        return items


def place_structures(ctx, stage=None):
    """Run every registered structure script matching `stage` in `order`, recording placed instances on `ctx`."""
    for d in content.structure_list():
        if stage is not None and d.get('stage', 'after_arena') != stage:
            continue
        if d.get('biomes') and ctx.biome.id not in d.biomes:
            ctx.placed.setdefault(d.id, [])
            continue
        count = biome_count(d, ctx.biome)
        if count == 0 or (isinstance(count, (list, tuple)) and (not count or count[1] <= 0)):
            ctx.placed.setdefault(d.id, [])
            continue
        rng = structure_rng(d, ctx)
        items = d.call('place', ctx, rng, count) or []
        ctx.register(d, items)
    return ctx.placed


def standable_in_rect(world, liquids, x0, y0, x1, y1):
    for ty in range(max(1, y1), max(0, y0) - 1, -1):
        mid = (x0 + x1) // 2
        order = sorted(range(max(1, x0), min(world.cols - 1, x1 + 1)), key=lambda x: abs(x - mid))
        for tx in order:
            if (world.get(tx, ty) == world.EMPTY and world.get(tx, ty - 1) == world.EMPTY
                    and world.is_solid(tx, ty + 1) and liquids.get(tx, ty)[1] == 0):
                return tx, ty
    return None


def find_spawn_tile(world, liquids, kind, biome):
    d = content.structures.get(kind)
    items = world.structures.get(kind, ())
    if not items:
        return None
    _, top, bottom = next(e for e in world.biomes if e[0] is biome)
    in_biome = [it for it in items if it.get('biome') == biome.id
                or ('outer' in it and top <= it['outer'][1] <= bottom)]
    ordered = in_biome + [it for it in items if it not in in_biome]
    fn = d.hook('spawn_tile') if d is not None else None
    for item in ordered:
        if fn is not None:
            spot = fn(d, world, liquids, item)
            if spot is not None:
                return spot
        for box in ([item['interior']] if 'interior' in item else item_boxes(item)):
            spot = standable_in_rect(world, liquids, *box)
            if spot is not None:
                return spot
    return None
