import math, random
from engine import find_path, gfx
from src import config, content, fx
from src.entities import pathing

TELEGRAPH = config.COMBAT['telegraph']


def path_cost(a, b):
    return abs(a[0] - b[0]) + 0.3 * abs(a[1] - b[1])


def enclosed(world, entity):
    x, y, w, h = entity.outer_rect
    rows = range(world.to_tile(x, y)[1], world.to_tile(x, y + h - 1)[1] + 1)
    left, right = world.to_tile(x, y)[0] - 1, world.to_tile(x + w - 1, y)[0] + 1
    return all(world.is_solid(left, ty) and world.is_solid(right, ty) for ty in rows)


class Chaser:
    def setup_chase(self, d):
        self.ai = d.ai
        fall = d.get('fall_damage')
        if self.ai.get('safe_falls') and fall:
            # it never plans a drop that would hurt it: walking off a ledge of N rows is a fall of ~N rows
            self.ai = dict(self.ai, max_drop=min(self.ai['max_drop'], math.ceil(fall['min_height']) - 1))
        self.path = None
        self.repath = random.uniform(0, self.ai['repath_interval'])
        self.attack_timer = 0.0
        self.wandering = False
        self.wander_dir = random.choice((-1, 1))
        self.wander_timer = random.uniform(*self.ai['wander']['idle'])
        self.telegraph = dict(TELEGRAPH, **self.ai.get('telegraph', {}))
        self.windup = None
        self.lunge_time = 0.0
        self.rest = 0.0
        self.aware = False
        self.scared = 0.0
        self.awaking = 0.0
        self.pose = None
        self._harmful_liq = [False] * 256
        self._swim_liq = [0] * 256
        for liq in content.liquids:
            if liq.get('damage'):
                self._harmful_liq[liq.num] = True
            else:
                self._swim_liq[liq.num] = 255 * liq.physics['min_depth']

    def should_collide(self, other, arbiter):
        return not ({'player', 'item_drop', 'enemy', 'npc', 'dynamite'} & set(other.tags))

    def cell(self):
        x, y, w, h = self.outer_rect
        tx, ty = self.world.to_tile(x + w / 2, y + h - 1)
        if not self.standable(tx, ty) and self.is_grounded():
            for edge in (x + 1, x + w - 1):
                ex = self.world.to_tile(edge, y + h - 1)[0]
                if self.standable(ex, ty):
                    return ex, ty
        return tx, ty

    def floats(self, tx, ty):
        if not self.ai.get('swims'):
            return False
        w = self.world
        if not (0 <= tx < w.cols and 0 <= ty < w.rows):
            return False
        liq = w.liquids
        k = liq.kind[ty, tx]
        if not k:
            return False
        need = self._swim_liq[k]
        return need > 0 and liq.amount[ty, tx] >= need

    def harmful(self, tx, ty):
        w = self.world
        if not (0 <= tx < w.cols and 0 <= ty < w.rows):
            return False
        k = w.liquids.kind[ty, tx]
        return bool(k) and self._harmful_liq[k]

    def standable(self, tx, ty):
        solid = self.world.is_solid
        return not solid(tx, ty) and not self.harmful(tx, ty) and (solid(tx, ty + 1) or self.floats(tx, ty))

    def ledge(self, x, y, dx):
        solid = self.world.is_solid
        if not solid(x + dx, y):
            return None
        for up in range(1, self.ai['jump_tiles'] + 1):
            if solid(x, y - up):
                return None
            if not solid(x + dx, y - up):
                return up
        return None

    def neighbors(self, node):
        x, y = node
        solid, ai = self.world.is_solid, self.ai
        for dx in (-1, 1):
            nx = x + dx
            if solid(nx, y):
                up = self.ledge(x, y, dx)
                if up:
                    yield (nx, y - up), 1.0 + 1.5 * up
                continue
            if self.standable(nx, y):
                yield (nx, y), 1.0
                continue
            for ny in range(y + 1, y + ai['max_drop'] + 1):
                if solid(nx, ny):
                    break
                if self.standable(nx, ny):
                    yield (nx, ny), 1.0 + 0.3 * (ny - y)
                    break
            fx = x + 2 * dx
            if not solid(nx, y - 1) and self.standable(fx, y):
                yield (fx, y), 2.2
        for dy in (-1, 1):
            if self.floats(x, y + dy):
                yield (x, y + dy), 1.0

    def goal(self, player):
        tx, ty = self.world.to_tile(player.center_x, player.y + player.height - 1)
        for k in range(self.ai['max_drop'] + 2):
            if self.standable(tx, ty + k):
                return tx, ty + k
        return None

    def can_lunge(self, player, distance):
        if distance > self.ai['lunge_range']:
            return False
        x, y, w, h = self.outer_rect
        px, py, pw, ph = player.outer_rect
        left, top = min(x, px) + 1, min(y, py) + 1
        return not self.world.rect_hits_solid(left, top, max(x + w, px + pw) - left - 1, max(y + h, py + ph) - top - 1)

    def contact_ready(self, player):
        # whether touching `player` hurts right now (the ghost only hurts at the player's height)
        return True

    def touching(self, other):
        x, y, w, h = self.outer_rect
        ox, oy, ow, oh = other.outer_rect
        return x < ox + ow and ox < x + w and y < oy + oh and oy < y + h

    def foe(self):
        # who it goes after: the nearest player or hired miner (goblins pick theirs as a group)
        scene = self.scene
        return (scene.nearest_target(self.center_x, self.center_y) if hasattr(scene, 'nearest_target')
                else getattr(scene, 'player', None))

    def start_awaken(self):
        # comes alive before it acts (the mimic out of its chest): `awaken` in its definition
        self.awaking = self.definition.awaken['time']
        self.windup = None
        self.awaken_puff = 0.0

    def update_awaken(self, dt):
        # True while it's still coming alive: it shakes and squashes and stretches, faster and faster, puffing bits
        # of itself (`particles` every `interval`), standing still and harmless to touch. Then it hops up (`hop`
        # tiles) and chases, with `grace` seconds before its touch hurts and `rest` before it winds up an attack.
        # LAN: the squash goes as `pose`, like a plant's
        a = self.definition.awaken
        base_x, base_y = self.definition.get('image_offset', [0, 0])
        self.awaking -= dt
        if self.awaking <= 0:
            self.awaking, self.pose = 0.0, None
            self.image_scale_x = self.image_scale_y = 1
            self.image_offset_x, self.image_offset_y = base_x, base_y
            self.attack_timer = a.get('grace', 0.0)
            self.rest = a.get('rest', 0.0)
            self.sound('attack')
            if a.get('hop'):
                self.velocity = (self.velocity[0], -math.sqrt(2 * self.scene.space.gravity[1] * a['hop'] * config.TILE))
            return False
        k = 1 - self.awaking / a['time']
        s = math.sin(k * k * a['pulses'] * math.tau)
        sx, sy = 1 - a['squash'] * s * 0.6, 1 + a['squash'] * s
        self.image_scale_x, self.image_scale_y = sx, sy
        # the feet stay on the floor
        self.image_offset_x = base_x + random.choice((-1, 1)) * a['shake']
        self.image_offset_y = base_y + self.image_height / 2 * (1 - sy)
        self.pose = [round(sx, 3), round(sy, 3), round(self.image_offset_x, 1), round(self.image_offset_y, 1), 0,
                     bool(self.flip_x)]
        self.awaken_puff -= dt
        if self.awaken_puff <= 0 and a.get('particles'):
            self.awaken_puff = a['interval']
            fx.world_particles(self.scene, a['particles'], self.center_x, self.y + self.height,
                               color=self.definition.get('hit_color'))
        return True

    def chase(self, dt):
        self.update_voice(dt)
        if self.awaking > 0 and self.update_awaken(dt):
            return None, 0.0
        player = self.foe()
        if player is None or player.dead:
            self.path, self.aware = None, False
            self.update_telegraph(dt, None, 0.0)
            self.update_wander(dt)
            return None, 0.0
        ai, d = self.ai, self.definition
        self.attack_timer -= dt
        self.scared = max(0.0, self.scared - dt)
        contact = d.get('contact_damage', True)
        if contact == 'lunge':
            # only hurts while charging (crab, hornet)
            contact = self.lunge_time > 0
        if (self.attack_timer <= 0 and self.scared <= 0 and contact and self.touching(player)
                and self.contact_ready(player)):
            if player.damage(d.damage, self.center_x, d.contact_knockback, attacker=self):
                self.attack_timer = ai['attack_cooldown']
                self.lunge_time = 0.0
        distance = math.hypot(player.center_x - self.center_x, player.center_y - self.center_y) / config.TILE
        self.update_awareness(player, distance)
        if not self.aware:
            self.path = None
            self.update_telegraph(dt, None, distance)
            self.update_wander(dt)
            return None, distance
        self.update_telegraph(dt, None if self.fleeing() else player, distance)
        if self.fleeing():
            self.path = None
            if distance <= ai.get('flee', {}).get('range', ai['stop_follow_range']):
                return player, distance
            self.update_wander(dt)
            return None, distance
        if distance > ai['stop_follow_range']:
            self.path = None
        else:
            self.repath -= dt
            start = self.cell()
            if self.repath <= 0 and self.standable(*start):
                self.repath = ai['repath_interval']
                goal = self.goal(player)
                planner = getattr(self.scene, 'planner', None)
                if planner is not None and pathing.batchable(self):
                    planner.request(self, start, goal)  # with the others, on the workers (pathing.Planner)
                else:
                    self.path = self.plan(start, goal)
        if self.path is None:
            self.update_wander(dt)
            return None, distance
        return player, distance

    def plan(self, start, goal):
        if not goal:
            return None
        path = pathing.find(self, start, goal)
        return find_path(start, goal, self.neighbors, path_cost, self.ai['max_nodes']) if path is False else path

    def sees(self, player):
        # past the see_through blocks (stalactites, stalagmites) too: they're thin spikes, not walls
        world = self.world
        ray = getattr(world, 'sight_hit', world.raycast)
        return ray(self.center_x, self.center_y, player.center_x, player.center_y) is None

    def update_awareness(self, player, distance):
        ai = self.ai
        if self.aware:
            if distance > ai['stop_follow_range']:
                self.aware = False
        elif ai.get('ignore_enclosed') and enclosed(self.world, player):
            return
        elif self.invulnerable > 0 or (distance <= self.detection_range(player) and self.sees(player)
                                       and self.may_target(player, 'aggro')):
            self.aware = True

    def detection_range(self, player):
        dx = player.center_x - self.center_x
        facing = dx == 0 or (dx > 0) == (getattr(self, 'facing', 1) > 0)
        if getattr(player, 'sneaking', False) and not facing:
            return self.ai['follow_range'] * config.COMBAT['sneak_detection']
        return self.ai['follow_range']

    def update_telegraph(self, dt, player, distance):
        tele = self.telegraph
        self.lunge_time -= dt
        self.rest -= dt
        if player is None:
            self.windup = None
        elif self.windup is not None:
            self.windup -= dt
            if self.windup <= 0:
                self.windup = None
                self.lunge_time = tele['lunge']
                self.rest = tele.get('rest', 0.0)  # pause before winding up again (counts from the lunge)
                self.on_lunge()
        elif self.lunge_time <= 0 and self.rest <= 0 and self.can_lunge(player, distance):
            self.windup = tele['windup']
            self.sound('attack')
        base = self.definition.get('image_offset', [0, 0])[0]
        if self.windup is None:
            self.image_offset_x = base
            return
        self.image_offset_x = base + random.choice((-1, 1)) * tele['shake']
        if self.tint is None and math.sin(self.windup * tele['pulse']) > 0:
            self.tint = tuple(tele['color'])

    def on_lunge(self):
        pass

    def lunging(self, player, distance):
        return self.lunge_time > 0 and self.can_lunge(player, distance)

    def fleeing(self):
        if self.scared > 0:
            return True
        flee = self.ai.get('flee')
        return bool(flee) and self.health <= self.max_health * flee['below']

    def flee_step(self, player):
        here = self.cell()
        away = 1 if self.center_x >= player.center_x else -1
        moves = [n for n, _ in self.neighbors(here) if (n[0] - here[0]) * away > 0]
        return min(moves, key=lambda n: abs(n[1] - here[1])) if moves else None

    def update_wander(self, dt):
        w = self.ai['wander']
        self.wander_timer -= dt
        if self.wander_timer <= 0:
            self.wandering = not self.wandering
            self.wander_timer = random.uniform(*w['walk' if self.wandering else 'idle'])
            if self.wandering:
                self.wander_dir = random.choice((-1, 1))

    def wander_step(self):
        if not self.wandering:
            return None
        here = self.cell()
        for direction in (self.wander_dir, -self.wander_dir):
            moves = [n for n, _ in self.neighbors(here)
                     if (n[0] - here[0]) * direction > 0 and abs(n[1] - here[1]) <= self.ai['jump_tiles']]
            if moves:
                self.wander_dir = direction
                return min(moves, key=lambda n: abs(n[1] - here[1]))
        return None

    def node_point(self, node):
        return self.world.tile_center(*node)

    def debug_draw(self, screen, ox, oy):
        if not self.path or len(self.path) < 2:
            return
        points = [self.node_point(n) for n in self.path]
        gfx.lines(screen, config.VISUALS['debug_path_color'], False,
                          [(round(x - ox), round(y - oy)) for x, y in points])
