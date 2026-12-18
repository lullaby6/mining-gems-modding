import math, random
from engine import move_towards
from src import config, content
from src.entities.free_mover import FreeMover


class Fish(FreeMover):
    """Swims only in water; leaps out to bite a player standing near the surface and falls back in.
    Stranded on land it flops towards the water and dries out."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.leap_timer = 0.0
        self.clear_top = None
        self.leap_vx = 0.0
        self.dry = 0.0
        self.flop_timer = 0.0

    def cell(self):
        return self.world.to_tile(self.center_x, self.center_y)

    def wet(self, tx, ty):
        kind, amount = self.world.liquids.get(tx, ty)
        liquid = content.liquids.by_num.get(kind)
        return (liquid is not None and not liquid.get('damage') and not self.world.is_solid(tx, ty)
                and amount >= 255 * self.ai['min_water'])

    def standable(self, tx, ty):
        return self.wet(tx, ty)

    def goal(self, player):
        # the player's own tile, or the water closest under it
        tx, ty = self.world.to_tile(player.center_x, player.center_y)
        r, down = self.ai['goal_radius'], self.ai['leap']['height'] + 1
        nodes = [(tx + dx, ty + dy) for dx in range(-r, r + 1) for dy in range(0, down + 1)
                 if self.wet(tx + dx, ty + dy)]
        return min(nodes, key=lambda n: abs(n[0] - tx) + abs(n[1] - ty)) if nodes else None

    def in_water(self):
        return self.wet(*self.cell())

    def grounded(self):
        x, y, w, h = self.outer_rect
        return self.world.rect_hits_solid(x + 1, y + h, w - 2, 1)

    def update(self):
        dt = self.dt
        water = self.in_water()
        if self.dying is not None or not water:
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        player, distance = self.chase(dt)
        self.stun -= dt
        self.leap_timer -= dt
        if water:
            self.dry = 0.0
            if self.stun <= 0 and not self.try_leap(player, distance):
                self.swim_to(dt, player, distance)
        else:
            self.update_clear()
            self.fall_back(dt)
            self.stranded(dt)
        vx = self.velocity[0]
        if abs(vx) > self.motion['turn_speed']:
            self.facing = 1 if vx > 0 else -1
            self.flip_x = self.facing < 0

    def swim_to(self, dt, player, distance):
        if self.windup is not None:
            target = None
        else:
            target = self.waypoint(player, distance) if player is not None else self.wander_target()
        if target is not None and not self.wet(*self.world.to_tile(*target)):
            # never swims out on its own: only up to the surface
            target = target[0], max(target[1], self.center_y)
        self.steer(dt, target)

    def try_leap(self, player, distance):
        leap = self.ai['leap']
        if player is None or self.leap_timer > 0 or player.liquid is not None or self.windup is not None:
            return False
        t = config.TILE
        dx, rise = player.center_x - self.center_x, self.center_y - player.center_y
        tx, ty = self.cell()
        # near the surface, the player above and within reach
        if self.wet(tx, ty - 1) or abs(dx) > leap['reach'] * t or not 0 < rise <= leap['height'] * t:
            return False
        # seen from just above the surface: from inside the pool its stone edge is in the way
        if self.world.raycast(self.center_x, ty * t - 1, player.center_x, player.center_y) is not None:
            return False
        g = self.scene.space.gravity[1]
        vy = -math.sqrt(2 * g * (rise + leap['margin']))
        # straight up until it clears the edge of its tile, then towards the player: if not, it hits the
        # stone border of the pool before leaving the water
        x, y, w, h = self.outer_rect
        climb = min(y + h - ty * t, -vy * -vy / (2 * g) - 1)
        clear = (-vy - math.sqrt(vy * vy - 2 * g * climb)) / g
        vx = dx / max(-vy / g - clear, leap['min_time'])
        self.leap_vx = max(-leap['max_speed_x'], min(leap['max_speed_x'], vx))
        self.clear_top = ty * t
        self.velocity = (0, vy)
        self.leap_timer = random.uniform(*leap['cooldown'])
        self.sound('attack')
        return True

    def update_clear(self):
        if self.clear_top is None:
            return
        x, y, w, h = self.outer_rect
        if y + h <= self.clear_top:
            self.velocity = (self.leap_vx, self.velocity[1])
            self.clear_top = None
        elif self.velocity[1] >= 0:
            self.clear_top = None  # fell back before clearing it

    def fall_back(self, dt):
        # on the way down after a leap it steers back towards the water it came from
        if self.clear_top is not None or self.velocity[1] <= 0 or self.grounded():
            return
        leap, side = self.ai['leap'], self.water_side()
        if side:
            vx, vy = self.velocity
            self.velocity = (move_towards(vx, side * leap['return_speed'], leap['air_accel'] * dt), vy)

    def stranded(self, dt):
        dry, vx = self.ai['dry'], self.velocity[0]
        if not self.grounded():
            return
        self.velocity = (move_towards(vx, 0, dry['friction'] * dt), self.velocity[1])
        self.dry += dt
        if self.dry >= dry['interval']:
            self.dry = 0.0
            self.damage(dry['damage'], ignore_invulnerability=True)
        self.flop_timer -= dt
        if self.flop_timer <= 0:
            self.flop_timer = random.uniform(*dry['flop_interval'])
            direction = self.water_side() or random.choice((-1, 1))
            self.velocity = (direction * dry['flop_x'], -dry['flop_y'])

    def water_side(self):
        tx, ty = self.cell()
        for r in range(0, self.ai['dry']['look'] + 1):
            for direction in (-1, 1):
                for dy in range(0, self.ai['leap']['height'] + 2):
                    if self.wet(tx + direction * r, ty + dy):
                        return direction if r else 0
        return 0
