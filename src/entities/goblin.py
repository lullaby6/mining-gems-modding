import math
from src import config, content
from src.entities import melee
from src.entities.archer import Archer
from src.entities.chaser import Chaser
from src.entities.lost_miner import Spot
from src.entities.miner import Miner
from src.entities.swordsman import Swordsman
from src.entities.walker import Walker


def hives(scene, d):
    # the hives of every settlement of structure `d` in this world (built on the first tick, with what was saved)
    runtime = scene.__dict__.setdefault('structure_runtime', {})
    h = runtime.get(d.id)
    if h is None or h.world is not scene.world:
        saved = (getattr(scene, 'structure_saves', None) or {}).get(d.id) or {}
        h = runtime[d.id] = Hives(scene, d, saved)
    elif h.version != getattr(scene.world, 'structures_version', 0):
        h.sync(scene, d)
    return h


def tiles_between(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1]) / config.TILE


class Hives:
    def __init__(self, scene, d, saved):
        self.world, self.saved = scene.world, saved
        self.list = []
        self.sync(scene, d)

    def sync(self, scene, d):
        # the settlements of a biome generated later (src/world/biomes.py) join the ones there were
        have = {h.id for h in self.list}
        self.list += [Hive(scene, d, item, self.saved.get(item['id']) or {})
                      for item in scene.world.structures.get(d.id, ()) if item['id'] not in have]
        self.version = getattr(scene.world, 'structures_version', 0)

    def update(self, dt):
        for h in self.list:
            h.update(dt)

    def to_save(self):
        out = dict(self.saved)      # a settlement of a biome not generated this time keeps what was saved
        out.update({h.id: h.to_save() for h in self.list})
        return {k: v for k, v in out.items() if v}


class Hive:
    """One goblin settlement: who still lives, who they're after and whose turn it is to strike. The goblins act as
    one: when one of them sees a player or gets hit, all of them go for that player; killing one of them or opening
    one of their chests makes it a revenge, and they follow much farther from home (no limit once the treasure room
    is empty). Without a way to the player, the miner digs one for the others. Values in the structure's `hive`."""

    def __init__(self, scene, d, item, saved):
        self.scene, self.world, self.cfg = scene, scene.world, d.hive
        self.id = item['id']
        self.home = tuple(item['home'])
        self.home_xy = self.world.tile_center(*self.home)
        self.chest_num = content.blocks[d.blocks['chest']].num
        self.chests = [tuple(c) for c in item['chests']]
        dead = set(saved.get('dead', ()))
        self.slots = [dict(index=i, kind=kind, home=tuple(tile), alive=i not in dead, entity=None)
                      for i, (kind, tile) in enumerate(item['goblins'])]
        self.target, self.state = None, 'calm'  # calm | alert | revenge
        self.active = False
        self.chests_left = self.count_chests()
        self.lost = 0.0
        self.turn, self.turn_left = None, 0.0
        self.blocked = 0.0
        self.notice = 0.0
        self.treasure = tuple(item['treasure'])
        self.door = tuple(item['door'])
        self.vault = tuple(item['vault']) if item.get('vault') else None
        self.tower = tuple(item['tower']) if item.get('tower') else None
        self.guard_left = 0.0

    # -- members
    def members(self):
        return [s['entity'] for s in self.slots if s['entity'] is not None]

    def role_of(self, e):
        return e.definition.get('hive_role', 'melee')

    def warriors(self):
        return [e for e in self.members() if self.role_of(e) == 'melee']

    def guide(self):
        return next((e for e in self.members() if self.role_of(e) == 'miner'), None)

    def fighters(self):
        return [e for e in self.members() if self.role_of(e) != 'miner']

    def last_alive(self, e):
        return self.members() == [e]

    def count_chests(self):
        return sum(1 for x, y in self.chests if self.world.get(x, y) == self.chest_num)

    def spawn(self):
        self.active = True
        for s in self.slots:
            if s['alive'] and s['entity'] is None and s['kind'] in content.entities:
                e = self.scene.spawn_entity(s['kind'], s['home'])
                e.aware, e.windup = False, None
                e.hive, e.slot = self, s
                s['entity'] = e

    def despawn(self):
        self.active = False
        for s in self.slots:
            e = s['entity']
            if e is not None and not e.destroyed:
                e.destroy()
            s['entity'] = None
        self.calm()

    def check_members(self):
        for s in self.slots:
            e = s['entity']
            if e is None:
                continue
            if e.dead or e.dying is not None:
                # killed: the others want revenge on whoever did it
                s['alive'], s['entity'] = False, None
                self.provoke(self.resolve(e.last_attacker), revenge=True)
            elif e.destroyed:
                s['entity'] = None  # gone some other way: it comes back home next time the settlement wakes up

    # -- aggro
    def resolve(self, attacker):
        # the player behind a hit: the player, or the owner of a hired miner
        if attacker is None:
            return None
        tags = getattr(attacker, 'tags', ())
        if 'player' in tags:
            return attacker
        owner = getattr(attacker, 'owner', None)
        if 'ally' in tags and callable(owner):
            return owner()
        return None

    def provoke(self, player, revenge=False):
        if player is None or getattr(player, 'dead', False):
            return
        if self.state == 'calm' or self.target is None or self.target.dead or revenge:
            self.target = player
        self.state = 'revenge' if revenge or self.state == 'revenge' else 'alert'
        self.lost = 0.0
        for e in self.members():
            e.aware = True

    def calm(self):
        self.target, self.state, self.lost = None, 'calm', 0.0
        self.turn, self.blocked = None, 0.0
        for e in self.members():
            e.aware, e.path, e.windup = False, None, None

    def leash(self):
        if self.state == 'revenge':
            return None if self.chests_left == 0 else self.cfg['revenge_leash']
        return self.cfg['leash']

    def update(self, dt):
        scene = self.scene
        players = scene.all_players(alive_only=True)
        near = min((tiles_between(self.home_xy, (p.center_x, p.center_y)) for p in players), default=math.inf)
        if not self.active:
            if near > self.cfg['activate_radius'] or not self.world.row_loaded(self.home[1]):  # its biome is there
                return
            self.spawn()
        elif near > self.cfg['deactivate_radius'] and self.state == 'calm':
            self.despawn()
            return
        self.check_members()
        left = self.count_chests()
        if left < self.chests_left:
            # a chest of theirs opened: all of them go after the player who opened it
            opened = [c for c in self.chests if self.world.get(*c) != self.chest_num]
            cx, cy = self.world.tile_center(*opened[-1]) if opened else self.home_xy
            self.provoke(min(players, key=lambda p: (p.center_x - cx) ** 2 + (p.center_y - cy) ** 2, default=None),
                         revenge=True)
        self.chests_left = left
        self.update_breach(dt, players)
        self.update_notice(dt, players)
        self.update_target(dt, players)
        self.update_turn(dt)
        fighters = self.fighters()
        stuck = self.state != 'calm' and any(getattr(f, 'no_way', False) for f in fighters)
        self.blocked = self.blocked + dt if stuck else 0.0

    def update_breach(self, dt, players):
        # someone digging at the treasure room's walls: alert, and all of them (but the lookout on the tower) go
        # and guard the room for hive.guard_time seconds
        self.guard_left = max(0.0, self.guard_left - dt)
        if self.vault is None:
            return
        x0, y0, x1, y1 = self.vault
        for p in players:
            tile = getattr(p, 'mining', None) or getattr(p, 'mining_tile', None)
            if tile and x0 <= tile[0] <= x1 and y0 <= tile[1] <= y1:
                self.provoke(p)
                self.guard_left = self.cfg['guard_time']
                return

    def guards(self, e):
        return self.guard_left > 0 and (self.tower is None or e.slot is None or e.slot['home'] != self.tower)

    def in_vault(self, e):
        x0, y0, x1, y1 = self.treasure
        cx, cy = e.cell()
        return (x0 <= cx <= x1 and y0 <= cy <= y1) or (cx, cy) == self.door

    def guard_spot(self):
        # a free floor tile of the treasure room, the closest to its door (the chests take some), or the door
        x0, y0, x1, y1 = self.treasure
        free = [x for x in range(x0, x1 + 1) if self.world.get(x, y1) == self.world.EMPTY]
        if not free:
            return Spot(self.world, self.door)
        return Spot(self.world, (min(free, key=lambda x: abs(x - self.door[0])), y1))

    def update_notice(self, dt, players):
        self.notice -= dt
        if self.notice > 0 or (self.state != 'calm' and self.target is not None and not self.target.dead):
            return
        self.notice = self.cfg['notice_interval']
        for e in self.members():
            for p in players:
                if e.notices(p):
                    self.provoke(p)
                    return

    def update_target(self, dt, players):
        if self.state == 'calm':
            return
        t = self.target
        if t is None or t.dead or t.destroyed or t not in players:
            self.calm()
            return
        tx, ty = t.center_x, t.center_y
        limit = self.leash()
        if limit is not None:
            far = tiles_between(self.home_xy, (tx, ty)) > limit
        else:
            far = all(tiles_between((e.center_x, e.center_y), (tx, ty)) > self.cfg['lose_range'] for e in self.members())
        self.lost = self.lost + dt if far else 0.0
        if self.lost >= self.cfg['give_up']:
            self.calm()  # it got away: back home (with no treasure left, they stay wherever they are)

    # -- melee turns: one warrior at a time walks in to strike, the others wait at a distance
    def update_turn(self, dt):
        self.turn_left -= dt
        ws = self.warriors()
        if self.state == 'calm' or not ws:
            self.turn = None
        elif self.turn not in ws or self.turn_left <= 0:
            self.next_turn(self.turn)
        elif self.turn.windup is None and getattr(self.turn, 'retreat', 0) <= 0:
            # nobody waits for a friend far away: until it starts its blow, the turn goes to whoever is closest
            ready = [e for e in ws if getattr(e, 'retreat', 0) <= 0] or ws
            closest = self.closest_warrior(ready)
            if closest is not self.turn:
                self.turn, self.turn_left = closest, self.cfg['turn_time']

    def closest_warrior(self, ws):
        t = self.target
        if t is None:
            return ws[0]
        return min(ws, key=lambda e: (e.center_x - t.center_x) ** 2 + (e.center_y - t.center_y) ** 2)

    def next_turn(self, last=None):
        # the next blow is for the closest one that didn't just strike
        ws = self.warriors()
        if not ws:
            self.turn = None
            return
        others = [e for e in ws if e is not last] or ws
        self.turn, self.turn_left = self.closest_warrior(others), self.cfg['turn_time']

    def may_strike(self, e):
        # hive.take_turns: one blow at a time, the closest first; off: every melee goblin attacks when it can
        return self.turn is e or not self.cfg.get('take_turns', True)

    def to_save(self):
        dead = [s['index'] for s in self.slots if not s['alive']]
        return {'dead': dead} if dead else None


class Goblin:
    """What every goblin of a settlement shares: the hive picks who they go after (`foe`), they wander close to their
    spot and go back to it when calm, and without a way to the player they follow the miner's tunnel. A goblin made
    outside a settlement (no hive) behaves like any other enemy."""
    hive = slot = None

    def setup_goblin(self):
        self.no_way = False
        self.walking_to = None

    def role(self):
        return self.definition.get('hive_role', 'melee')

    def foe(self):
        h = self.hive
        if h is None:
            return Chaser.foe(self)
        t = h.target
        return t if (h.state != 'calm' and t is not None and not t.dead and not t.destroyed) else None

    def notices(self, player):
        distance = tiles_between((self.center_x, self.center_y), (player.center_x, player.center_y))
        return distance <= self.detection_range(player) and Chaser.sees(self, player)

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        hit = super().damage(amount, source_x, knockback, ignore_invulnerability=ignore_invulnerability,
                             crit=crit, attacker=attacker)
        if hit and self.hive is not None and not self.dead:
            self.hive.provoke(self.hive.resolve(attacker))
        return hit

    def home_distance(self):
        hx, hy = self.world.tile_center(*self.slot['home'])
        return tiles_between((hx, hy), (self.center_x, self.center_y))

    def walk_target(self, foe):
        # where to walk: their treasure room when someone digs at it, the foe, or home when calm and too far from it
        if self.hive.guards(self) and not self.hive.in_vault(self):
            return self.hive.guard_spot()
        if foe is not None:
            return foe
        radius = 1.0 if self.role() == 'archer' else self.hive.cfg['home_radius']
        return Spot(self.world, self.slot['home']) if self.home_distance() > radius else None

    def goal(self, target):
        if isinstance(target, Spot):
            return target.tile
        return super().goal(target)

    def chase(self, dt):
        if self.hive is None:
            return super().chase(dt)
        self.update_voice(dt)
        self.attack_timer -= dt
        foe = self.foe()
        self.aware = foe is not None
        target = self.walk_target(foe)
        if target is None:
            self.path, self.no_way = None, False
            self.update_telegraph(dt, None, 0.0)
            self.update_wander(dt)
            return None, 0.0
        distance = tiles_between((self.center_x, self.center_y), (target.center_x, target.center_y))
        if foe is not None and target is not foe and self.role() == 'miner':
            # the miner keeps behind, but still swings at a player who comes into its reach
            near = tiles_between((self.center_x, self.center_y), (foe.center_x, foe.center_y))
            self.update_telegraph(dt, foe if near <= self.ai['lunge_range'] else None, near)
        else:
            self.update_telegraph(dt, foe if (foe is not None and target is foe) else None, distance)
        self.repath -= dt
        start = self.cell()
        if self.repath <= 0 and self.standable(*start):
            self.repath = self.ai['repath_interval']
            self.walking_to = target
            self.path = self.plan(start, self.goal(target))
            self.no_way = self.path is None and target is foe
            if self.no_way and not self.hive.guards(self):
                # no way to the player: after the miner, who digs one
                guide = self.hive.guide()
                if guide is not None and guide is not self:
                    self.path = self.plan(start, self.goal(guide))
                    self.walking_to = guide if self.path is not None else target
            elif self.path is None and isinstance(target, Spot):
                self.walking_to = None
        if self.path is None:
            if foe is None:
                self.update_wander(dt)
            return None, distance
        # following the miner's tunnel: walk after him; otherwise after the target
        return (self.walking_to if self.no_way and self.walking_to is not None else target), distance

    def wander_step(self):
        if self.hive is not None:
            if self.role() == 'archer':
                return None  # archers keep watch from their spot
            hx, cx = self.slot['home'][0], self.cell()[0]
            if abs(cx - hx) >= self.hive.cfg['home_radius'] / 2:
                self.wander_dir = 1 if hx > cx else -1
        return super().wander_step()

    def step_away(self, direction):
        # backing off never goes into a wall nor off a drop it can't take
        if self.touching_wall(direction):
            return False
        x, y, w, h = self.outer_rect
        front = self.world.to_tile(x + w + 1 if direction > 0 else x - 1, y + h - 1)
        return self.safe_column(*front)


class GoblinWarrior(Goblin, Swordsman):
    """Sword, axe, dagger or spear: walks in, strikes and backs off, never staying long in your reach; with more
    than one, they take turns (the hive's `turn`)."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_goblin()
        self.retreat = 0.0

    def update(self):
        self.retreat = max(0.0, self.retreat - self.dt)
        super().update()

    def can_lunge(self, player, distance):
        if self.hive is not None and (not self.hive.may_strike(self) or self.retreat > 0):
            return False
        return super().can_lunge(player, distance)

    def on_lunge(self):
        super().on_lunge()
        if self.hive is not None:
            self.retreat = self.hive.cfg['retreat_time']
            self.hive.next_turn(self)

    def update_walk(self, dt, player, distance):
        foe = self.foe() if self.hive is not None else None
        if (foe is not None and player is foe and self.on_ground and self.windup is None and self.leap_to is None
                and getattr(self, 'stunned', 0.0) <= 0 and abs(foe.center_y - self.center_y) <= 1.5 * config.TILE
                and (self.retreat > 0 or not self.hive.may_strike(self))):
            cfg = self.hive.cfg
            towards = 1 if foe.center_x >= self.center_x else -1
            d = tiles_between((self.center_x, self.center_y), (foe.center_x, foe.center_y))
            if d < cfg['keep_distance']:
                self.move(dt, -towards if self.step_away(-towards) else 0)
                self.face(towards)
                return
            if d < cfg['keep_distance'] + cfg['hold_margin']:
                self.move(dt, 0)
                self.face(towards)
                return
        super().update_walk(dt, player, distance)


class GoblinArcher(Goblin, Archer):
    """Keeps its distance and looks for a higher spot within its range to shoot from (`perch`)."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_goblin()
        self.perch, self.perch_timer = None, 0.0

    def update(self):
        foe = self.foe() if self.hive is not None else None
        self.perch_timer -= self.dt
        if foe is None:
            self.perch = None
        elif self.perch_timer <= 0 and self.on_ground:
            self.perch_timer = self.definition.perch['repick']
            self.perch = self.pick_perch(foe)
        super().update()

    def perch_spot(self, tile, foe):
        P, bow, world = self.definition.perch, self.definition.bow, self.world
        fx, fy = world.to_tile(foe.center_x, foe.center_y)
        tx, ty = tile
        if ty > fy - P['min_rise'] or not self.standable(tx, ty):
            return False
        d = math.hypot(tx - fx, ty - fy)
        if d < bow['keep_distance'] or d > bow['range'] * P['max_range']:
            return False
        limit = self.hive.leash()
        if limit is not None and tiles_between(self.hive.home_xy, world.tile_center(tx, ty)) > limit:
            return False
        cx, cy = world.tile_center(tx, ty)
        return world.raycast(cx, cy, foe.center_x, foe.center_y) is None

    def pick_perch(self, foe):
        # the highest tile around (perch.radius) above the foe, in range and in sight of it; the closest of those
        here, r = self.cell(), self.definition.perch['radius']
        if self.perch is not None and self.good_perch(self.perch.tile, foe):
            return self.perch
        best, best_key = None, None
        for ty in range(here[1] - r, here[1] + r + 1):
            for tx in range(here[0] - r, here[0] + r + 1):
                if self.good_perch((tx, ty), foe):
                    key = (ty, abs(tx - here[0]) + abs(ty - here[1]))
                    if best_key is None or key < best_key:
                        best, best_key = (tx, ty), key
        return Spot(self.world, best) if best is not None else None

    def walk_target(self, foe):
        if foe is not None and self.perch is not None and not self.hive.guards(self):
            return self.perch
        return super().walk_target(foe)

    def good_perch(self, tile, foe):
        if not self.perch_spot(tile, foe):
            return False
        cx, cy = self.world.tile_center(*tile)
        return self.clear_shot(foe, cx, cy)  # its arrows have to get there from up there

    def chase(self, dt):
        player, distance = super().chase(dt)
        if self.perch is not None and self.path is None and self.walking_to is self.perch and self.repath > 0:
            self.perch = None  # no way up there: shoot from where it is
        return player, distance

    def update_walk(self, dt, player, distance):
        if self.perch is not None and self.cell() != self.perch.tile and player is self.perch:
            Walker.update_walk(self, dt, player, distance)  # on its way up: walk, don't stop to shoot
            return
        super().update_walk(dt, self.foe() if (self.perch is not None and player is not None) else player, distance)


class GoblinMiner(Goblin, Miner):
    """Digs a way to the player when the others have none, and otherwise stays behind them all: it doesn't go after
    the player, but strikes with its pickaxe when the player comes close and then backs off. The last one alive of
    its settlement goes after the player too."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_goblin()
        self.pick = content.items[definition.tool['item']]
        self.retreat = 0.0

    def update(self):
        self.retreat = max(0.0, self.retreat - self.dt)
        if self.hive is None:
            super().update()
            return
        foe = self.foe()
        self.digs = foe is not None and (self.hive.blocked >= self.definition.guide['blocked_time']
                                         or self.hive.last_alive(self))
        Walker.update(self)
        if self.dying is None and not self.destroyed:
            self.update_dig(self.dt)

    def walk_target(self, foe):
        if foe is None or self.digs or self.hive.last_alive(self):
            return super().walk_target(foe)
        return self.behind(foe) or foe

    def plan(self, start, goal):
        # guide.direct: opening the way, he walks there if he can and otherwise tunnels straight at the player (with
        # a staircase up), instead of a long dig search that would take him round through other caves
        if self.digs and self.hive is not None and self.definition.guide.get('direct'):
            digs, self.digs = self.digs, False
            try:
                return Miner.plan(self, start, goal)
            finally:
                self.digs = digs
        return super().plan(start, goal)

    def behind(self, foe):
        # a spot `guide.behind` tiles past the goblin farthest from the foe, on their side
        fighters = [f for f in self.hive.fighters() if not f.dead]
        if not fighters:
            return None
        side = 1 if sum(f.center_x for f in fighters) / len(fighters) >= foe.center_x else -1
        rear = max(fighters, key=lambda f: (f.center_x - foe.center_x) * side)
        rx, ry = rear.cell()
        x = rx + side * self.definition.guide['behind']
        for dy in range(0, self.ai['max_drop'] + 1):
            for y in (ry - dy, ry + dy):
                if self.standable(x, y):
                    return Spot(self.world, (x, y))
        return None

    def can_lunge(self, player, distance):
        if self.retreat > 0 or self.dig is not None:
            return False
        return Chaser.can_lunge(self, player, distance)

    def update_walk(self, dt, player, distance):
        foe = self.foe() if self.hive is not None else None
        if foe is not None and self.retreat > 0 and self.on_ground and self.dig is None and self.windup is None:
            away = -1 if foe.center_x >= self.center_x else 1
            self.move(dt, away if self.step_away(away) else 0)
            self.face(-away)
            return
        super().update_walk(dt, player, distance)

    def on_lunge(self):
        foe = self.foe()
        if foe is None or foe.dead or self.dying is not None:
            return
        scene = self.scene
        targets = scene.all_combat_targets() if hasattr(scene, 'all_combat_targets') else [foe]
        self.face(1 if foe.center_x >= self.center_x else -1)
        angle = math.atan2(foe.center_y - self.center_y, foe.center_x - self.center_x)
        melee.swing(self, self.pick, angle, targets, damage=self.definition.damage)
        if self.hive is not None:
            self.retreat = self.hive.cfg['retreat_time']
