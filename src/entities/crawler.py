import math, random
from engine import move_towards
from src import config
from src.entities.free_mover import FreeMover

# the block it holds on to, looked up in this order: floor, walls, ceiling
SIDES = ((0, 1), (1, 0), (-1, 0), (0, -1))
# sprite rotation that puts its feet on each side, and where its head points then
POSES = {(0, 1): (0, (1, 0)), (1, 0): (90, (0, -1)), (0, -1): (180, (-1, 0)), (-1, 0): (-90, (0, 1))}


class Crawler(FreeMover):
    """Walks on the floor, up the walls and along the ceiling of the cave; falls when it lets go."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.normal = (0, 1)
        self.trail = None

    def cell(self):
        return self.world.to_tile(self.center_x, self.center_y)

    def free(self, tx, ty):
        return not self.world.is_solid(tx, ty) and not self.world.liquids.get(tx, ty)[1]

    def side(self, tx, ty):
        solid = self.world.is_solid
        for nx, ny in SIDES:
            if solid(tx + nx, ty + ny):
                return nx, ny
        return None

    def standable(self, tx, ty):
        return self.free(tx, ty) and self.side(tx, ty) is not None

    def neighbors(self, node):
        x, y = node
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if not (dx or dy) or not self.standable(x + dx, y + dy):
                    continue
                if dx and dy:
                    # around a corner, never through the block: one of the two ways must be open
                    if not (self.free(x + dx, y) or self.free(x, y + dy)):
                        continue
                    yield (x + dx, y + dy), 1.4
                else:
                    yield (x + dx, y + dy), 1.0

    def goal(self, player):
        tx, ty = self.world.to_tile(player.center_x, player.y + player.height - 1)
        r = self.ai['goal_radius']
        nodes = [(tx + dx, ty + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)
                 if self.standable(tx + dx, ty + dy)]
        return min(nodes, key=lambda n: abs(n[0] - tx) + abs(n[1] - ty)) if nodes else None

    def node_point(self, node):
        # flush against the block it holds on to, not floating in the middle of the tile
        x, y = self.world.tile_center(*node)
        side = self.side(*node)
        if side is None:
            return x, y
        reach = (config.TILE - self.outer_rect[2]) / 2
        return x + side[0] * reach, y + side[1] * reach

    def gripping(self):
        # touching a block, or in a tile next to one (cutting a corner it lifts a pixel off the floor)
        x, y, w, h = self.outer_rect
        return self.world.rect_hits_solid(x - 1, y - 1, w + 2, h + 2) or self.side(*self.cell()) is not None

    def wander_target(self):
        if not self.wandering:
            self.trail = None
            return None
        here = self.cell()
        if not self.trail or here not in self.trail or here == self.trail[-1]:
            self.trail = self.random_walk(here)
            if len(self.trail) < 2:
                return None
        i = self.trail.index(here) if here in self.trail else 0
        return self.node_point(self.trail[min(i + 1, len(self.trail) - 1)])

    def random_walk(self, here):
        # a short walk along the surface (a straight line could take it off the wall)
        trail = [here]
        for _ in range(random.randint(2, self.ai['wander']['radius'])):
            options = [n for n, _ in self.neighbors(trail[-1]) if n not in trail]
            if not options:
                break
            trail.append(random.choice(options))
        return trail

    def update(self):
        dt = self.dt
        grip = self.dying is None and self.stun <= 0 and self.gripping()
        if not grip:
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        player, distance = self.chase(dt)
        self.stun -= dt
        if self.stun <= 0:
            self.crawl(dt, grip, player, distance)
        self.step_sounds(dt, grip and math.hypot(*self.velocity) > self.motion['turn_speed'])
        self.update_web()
        self.update_pose(grip)

    def crawl(self, dt, grip, player, distance):
        if self.windup is not None:
            target = None
        else:
            target = self.waypoint(player, distance) if player is not None else self.wander_target()
        if grip:
            self.steer(dt, target)
        elif target is not None:
            m = self.motion
            vx, vy = self.velocity
            self.velocity = (move_towards(vx, math.copysign(m['speed'], target[0] - self.center_x),
                                          m['air_accel'] * dt), vy)

    def holding(self):
        # of the blocks around it, the one it walks along: the side across its motion (going up next to a
        # wall it's already on the wall, even while its tile still touches the floor)
        tx, ty = self.cell()
        sides = [s for s in SIDES if self.world.is_solid(tx + s[0], ty + s[1])]
        if not sides:
            return None
        vx, vy = self.velocity
        if math.hypot(vx, vy) <= self.motion['turn_speed']:
            return self.normal if self.normal in sides else sides[0]
        return min(sides, key=lambda s: abs(vx * s[0] + vy * s[1]))

    def update_pose(self, grip):
        d, t = self.definition, config.TILE
        base_x, base_y = d.image_offset
        shake = self.image_offset_x - base_x
        if grip:
            side = self.holding()
            if side is not None:
                self.normal = side
        else:
            self.normal = (0, 1)
        angle, ahead = POSES[self.normal]
        self.image_rotation = angle
        vx, vy = self.velocity
        along = vx * ahead[0] + vy * ahead[1]
        if abs(along) > self.motion['turn_speed']:
            self.flip_x = along < 0
            self.facing = 1 if vx >= 0 else -1
        # the sprite's feet sit `surface_offset` px below its middle: keep them on the block it holds
        k = self.motion['surface_offset']
        iw, ih = self.image_width, self.image_height
        nx, ny = self.normal
        self.image_offset_x = self.width / 2 - iw / 2 - nx * k + shake
        self.image_offset_y = self.height / 2 - ih / 2 - ny * k
