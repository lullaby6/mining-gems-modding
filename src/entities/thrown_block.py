import math
from engine import Sprite
from src import art, audio, config, content, fx


class ThrownBlock(Sprite):
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), owner=None):
        d = definition
        w, h = d.size
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=art.image(d.image),
                         image_width=w, image_height=h, tags=list(dict.fromkeys(['thrown', *d.tags])))
        self.definition, self.world = d, world
        self.vx, self.vy = velocity
        self.age = 0.0
        self.block = content.blocks[d.places]
        self.light = dict(self.block.light) if self.block.get('light') else None
        # drawn rotated at window resolution (draw_hires), like the dynamite
        self.surface, self.angle, self.image_alpha = art.image(d.image), 0.0, 0
        self.flames = fx.Flames(d)

    def draw_hires(self):
        art.blit_rotated(self.scene, self.surface, self.width / self.surface.get_width(), self.center_x,
                         self.center_y, self.angle)

    def flame_point(self):
        dx, dy = art.spun(self.angle, *self.definition.flame_at)
        k = self.width / self.surface.get_width()
        return self.center_x + dx * k, self.center_y + dy * k

    def update(self):
        d, dt = self.definition, self.dt
        self.age += dt
        if self.age >= d.flight_life or self.world.liquids.at_point(self.center_x, self.center_y) is not None:
            self.drop()
            return
        self.vy = min(d.max_fall, self.vy + self.scene.space.gravity[1] * d.gravity_scale * dt)
        self.angle = (self.angle - d.spin * dt * (1 if self.vx >= 0 else -1)) % 360
        self.flames.update(self.scene, dt, math.hypot(self.vx, self.vy), self.flame_point())
        steps = max(1, math.ceil(math.hypot(self.vx, self.vy) * dt / (config.TILE / 4)))
        hw, hh = self.width / 2, self.height / 2
        for _ in range(steps):
            # hitting a wall or the ceiling it slides down; it's only placed when it lands on solid ground
            nx = self.x + self.vx * dt / steps
            if self.blocked(nx + hw, self.y + hh):
                self.vx = 0.0
                nx = self.x
            ny = self.y + self.vy * dt / steps
            if self.blocked(nx + hw, ny + hh):
                if self.vy > 0:
                    self.x = nx
                    self.land()
                    return
                self.vy = 0.0
                ny = self.y
            self.x, self.y = nx, ny

    def blocked(self, x, y):
        return self.world.is_solid(*self.world.to_tile(x, y))

    def land(self):
        world = self.world
        tx, ty = world.to_tile(self.center_x, self.center_y)
        if (world.get(tx, ty) != world.EMPTY or self.scene.liquids.get(tx, ty)[1] > 0
                or not world.can_rest_on(self.block, tx, ty + 1)):
            self.drop()
            return
        tile = tx, ty
        world.set(*tile, self.block.num)
        audio.play_for(content.items[self.definition.item], 'use', *world.tile_center(*tile))
        self.destroy()

    def drop(self):
        # in the middle of the (never solid) tile it ended in: next to a wall, an item spawned at its
        # corner started half inside the block and the physics pushed it anywhere, even through the floor
        add = getattr(self.scene, 'add_drop', None)
        if add is not None:
            add(self.definition.item, *self.world.tile_center(*self.world.to_tile(self.center_x, self.center_y)),
                launch=False)
        self.destroy()
