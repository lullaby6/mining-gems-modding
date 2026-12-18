import math, random
from collections import deque
from src import config
from src.entities.free_mover import FreeMover


class Bat(FreeMover):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.phase = random.uniform(0, math.tau)
        self.sway_phase = random.uniform(0, math.tau)
        self.lost = 0.0
        self.roost = None
        self.flap_timer = 0.0
        self.hanging = world is not None and self.can_hang(*self.cell())
        self.update_pose()

    def cell(self):
        return self.world.to_tile(self.center_x, self.center_y)

    def standable(self, tx, ty):
        return not self.world.is_solid(tx, ty) and not self.world.liquids.get(tx, ty)[1]

    def can_hang(self, tx, ty):
        return self.standable(tx, ty) and self.world.is_solid(tx, ty - 1)

    def goal(self, player):
        node = self.world.to_tile(player.center_x, player.center_y)
        return node if self.standable(*node) else None

    def on_knockback(self, seconds):
        super().on_knockback(seconds)
        self.hanging = False

    def on_damaged(self, amount):
        self.hanging = False

    def update(self):
        dt = self.dt
        if self.dying is not None:
            self.flip_y = False
            self.image_scale_x = self.image_scale_y = 1
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        player, distance = self.chase(dt)
        self.stun -= dt
        if self.hanging and not self.can_hang(*self.cell()):
            self.hanging = False
            self.lost = 0.0
        if player is not None:
            self.hanging = False
            self.lost = 0.0
            self.roost = None
        if self.hanging:
            self.velocity = (0, 0)
        elif self.stun <= 0:
            if self.windup is not None:
                target = None
            else:
                target = self.waypoint(player, distance) if player is not None else self.idle_target(dt)
            self.fly(dt, target)
        self.update_web()
        self.update_pose()

    def idle_target(self, dt):
        self.lost += dt
        if self.lost >= self.motion['roost_after']:
            return self.roost_target()
        return self.wander_target()

    def find_roost(self):
        start = self.cell()
        x, y = start
        column = [start]
        for _ in range(self.motion['roost_reach']):
            if self.can_hang(x, y):
                return column
            if not self.standable(x, y - 1):
                break
            y -= 1
            column.append((x, y))
        came, queue = {start: None}, deque([start])
        while queue and len(came) <= self.ai['max_nodes']:
            node = queue.popleft()
            if self.can_hang(*node):
                path = []
                while node is not None:
                    path.append(node)
                    node = came[node]
                return path[::-1]
            for nxt, _ in self.neighbors(node):
                if nxt not in came:
                    came[nxt] = node
                    queue.append(nxt)
        return None

    def roost_target(self):
        if self.roost is None:
            self.roost = self.find_roost() or []
        here = self.cell()
        if here not in self.roost:
            self.roost, self.lost = None, 0.0
            return None
        i = self.roost.index(here)
        if i + 1 < len(self.roost):
            return self.node_point(self.roost[i + 1])
        t = config.TILE
        x, y = here[0] * t + t / 2, here[1] * t + self.corner + self.height / 2
        near = self.motion['perch_distance']
        if abs(x - self.center_x) <= near and abs(y - self.center_y) <= near:
            self.hang(*here)
            return None
        return x, y

    def hang(self, tx, ty):
        t = config.TILE
        self.x, self.y = tx * t + (t - self.width) / 2, ty * t + self.corner
        self.velocity = (0, 0)
        self.hanging = True
        self.roost, self.spot, self.lost = None, None, 0.0

    def fly(self, dt, target):
        m, now = self.motion, self.game.time
        self.phase += dt * m['flap_speed']
        self.flap_timer -= dt
        if self.flap_timer <= 0:
            self.flap_timer = random.uniform(*self.definition.flap_sound_interval)
            self.sound('flap')
        sway_x = m['sway'] * math.sin(now * m['sway_speed'] + self.sway_phase)
        sway_y = m['sway'] * math.sin(now * m['sway_speed'] * 1.618 + self.sway_phase) + m['bob'] * math.sin(self.phase)
        want_x, _ = self.steer(dt, target, sway_x, sway_y)
        if abs(want_x) > m['turn_speed']:
            self.facing = 1 if want_x > 0 else -1
            self.flip_x = self.facing < 0

    def update_pose(self):
        m = self.motion
        self.flip_y = self.hanging
        self.image_scale_x = m['hang_fold'] if self.hanging else 1
        self.image_scale_y = 1 if self.hanging else 1 - m['flap_squash'] * (0.5 + 0.5 * math.cos(self.phase))
