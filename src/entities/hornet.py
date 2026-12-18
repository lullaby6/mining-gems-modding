import math, random
from engine import move_towards
from src import config
from src.entities.free_mover import FreeMover


class Hornet(FreeMover):
    """Flies up to `ai.hover` tiles from the player, backs off a little and charges in a straight line."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.phase = random.uniform(0, math.tau)

    def cell(self):
        return self.world.to_tile(self.center_x, self.center_y)

    def standable(self, tx, ty):
        return not self.world.is_solid(tx, ty) and not self.world.liquids.get(tx, ty)[1]

    def goal(self, player):
        node = self.world.to_tile(player.center_x, player.center_y)
        return node if self.standable(*node) else None

    def can_lunge(self, player, distance):
        return distance <= self.ai['lunge_range'] and self.sees(player)

    def away(self, player):
        dx, dy = self.center_x - player.center_x, self.center_y - player.center_y
        d = math.hypot(dx, dy) or 1.0
        return dx / d, dy / d

    def on_lunge(self):
        player = getattr(self.scene, 'player', None)
        if player is None:
            return
        ux, uy = self.away(player)
        speed = self.ai['charge']['speed']
        self.velocity = (-ux * speed, -uy * speed)
        self.look(-ux)

    def look(self, dx):
        if abs(dx) > 0.05:
            self.facing = 1 if dx > 0 else -1
            self.flip_x = self.facing < 0

    def hover_point(self, player, distance):
        # in sight and close: hold `hover` tiles away from the player instead of flying into it
        if distance > self.ai['hover'] + self.ai['hover_slack'] or not self.sees(player):
            return self.waypoint(player, distance)
        ux, uy = self.away(player)
        r = self.ai['hover'] * config.TILE
        return player.center_x + ux * r, player.center_y + uy * r

    def update(self):
        dt = self.dt
        if self.dying is not None:
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        player, distance = self.chase(dt)
        self.stun -= dt
        m, c = self.motion, self.ai['charge']
        self.phase += dt * m['bob_speed']
        if self.stun > 0 or self.lunge_time > 0:
            pass  # knocked back or charging: keeps its momentum
        elif self.windup is not None and player is not None:
            # winds up backing off a little
            ux, uy = self.away(player)
            vx, vy = self.velocity
            step = m['accel'] * dt
            self.velocity = (move_towards(vx, ux * c['back_speed'], step), move_towards(vy, uy * c['back_speed'], step))
            self.look(-ux)
        else:
            target = self.hover_point(player, distance) if player is not None else self.wander_target()
            want_x, _ = self.steer(dt, target, 0.0, m['bob'] * math.sin(self.phase))
            if player is not None:
                self.look(player.center_x - self.center_x)
            elif abs(want_x) > m['turn_speed']:
                self.look(want_x)
        self.update_web()
