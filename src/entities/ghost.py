import math, random
from src import config
from src.entities.free_mover import FreeMover


class Ghost(FreeMover):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.phase = random.uniform(0, math.tau)
        self.image_alpha = self.motion['alpha']

    def cell(self):
        return self.world.to_tile(self.center_x, self.center_y)

    def standable(self, tx, ty):
        return True

    def sees(self, player):
        return True

    def goal(self, player):
        return self.world.to_tile(player.center_x, player.center_y)

    def pick_spot(self):
        r = self.ai['wander']['radius']
        cx, cy = self.cell()
        return self.node_point((cx + random.randint(-r, r), cy + random.randint(-r, r)))

    def can_lunge(self, player, distance):
        return distance <= self.ai['lunge_range'] and self.aligned(player)

    # it only attacks from the side, at the player's height (ai.align.height blocks up or down): coming from below
    # it would hit from inside the rock, where it can't be hit back
    def aligned(self, player):
        return abs(self.center_y - player.center_y) <= self.ai['align']['height'] * config.TILE

    def contact_ready(self, player):
        return self.aligned(player)

    def align_point(self, player):
        # beside the player at their height (ai.align.side blocks away), on its own side unless that one is rock
        world, side = self.world, self.ai['align']['side'] * config.TILE
        sides = (1, -1) if self.center_x >= player.center_x else (-1, 1)
        for s in sides:
            x = player.center_x + s * side
            if not world.is_solid(*world.to_tile(x, player.center_y)):
                return x, player.center_y
        return player.center_x + sides[0] * side, player.center_y

    def update(self):
        dt = self.dt
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        player, distance = self.chase(dt)
        self.stun -= dt
        if self.stun > 0:
            return
        m = self.motion
        self.phase += dt * m['bob_speed']
        if self.windup is not None:
            target, bob = None, 0.0
        elif player is not None and self.aligned(player):
            target, bob = (player.center_x, player.center_y), 0.0
        elif player is not None:
            target, bob = self.align_point(player), m['chase_bob'] * math.sin(self.phase)
        else:
            target, bob = self.wander_target(), m['idle_bob'] * math.sin(self.phase)
        want_x, _ = self.steer(dt, target, 0.0, bob)
        if abs(want_x) > m['turn_speed']:
            self.facing = 1 if want_x > 0 else -1
            self.flip_x = self.facing < 0
