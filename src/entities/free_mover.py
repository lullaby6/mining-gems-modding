import math, random
from engine import move_towards
from src import config
from src.entities.chaser import Chaser
from src.entities.entity import Entity
from src.entities.living import Living


class FreeMover(Chaser, Living, Entity):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        d = definition
        self.setup_health(d)
        self.setup_chase(d)
        self.light = d.get('light')
        self.motion = d.motion
        self.stun = 0.0
        self.facing = 1
        self.spot = None

    def on_knockback(self, seconds):
        self.stun = seconds

    def neighbors(self, node):
        x, y = node
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if (dx or dy) and self.standable(x + dx, y + dy) and (
                        not (dx and dy) or (self.standable(x + dx, y) and self.standable(x, y + dy))):
                    yield (x + dx, y + dy), 1.4 if dx and dy else 1.0

    def fall(self, dt):
        vx, vy = self.velocity
        self.velocity = (vx, vy + self.scene.space.gravity[1] * dt)

    def waypoint(self, player, distance):
        here, path = self.cell(), self.path
        if not self.lunging(player, distance):
            if here in path:
                i = path.index(here)
                if i + 1 < len(path):
                    return self.node_point(path[i + 1])
            else:
                self.repath = 0
        return player.center_x, player.center_y

    def wander_target(self):
        if not self.wandering:
            self.spot = None
            return None
        if self.spot is None or math.hypot(self.spot[0] - self.center_x, self.spot[1] - self.center_y) < config.TILE / 2:
            self.spot = self.pick_spot()
        return self.spot

    def pick_spot(self):
        w, (cx, cy) = self.ai['wander'], self.cell()
        r = w['radius']
        for _ in range(w['attempts']):
            node = cx + random.randint(-r, r), cy + random.randint(-r, r)
            if self.standable(*node):
                x, y = self.node_point(node)
                if self.world.raycast(self.center_x, self.center_y, x, y) is None:
                    return x, y
        return None

    def steer(self, dt, target, extra_x=0.0, extra_y=0.0, scale=1.0):
        m = self.motion
        want_x = want_y = 0.0
        if target is not None:
            dx, dy = target[0] - self.center_x, target[1] - self.center_y
            dist = math.hypot(dx, dy)
            if dist > 0:
                speed = m['speed'] * scale * self.speed_factor() * min(1.0, dist / m['slow_radius'])
                want_x, want_y = dx / dist * speed, dy / dist * speed
        want_x, want_y = want_x + extra_x, want_y + extra_y
        vx, vy = self.velocity
        step = m['accel'] * scale * dt
        self.velocity = (move_towards(vx, want_x, step), move_towards(vy, want_y, step))
        return want_x, want_y
