import math
from engine import move_towards
from src.entities.crawler import Crawler, POSES


class Scorpion(Crawler):
    """Crawls like the spider (floor, walls and ceiling), but attacks like the hornet: backs off along the block
    it holds on to while it winds up and then charges at the player in a straight line."""

    def can_lunge(self, player, distance):
        return distance <= self.ai['lunge_range'] and self.sees(player)

    def toward(self, player):
        dx, dy = player.center_x - self.center_x, player.center_y - self.center_y
        d = math.hypot(dx, dy) or 1.0
        return dx / d, dy / d

    def on_lunge(self):
        player = getattr(self.scene, 'player', None)
        if player is None:
            return
        ux, uy = self.toward(player)
        speed = self.ai['charge']['speed']
        self.velocity = (ux * speed, uy * speed)

    def crawl(self, dt, grip, player, distance):
        if self.lunge_time > 0:
            return  # charging: keeps its momentum (in the air it falls, so the charge bends down)
        if self.windup is None or player is None:
            super().crawl(dt, grip, player, distance)
            return
        # winds up backing off along the surface it holds on to (not off it: it would let go)
        vx, vy = self.velocity
        want_x = want_y = 0.0
        if grip:
            nx, ny = self.normal
            tx, ty = -ny, nx
            ux, uy = self.toward(player)
            along = -(ux * tx + uy * ty)
            if abs(along) > self.ai['charge']['back_min']:
                back = math.copysign(self.ai['charge']['back_speed'], along)
                want_x, want_y = tx * back, ty * back
        step = self.motion['accel'] * dt
        self.velocity = (move_towards(vx, want_x, step), move_towards(vy, want_y, step))

    def update_pose(self, grip):
        super().update_pose(grip)
        player = getattr(self.scene, 'player', None)
        if self.windup is None or player is None:
            return
        # backing off it still looks at the player
        _, ahead = POSES[self.normal]
        along = (player.center_x - self.center_x) * ahead[0] + (player.center_y - self.center_y) * ahead[1]
        if along:
            self.flip_x = along < 0
