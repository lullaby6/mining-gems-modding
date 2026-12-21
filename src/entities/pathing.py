from engine import jobs
from src import config, content
from src.fast import path as fast

# A* in C (src/fast/_path.pyx) for the enemies whose movement rules are the stock ones; same path as the Python search
WALK, FLY, CRAWL = 0, 1, 2
ST_FREE, ST_WALL, ST_WET = 0, 1, 2
_kinds = {}


def _same(cls, base, names):
    return all(getattr(cls, n, None) is getattr(base, n, None) for n in names)


def _kind(cls):
    # which C rules reproduce cls's neighbors() exactly, or None (a mod or a subclass with its own rules)
    if cls in _kinds:
        return _kinds[cls]
    from src.entities.chaser import Chaser
    from src.entities.walker import Walker
    from src.entities.miner import Miner
    from src.entities.free_mover import FreeMover
    from src.entities.crawler import Crawler
    from src.entities.bat import Bat
    from src.entities.hornet import Hornet
    from src.entities.wall_spider import WallSpider
    from src.entities.fish import Fish
    chase = ('standable', 'floats', 'harmful', 'ledge')
    walk = chase + ('climbs', 'climbable', 'climb_moves', 'jump_moves')
    kind = None
    if cls.neighbors is Miner.neighbors and _same(cls, Miner, walk + ('diggable',)):
        kind = WALK, 'walker', True
    elif cls.neighbors is Walker.neighbors and _same(cls, Walker, walk):
        kind = WALK, 'walker', False
    elif cls.neighbors is Chaser.neighbors and _same(cls, Chaser, chase):
        kind = WALK, 'chaser', False
    elif cls.neighbors is Crawler.neighbors and _same(cls, Crawler, ('standable', 'free', 'side')):
        kind = CRAWL, None, False
    elif cls.neighbors is FreeMover.neighbors:
        if cls.standable in (Bat.standable, Hornet.standable):
            kind = FLY, ST_FREE, False
        elif cls.standable is WallSpider.standable and isinstance(getattr(cls, 'span', None), property) \
                and cls.span is WallSpider.span:
            kind = FLY, ST_WALL, False
        elif cls.standable is Fish.standable and cls.wet is Fish.wet:
            kind = FLY, ST_WET, False
    _kinds[cls] = kind
    return kind


def _rules(e, kind):
    rules, mode, digs = kind
    world, ai = e.world, e.ai
    if rules == FLY:
        if mode == ST_WET:
            ok = [False] * 256
            for liq in content.liquids:
                ok[liq.num] = not liq.get('damage')
            return fast.Rules(FLY, st=ST_WET, min_amount=255 * ai['min_water'], liquid_ok=ok)
        return fast.Rules(FLY, st=mode, span=e.span if mode == ST_WALL else 1)
    if rules == CRAWL:
        return fast.Rules(CRAWL)
    walker = mode == 'walker'
    climbs = walker and e.climbs()
    climb = [c is not None for c in world._climb_of]
    return fast.Rules(WALK, max_drop=ai['max_drop'], jump_tiles=ai['jump_tiles'], climbs=climbs,
                      swims=bool(ai.get('swims')), climb_up_cost=config.JUMPS['climb_up_cost'],
                      jump_cost=config.JUMPS['cost'], dig_cost=e.definition.mine['path_cost'] if digs else 0.0,
                      climb=climb, harmful=e._harmful_liq, swim_need=e._swim_liq,
                      dig_ok=e._dig_ok if digs else None, surface=world.surface if digs else None,
                      border_depth=config.SURFACE_LAYERS_DEPTH,
                      jump_entries=[(s, t) for s, t in e.jump_entries()] if walker else None)


def find(e, start, goal):
    # the path like engine.find_path(start, goal, e.neighbors, path_cost, ai.max_nodes), or False when it can't
    # (no compiled kernel, or rules the kernel doesn't know): then the caller runs the Python search
    if fast is None:
        return False
    world = e.world
    kind = _kind(type(e))
    if kind is None or getattr(world, '_solid_bytes', None) is None:
        return False
    cached = getattr(e, '_fast_rules', None)
    if cached is None or cached[0] is not world:
        cached = world, _rules(e, kind)
        if kind[1] != 'walker' or e._jump_entries is not None:
            e._fast_rules = cached  # a walker not in a scene yet has no jumps: build its rules again later
    liq = world.liquids
    lock = world.lock_row
    return fast.find(world.grid, world.walls, world._solid_bytes, liq.kind, liq.amount, cached[1], world.cols,
                     world.rows, start, goal, e.ai['max_nodes'], digs=kind[2] and e.digs,
                     lock_row=-1 if lock is None else lock)


def batchable(e):
    # its plan can run on a worker thread: stock plan() over the C kernel (the search there runs without the GIL)
    if fast is None or not config.PATHING['parallel'] or _kind(type(e)) is None:
        return False
    from src.entities.chaser import Chaser
    from src.entities.miner import Miner
    return type(e).plan in (Chaser.plan, Miner.plan)


def _plan(request):
    e, start, goal = request
    return e.plan(start, goal)


class Planner:
    # the plans the enemies ask for during a frame (Chaser.update_path) run together at the start of the next one,
    # spread over the engine's workers (engine.jobs.map): the C searches run in parallel. The main thread waits for
    # them, so nothing changes the world meanwhile; each enemy gets its path before its next update
    def __init__(self):
        self.requests = []

    def request(self, e, start, goal):
        self.requests.append((e, start, goal))

    def clear(self):
        self.requests = []

    def run(self):
        requests, self.requests = self.requests, []
        if not requests:
            return
        paths = jobs.map(_plan, requests, min_items=config.PATHING['parallel_min'])
        for (e, _, _), path in zip(requests, paths):
            if not e.destroyed:
                e.path = path
