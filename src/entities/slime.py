import math, random
from engine import move_towards
from src import config
from src.entities.chaser import Chaser
from src.entities.entity import Entity
from src.entities.living import Living


class Slime(Chaser, Living, Entity):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        d = definition
        self.setup_health(d)
        self.setup_chase(d)
        self.light = d.get('light')
        self.hop_timer = random.uniform(*self.ai['hop_interval'])
        self.stun = 0.0
        self.facing = 1
        self.climb_top = None
        self.hop_vx = 0.0

    def on_knockback(self, seconds):
        self.stun = seconds
        self.hop_timer = max(self.hop_timer, seconds)

    def on_lunge(self):
        self.hop_timer = 0.0

    def update(self):
        dt = self.dt
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        self.update_fall(self.is_grounded())
        self.update_chase(dt)
        self.update_drag(dt)
        self.update_web()

    def update_chase(self, dt):
        player, distance = self.chase(dt)
        self.update_hop(dt, player, distance)

    def next_step(self, player, distance):
        here = self.cell()
        if player is None:
            node = self.wander_step()
            return None if node is None else (self.world.tile_center(*node)[0], here[1] - node[1])
        if self.lunging(player, distance):
            return player.center_x, 0
        path = self.path
        if len(path) > 1:
            i = path.index(here) if here in path else 0
            if i + 1 < len(path):
                nx, ny = path[i + 1]
                if ny == here[1]:
                    j = i + 1
                    while (j + 1 < len(path) and j + 1 - i <= self.ai['max_hop_tiles'] and path[j + 1][1] == here[1]
                           and path[j + 1][0] - path[j][0] == nx - here[0]):
                        j += 1
                    nx, ny = path[j]
                return self.world.tile_center(nx, ny)[0], here[1] - ny
        return player.center_x, 0

    def low_ceiling(self):
        x, y, w, h = self.outer_rect
        room, inset = self.ai['small_hop'] * config.TILE, self.ai['ceiling_inset']
        return self.world.rect_hits_solid(x + inset, y - room, w - 2 * inset, room)

    def face(self, direction):
        self.facing = direction
        self.flip_x = direction < 0

    def crawl(self, dt, player, distance):
        ai = self.ai
        vx, vy = self.velocity
        step = self.next_step(player, distance)
        dx = step[0] - self.center_x if step else 0
        direction = 0 if abs(dx) <= ai['arrive'] else 1 if dx > 0 else -1
        if direction:
            self.face(direction)
        if self.stun <= 0:
            self.velocity = (move_towards(vx, direction * ai['crawl_speed'] * self.speed_factor(), ai['crawl_accel'] * dt), vy)
        self.emit_steps(dt, direction != 0, ai['crawl_speed'])

    def update_hop(self, dt, player, distance):
        ai = self.ai
        self.stun -= dt
        if not self.is_grounded():
            if self.climb_top is not None:
                x, y, w, h = self.outer_rect
                if y + h <= self.climb_top:
                    self.velocity = (self.hop_vx, self.velocity[1])
                    self.climb_top = None
            return
        self.climb_top = None
        if self.windup is not None or self.awaking > 0:
            vx, vy = self.velocity
            self.velocity = (move_towards(vx, 0, ai['ground_decel'] * dt), vy)
            return
        if self.low_ceiling():
            self.crawl(dt, player, distance)
            return
        vx, vy = self.velocity
        if self.stun <= 0:
            self.velocity = (move_towards(vx, 0, ai['ground_decel'] * dt), vy)
        self.hop_timer -= dt
        if self.hop_timer > 0:
            return
        self.hop_timer = random.uniform(*(ai['hop_interval'] if player else ai['wander']['hop_interval']))
        step = self.next_step(player, distance)
        if step is None:
            return
        target_x, rise = step
        g, t = self.scene.space.gravity[1], config.TILE
        height = rise * t + ai['jump_margin'] if rise > 0 else ai['small_hop'] * t
        vy = -math.sqrt(2 * g * height)
        dx = target_x - self.center_x
        direction = 1 if dx > 0 else -1 if dx < 0 else self.facing
        self.face(direction)
        if rise > 0:
            x, y, w, h = self.outer_rect
            self.climb_top = y + h - rise * t
            self.hop_vx = direction * ai['climb_speed_x']
            self.velocity = (0, vy)
        else:
            airtime = 2 * -vy / g
            speed = min(ai['hop_speed_x'], max(ai['min_hop_speed_x'], abs(dx) / airtime))
            self.velocity = (direction * speed, vy)
        self.on_jump()
