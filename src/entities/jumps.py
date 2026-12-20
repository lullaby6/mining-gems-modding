import math
from src import config

_tables = {}


def starts(w):
    # where a walker can take off, in px forward from the center of its tile: the middle (a run-up for high jumps)
    # and the edge, with its front at the border (the longest reach, as the player does)
    return 0.0, config.TILE / 2 - w / 2 - 0.5


def table(w, h, run_speed, jump_speed, gravity, max_fall, max_drop):
    """The jumps a walker of w x h px can make from the tile it stands on, simulated with its own physics: a full
    jump while running toward the landing column, stopping over it (as Walker steers in the air). For each take-off
    point (starts) and each horizontal distance dx (1..jumps.reach, to the right; mirrored for the left) a list of
    the tiles its body sweeps, in order and relative to the start tile, and the landings along the way as (tiles
    that must be clear, dy)."""
    if gravity <= 0:
        return []  # not in a scene yet: without gravity the simulated jump would never come down
    key = (w, h, round(run_speed), round(jump_speed), round(gravity), round(max_fall), max_drop)
    if key not in _tables:
        _tables[key] = [[_simulate(dx, start, w, h, run_speed, jump_speed, gravity, max_fall, max_drop)
                         for dx in range(1, config.JUMPS['reach'] + 1)] for start in starts(w)]
    return _tables[key]


def _simulate(dx, start, w, h, run_speed, jump_speed, gravity, max_fall, max_drop):
    t, step = config.TILE, config.JUMPS['sim_step']
    x, feet, vy = t / 2 + start, t, -jump_speed
    target = (dx + 0.5) * t
    tiles, seen, landings = [], set(), []

    def sweep(feet):
        left, right, top, bottom = x - w / 2 + 0.5, x + w / 2 - 0.5, feet - h + 0.5, feet - 0.5
        for ty in range(math.floor(top / t), math.floor(bottom / t) + 1):
            for tx in range(math.floor(left / t), math.floor(right / t) + 1):
                if (tx, ty) not in seen:
                    seen.add((tx, ty))
                    tiles.append((tx, ty))

    sweep(feet)
    while feet <= (max_drop + 2) * t:
        x = min(target, x + run_speed * step)
        vy = min(max_fall, vy + gravity * step)
        before, feet = feet, feet + vy * step
        if vy > 0:
            # crossing the top of a row with its center over the landing column: it could stand there
            for k in range(math.floor(before / t) + 1, math.floor(feet / t) + 1):
                if x > dx * t:
                    sweep(k * t)
                    landings.append((len(tiles), k - 1))
        sweep(feet)
    return tiles, landings
