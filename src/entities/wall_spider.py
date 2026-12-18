import math
from engine import move_towards
from src import config
from src.entities.free_mover import FreeMover


class WallSpider(FreeMover):
    # walks on the background walls; its pathfinding nodes are `ai.node_tiles` tiles wide (the giant one, 2)
    @property
    def span(self):
        return self.ai.get('node_tiles', 1)

    def cell(self):
        t, n = config.TILE, self.span
        return round(self.center_x / t - n / 2), round(self.center_y / t - n / 2)

    def node_point(self, node):
        t, n = config.TILE, self.span
        return (node[0] + n / 2) * t, (node[1] + n / 2) * t

    def standable(self, tx, ty):
        world, n = self.world, self.span
        for x in range(tx, tx + n):
            for y in range(ty, ty + n):
                if world.is_solid(x, y) or not world.get_wall(x, y) or world.liquids.get(x, y)[1]:
                    return False
        return True

    def goal(self, player):
        tx, ty = self.world.to_tile(player.center_x, player.center_y)
        n = self.span
        nodes = [(nx, ny) for nx in range(tx - n + 1, tx + 1) for ny in range(ty - n + 1, ty + 1) if self.standable(nx, ny)]
        if not nodes:
            return None
        return min(nodes, key=lambda n: math.hypot(self.node_point(n)[0] - player.center_x,
                                                   self.node_point(n)[1] - player.center_y))

    def gripping(self):
        return bool(self.world.get_wall(*self.world.to_tile(self.center_x, self.center_y)))

    def update(self):
        dt = self.dt
        grip = self.gripping()
        if self.dying is not None or not grip:
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        player, distance = self.chase(dt)
        self.stun -= dt
        if self.stun > 0:
            return
        if self.windup is not None:
            target = None
        else:
            target = self.waypoint(player, distance) if player is not None else self.wander_target()
        self.step_sounds(dt, grip and math.hypot(*self.velocity) > self.motion['turn_speed'])
        if grip:
            self.face(*self.steer(dt, target))
        elif target is not None:
            m = self.motion
            vx, vy = self.velocity
            dx = target[0] - self.center_x
            self.velocity = (move_towards(vx, math.copysign(m['speed'], dx), m['accel'] * dt), vy)
            self.face(vx, 0)

    def face(self, vx, vy):
        m = self.motion
        if math.hypot(vx, vy) > m['turn_speed']:
            angle = -math.degrees(math.atan2(vx, -vy))
            self.image_rotation = round(angle / m['turn_step']) * m['turn_step']
            self.facing = 1 if vx >= 0 else -1
