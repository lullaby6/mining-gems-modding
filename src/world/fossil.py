"""Dinosaur fossils: skeletons of bone blocks buried in the rock of each biome (data/structures/fossil.json).
Each design is drawn facing right (`#` bone, `H` head, `.` nothing) and is mirrored to face left. Some bones
carry ore (`ores`: `chance` rolls once and puts `count` of them, `each` rolls for every bone left)."""
import numpy as np
from src import content
from src.world.structure import spaced, target_count


def cells(rows, left):
    width = max(len(r) for r in rows)
    out = [((width - 1 - x) if left else x, y, ch)
           for y, row in enumerate(rows) for x, ch in enumerate(row) if ch != '.']
    return out, width, len(rows)


def host_mask(ctx):
    # only the biome's own rock and the ores that grow in it are dug out for a fossil
    host = np.zeros(256, bool)
    host[ctx.base.num] = True
    for b in content.blocks:
        veins = b.get('veins')
        if veins and ctx.base.id in veins.get('replace', ()):
            host[b.num] = True
    return host


def place(d, ctx, rng, count=None):
    M = d.data
    target = target_count(d, ctx.biome, rng, count)
    fg, lk = ctx.fg, ctx.liquid_kind
    h, w = fg.shape
    host = host_mask(ctx)
    blocks = {k: content.blocks[v].num for k, v in M['blocks'].items()}
    # the skull is drawn over the rock of the biome, like an ore (heads: base block -> [facing right, left])
    heads = M['heads'].get(ctx.base.id) or next(iter(M['heads'].values()))
    head_right, head_left = (content.blocks[h].num for h in heads)
    placed, centers = [], []
    for _ in range(M['tries']):
        if len(placed) >= target:
            break
        design = int(rng.integers(len(M['designs'])))
        left = bool(rng.integers(2))
        shape, cw, ch = cells(M['designs'][design], left)
        if w - M['margin_x'] - cw <= M['margin_x'] or h - M['bottom_margin'] - ch <= 0:
            continue
        x0 = int(rng.integers(M['margin_x'], w - M['margin_x'] - cw))
        y0 = int(rng.integers(0, h - M['bottom_margin'] - ch))
        x1, y1 = x0 + cw - 1, y0 + ch - 1
        if not ctx.box_clear(x0, y0, x1, y1, M['margin_x'], M['bottom_margin'], M['min_depth'],
                             avoid_pad=M['avoid_pad'], arena_pad=M['arena_pad'], wall_pad=M['wall_pad']):
            continue
        center = ((x0 + x1) / 2, (y0 + y1) / 2)
        if not spaced(center, centers, M['spacing']):
            continue
        # buried in rock: the parts that fall in a cave are missing, but the head and most of it must be there
        buried = [(x0 + x, y0 + y, c) for x, y, c in shape if host[fg[y0 + y, x0 + x]] and not lk[y0 + y, x0 + x]]
        head = [(x, y) for x, y, c in buried if c == 'H']
        if not head or len(buried) < M['min_buried'] * len(shape):
            continue
        bones = [(x, y) for x, y, c in buried if c != 'H']
        for x, y in bones:
            fg[y, x] = blocks['bone']
        hx, hy = head[0]
        fg[hy, hx] = head_left if left else head_right
        free = [bones[i] for i in rng.permutation(len(bones))]
        for ore in M['ores']:
            num = content.blocks[ore['block']].num
            if 'chance' in ore:
                if rng.random() < ore['chance']:
                    lo, hi = ore.get('count', [1, 1])
                    n = int(rng.integers(lo, hi + 1))
                    for x, y in free[:n]:
                        fg[y, x] = num
                    free = free[n:]
            elif 'each' in ore:
                keep = []
                for x, y in free:
                    if rng.random() < ore['each']:
                        fg[y, x] = num
                    else:
                        keep.append((x, y))
                free = keep
        centers.append(center)
        placed.append(dict(id=f'{ctx.biome.id}_{len(placed)}', biome=ctx.biome.id, outer=(x0, y0, x1, y1),
                           design=design, left=left))
    return placed
