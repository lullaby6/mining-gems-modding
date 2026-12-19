import math
from engine import Sprite
from src import art, audio, config


class Boomerang(Sprite):
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(1.0, 0.0), owner=None):
        d = definition
        w, h = d.size
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=art.image(d.image),
                         image_width=w, image_height=h, tags=list(dict.fromkeys(['thrown', *d.tags])))
        self.definition, self.world, self.owner = d, world, owner
        length = math.hypot(*velocity) or 1.0
        self.dir = (velocity[0] / length, velocity[1] / length)
        # it goes out slowing down evenly and stops after `range` tiles, then flies back to whoever threw it
        self.speed = d.speed
        self.decel = d.speed ** 2 / (2 * d.range * config.TILE)
        self.back = False
        self.hit = set()            # creatures already hit on this pass (once going out, once coming back)
        self.age, self.whoosh = 0.0, 0.0
        self.spin_dir = 1 if self.dir[0] >= 0 else -1
        self.surface, self.angle, self.image_alpha = art.image(d.image), 0.0, 0

    # for the LAN proxy and the hand: `vx` says which side it flies to
    @property
    def vx(self):
        return self.dir[0] * self.speed

    def draw_hires(self):
        if self.visible:
            art.blit_rotated(self.scene, self.surface, self.width / self.surface.get_width(), self.center_x,
                             self.center_y, self.angle)

    def update(self):
        d, dt, owner = self.definition, self.dt, self.owner
        self.age += dt
        if owner is None or getattr(owner, 'destroyed', False) or getattr(owner, 'dead', False) or self.age >= d.life:
            self.finish()
            return
        self.angle = (self.angle - d.spin * dt * self.spin_dir) % 360
        self.whoosh -= dt
        if self.whoosh <= 0:
            self.whoosh = d.whoosh_interval
            audio.play_for(d, 'whoosh', self.center_x, self.center_y)
        if not self.back:
            self.speed -= self.decel * dt
            if self.speed <= 0:
                self.turn()
                return
            dist = self.speed * dt
            steps = max(1, math.ceil(dist / (config.TILE / 4)))
            for _ in range(steps):
                self.x += self.dir[0] * dist / steps
                self.y += self.dir[1] * dist / steps
                if self.hit_wall():
                    return
                self.hit_targets()
            return
        # coming back it goes through blocks, so it never gets lost
        self.speed = min(d.return_speed, self.speed + d.return_accel * dt)
        dx, dy = owner.center_x - self.center_x, owner.center_y - self.center_y
        dist = math.hypot(dx, dy)
        if dist <= d.catch_range + max(owner.width, owner.height) / 2:
            audio.play_for(d, 'catch', self.center_x, self.center_y)
            self.finish()
            return
        step = min(dist, self.speed * dt)
        self.dir = (dx / dist, dy / dist)
        self.x += self.dir[0] * step
        self.y += self.dir[1] * step
        self.hit_targets()

    def turn(self):
        self.back, self.speed = True, 0.0
        self.hit.clear()

    def hit_wall(self):
        if not self.world.is_solid(*self.world.to_tile(self.center_x, self.center_y)):
            return False
        d = self.definition
        self.x -= self.dir[0] * config.TILE / 4
        self.y -= self.dir[1] * config.TILE / 4
        tx, ty = self.world.to_tile(self.center_x + self.dir[0] * config.TILE / 2,
                                    self.center_y + self.dir[1] * config.TILE / 2)
        block = self.world.block_at(tx, ty)
        fx = getattr(self.scene, 'particles', None)
        if fx is not None and block is not None:
            fx.play(d.get('wall_particles'), self.center_x, self.center_y, count=2, color=block.get('particle_color'))
        audio.play_for(d, 'wall', self.center_x, self.center_y)
        self.turn()
        return True

    def targets(self):
        # what a player throws only hurts creatures
        enemies = getattr(self.scene, 'enemies', None)
        return enemies() if enemies else []

    def hit_targets(self):
        x, y, w, h = self.x, self.y, self.width, self.height
        d = self.definition
        for o in self.targets():
            if o is self.owner or o.dead or o.destroyed or id(o) in self.hit or getattr(o, 'burrowed', False):
                continue
            ox, oy, ow, oh = o.outer_rect
            if x < ox + ow and ox < x + w and y < oy + oh and oy < y + h:
                self.hit.add(id(o))
                if o.damage(d.damage, self.center_x - math.copysign(1, self.dir[0] or 1), d.knockback,
                            attacker=self.owner):
                    o.emit_hit(d.get('hit_particles'))

    def finish(self):
        # the item goes back to the hand: the local player clears it, a LAN teammate gets told by the host
        owner, item = self.owner, self.definition.item
        if owner is not None and not getattr(owner, 'destroyed', False):
            if hasattr(owner, 'boomerang_back'):
                owner.boomerang_back(self, item)
            elif getattr(self.scene, 'is_net_host', lambda: False)() and hasattr(owner, 'pid'):
                self.scene.net.server.send(owner.pid, {'t': 'boomerang_back', 'item': item})
        self.destroy()
