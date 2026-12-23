import math
from engine import Sprite
from src import art, audio, config, hooks
from src.entities import melee


class ThrownRock(Sprite):
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), owner=None, damage=None, breaker=None):
        d = definition
        w, h = d.size
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=art.image(d.image),
                         image_width=w, image_height=h, tags=list(dict.fromkeys(['thrown', *d.tags])))
        self.definition, self.world, self.owner = d, world, owner
        self.hit_damage = d.damage if damage is None else damage     # what shoots it (the slingshot) can set it
        self.vx, self.vy = velocity
        # breaker(tx, ty): whether the block it hits breaks (the stalactite golem digs its way with its rocks)
        self.breaker = breaker
        self.parried = False        # knocked back by a player: it flies straight where the swing sent it
        self.age = 0.0
        self.surface, self.angle, self.image_alpha = art.image(d.image), 0.0, 0

    def draw_hires(self):
        art.blit_rotated(self.scene, self.surface, self.width / self.surface.get_width(), self.center_x,
                         self.center_y, self.angle)

    def update(self):
        d, dt = self.definition, self.dt
        self.age += dt
        if self.age >= d.flight_life:
            self.destroy()
            return
        if not self.parried:
            self.vy = min(d.max_fall, self.vy + self.scene.space.gravity[1] * d.gravity_scale * dt)
        self.angle = (self.angle - d.spin * dt * (1 if self.vx >= 0 else -1)) % 360
        steps = max(1, math.ceil(math.hypot(self.vx, self.vy) * dt / (config.TILE / 4)))
        for _ in range(steps):
            self.x += self.vx * dt / steps
            self.y += self.vy * dt / steps
            if self.hit_target() or self.hit_wall():
                return

    def targets(self):
        player = getattr(self.scene, 'player', None)
        # what a player throws or shoots only hurts creatures
        found = [player] if player is not None and 'player' not in getattr(self.owner, 'tags', ()) else []
        enemies = getattr(self.scene, 'enemies', None)
        return found + (enemies() if enemies else [])

    def hit_target(self):
        x, y, w, h = self.x, self.y, self.width, self.height
        for o in self.targets():
            if o is self.owner or o.dead or o.destroyed or getattr(o, 'burrowed', False) or melee.allied(self.owner, o):
                continue
            ox, oy, ow, oh = o.outer_rect
            if x < ox + ow and ox < x + w and y < oy + oh and oy < y + h:
                d = self.definition
                if o.damage(self.hit_damage, self.center_x - math.copysign(1, self.vx or 1), d.knockback,
                            attacker=self.owner):
                    o.emit_hit(d.get('hit_particles'))
                self.shatter()
                return True
        return False

    def deflect(self, attacker, angle):
        # parried (only a rock with the `combat.projectile_parry.tag` tag, the stalactite golem's): with
        # `parry_breaks` the swing just smashes it where it was; otherwise it flies off straight where the swing
        # pointed, a bit faster, and now it's the attacker's: it hurts creatures and digs nothing
        scene = self.scene
        melee.parry_fx(scene, self.center_x, self.center_y)
        if getattr(scene, 'is_net_host', lambda: False)():
            scene.net.server.broadcast({'t': 'fx', 'k': 'parry', 'x': round(self.center_x, 1), 'y': round(self.center_y, 1)})
        hooks.emit('projectile_parried', attacker, self, scene)
        if self.definition.get('parry_breaks'):
            self.shatter()
            return True
        p = config.COMBAT['projectile_parry']
        speed = max(p['min_speed'], math.hypot(self.vx, self.vy) * p['speed'])
        self.vx, self.vy = math.cos(angle) * speed, math.sin(angle) * speed
        self.owner, self.breaker, self.age, self.parried = attacker, None, 0.0, True
        return True

    def hit_wall(self):
        tile = self.world.to_tile(self.center_x, self.center_y)
        if not self.world.is_solid(*tile):
            return False
        if self.breaker is not None and self.breaker(*tile):
            self.world.break_block(*tile, quiet=True, drops=False)
        self.shatter()
        return True

    def shatter(self):
        d = self.definition
        fx = getattr(self.scene, 'particles', None)
        if fx is not None:
            fx.play(d.get('break_particles'), self.center_x, self.center_y, color=d.get('particle_color'))
        audio.play_for(d, 'break', self.center_x, self.center_y)
        self.destroy()
