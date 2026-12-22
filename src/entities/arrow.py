import math, random
from engine import Sprite, move_towards
from src import art, audio, config, hooks
from src.entities import melee


class Arrow(Sprite):
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), owner=None, gravity_scale=None, damage=None):
        d = definition
        w, h = d.size
        img = art.entity_custom_image(d, art.image(d.image))
        super().__init__(x=x - w / 2, y=y - h / 2, z=d.get('z', 6), width=w, height=h, image=img,
                         image_width=w, image_height=h, tags=list(dict.fromkeys(['arrow', *d.tags])))
        self.definition, self.world, self.owner = d, world, owner
        self.hit_damage = d.damage if damage is None else damage
        self.vx, self.vy = velocity
        self.age = 0.0
        self.gravity_scale = d.gravity_scale if gravity_scale is None else gravity_scale
        self.stuck = None
        # host: the creature it's stuck in (offset from its center and direction, as when it faced `host_facing`);
        # an arrow that hit a creature can't be picked up anymore
        self.host, self.host_offset, self.host_dir, self.host_facing = None, (0.0, 0.0), (1.0, 0.0), 1
        self.spent = False
        # one that bounced off a creature (`on_hit: "bounce"`, the dagger) doesn't hurt anymore but can be picked up
        self.harmless = False
        # sent back with a parry: it breaks a block with `parry_break` (an arrow trap) when it hits one
        self.parried = False
        # `spin` (the shuriken): it turns as it flies; with `spin` or the `hires` tag it's drawn rotated at window
        # resolution, so a bigger `size` than its image (the dagger, as big as in the hand) keeps its pixels
        self.angle = 0.0
        self.hires = bool(d.get('spin')) or 'hires' in d.tags
        if self.hires:
            self.surface, self.image_alpha = img, 0
        if not d.get('spin'):
            self.point()

    def draw_hires(self):
        if self.hires and self.visible:
            art.blit_rotated(self.scene, self.surface, self.width / self.surface.get_width(), self.center_x,
                             self.center_y, self.angle)

    def point(self):
        if self.definition.get('spin'):
            self.angle = (self.angle - self.definition.spin * self.dt * (1 if self.vx >= 0 else -1)) % 360
        elif self.vx or self.vy:
            self.aim(math.atan2(self.vy, self.vx))

    def aim(self, direction):
        angle = -math.degrees(direction) - self.definition.image_angle
        if self.hires:
            self.angle = angle % 360
        else:
            self.rotation = angle

    def tip(self):
        speed = math.hypot(self.vx, self.vy) or 1.0
        k = self.definition.tip
        return self.center_x + self.vx / speed * k, self.center_y + self.vy / speed * k

    def update(self):
        d, dt = self.definition, self.dt
        self.age += dt
        if self.host is not None:
            self.update_host(d)
            return
        if self.stuck is not None:
            self.update_stuck(d)
            return
        if self.age >= d.flight_life:
            self.destroy()
            return
        liquid = self.world.liquids.at_point(self.center_x, self.center_y)
        if liquid is not None and liquid.get('burns_items'):
            self.burn(liquid)
            return
        gravity = self.scene.space.gravity[1] * self.gravity_scale
        if liquid is not None:
            water = d.water
            self.vx = move_towards(self.vx, 0.0, abs(self.vx) * water['drag'] * dt + 1)
            self.vy = move_towards(self.vy, water['sink_speed'], abs(self.vy - water['sink_speed']) * water['turn'] * dt + 1)
        else:
            self.vy = min(d.max_fall, self.vy + gravity * dt)
        slow = self.world.slow_at(self.center_x - 1, self.center_y - 1, 2, 2)
        if slow is not None:
            web = d.web
            self.vx = move_towards(self.vx, 0.0, abs(self.vx) * web['drag'] * dt + 1)
            self.vy = min(slow['max_fall'], move_towards(self.vy, 0.0, abs(self.vy) * web['drag'] * dt + 1) + gravity * dt)
        self.point()
        steps = max(1, math.ceil(math.hypot(self.vx, self.vy) * dt / (config.TILE / 4)))
        for _ in range(steps):
            self.x += self.vx * dt / steps
            self.y += self.vy * dt / steps
            # one that fell off a creature doesn't hurt anyone anymore
            if (not self.spent and not self.harmless and self.hit_target()) or self.hit_wall():
                return

    def hit_wall(self):
        tx, ty = self.world.to_tile(*self.tip())
        if not self.world.is_solid(tx, ty):
            return False
        block = self.world.block_at(tx, ty)
        if self.parried and block is not None and block.get('parry_break') and self.world.can_break(tx, ty) \
                and not getattr(self.scene, 'is_net_client', lambda: False)():
            self.world.break_block(tx, ty)
            self.destroy()
            return True
        speed = math.hypot(self.vx, self.vy) or 1.0
        back = self.definition.tip - self.definition.embed
        x, y = self.tip()
        while self.world.is_solid(*self.world.to_tile(x, y)) and back < self.definition.tip + 8:
            x -= self.vx / speed
            y -= self.vy / speed
            back += 1
        self.x -= self.vx / speed * (back - self.definition.embed)
        self.y -= self.vy / speed * (back - self.definition.embed)
        self.stuck, self.age = (tx, ty), 0.0
        audio.play_for(self.definition, 'stick', self.center_x, self.center_y)
        fx =getattr(self.scene, 'particles', None)
        if fx is not None and block is not None:
            fx.play(self.definition.get('stick_particles'), *self.tip(), count=2, color=block.get('particle_color'))
        return True

    def targets(self):
        # what a player or ally throws or shoots only hurts creatures
        owner_tags = set(getattr(self.owner, 'tags', ()))
        if {'player', 'ally'} & owner_tags:
            found = []
        elif hasattr(self.scene, 'all_combat_targets'):
            found = self.scene.all_combat_targets()
        else:
            player = getattr(self.scene, 'player', None)
            found = [player] if player is not None else []
        enemies = getattr(self.scene, 'enemies', None)
        return found + (enemies() if enemies else [])

    def hit_target(self):
        x, y, w, h = self.x, self.y, self.width, self.height
        for o in self.targets():
            if o is self.owner or o.dead or o.destroyed or melee.allied(self.owner, o):
                continue
            ox, oy, ow, oh = o.outer_rect
            if x < ox + ow and ox < x + w and y < oy + oh and oy < y + h:
                d = self.definition
                hurt = o.damage(self.hit_damage, self.center_x - math.copysign(1, self.vx or 1), d.knockback,
                                attacker=self.owner)
                if hurt:
                    o.emit_hit(d.get('hit_particles'))
                    d.call('on_hit', self, o, self.hit_damage, False)
                    hooks.emit('projectile_hit', self, o, self.hit_damage, False)
                if d.get('on_hit') == 'bounce':
                    self.bounce(d)
                    return True
                if hurt:
                    if not o.dead:
                        self.stick_in(o)
                        return True
                self.destroy()
                return True
        return False

    def bounce(self, d):
        # it bounces back off the creature and falls: it lands stuck in the floor and can be picked up again
        b = d.bounce
        self.vx = -math.copysign(random.uniform(*b['speed']), self.vx or 1)
        self.vy = -random.uniform(*b['lift'])
        self.gravity_scale, self.harmless, self.age = b['gravity_scale'], True, 0.0
        audio.play_for(d, 'bounce', self.center_x, self.center_y)

    def deflect(self, attacker, angle):
        # parried (combat.projectile_parry): flies off where the swing pointed, a bit faster, and now it's the attacker's, so it
        # only hurts creatures (and its owner can pick it up once it sticks)
        if self.stuck is not None or self.host is not None or self.spent or self.harmless:
            return False
        p = config.COMBAT['projectile_parry']
        speed = max(p['min_speed'], math.hypot(self.vx, self.vy) * p['speed'])
        self.vx, self.vy = math.cos(angle) * speed, math.sin(angle) * speed
        self.owner, self.age, self.parried = attacker, 0.0, True
        self.point()
        scene = self.scene
        melee.parry_fx(scene, self.center_x, self.center_y)
        if getattr(scene, 'is_net_host', lambda: False)():
            scene.net.server.broadcast({'t': 'fx', 'k': 'parry', 'x': round(self.center_x, 1),
                                        'y': round(self.center_y, 1)})
        hooks.emit('projectile_parried', attacker, self, scene)
        return True

    def stick_in(self, host):
        # it stays stuck in the creature, `in_creature.depth` px in, until `in_creature.time` or the creature dies
        d = self.definition
        speed = math.hypot(self.vx, self.vy) or 1.0
        dx, dy = self.vx / speed, self.vy / speed
        depth = d.in_creature['depth']
        self.x += dx * depth
        self.y += dy * depth
        self.host, self.spent, self.age = host, True, 0.0
        self.host_offset = (self.center_x - host.center_x, self.center_y - host.center_y)
        self.host_dir, self.host_facing = (dx, dy), getattr(host, 'facing', 1)

    def update_host(self, d):
        host = self.host
        if host.destroyed or host.dead or self.age >= d.in_creature['time']:
            self.drop_off(d)
            return
        (ox, oy), (dx, dy) = self.host_offset, self.host_dir
        if getattr(host, 'facing', 1) != self.host_facing:
            ox, dx = -ox, -dx
        # the creature moves after this, in the physics step: count that step in so it doesn't trail behind
        vx, vy = getattr(host, 'velocity', (0.0, 0.0))
        self.x = host.center_x + vx * self.dt + ox - self.width / 2
        self.y = host.center_y + vy * self.dt + oy - self.height / 2
        if not d.get('spin'):
            self.aim(math.atan2(dy, dx))

    def drop_off(self, d=None):
        # it falls off: flies again with a small hop, and lands stuck in the floor (it can't be picked up)
        fall = (d or self.definition).in_creature['fall']
        self.host, self.age = None, 0.0
        self.vx = random.uniform(-1, 1) * fall['speed'][0]
        self.vy = -fall['speed'][1]
        self.gravity_scale = fall['gravity_scale']

    def pickable(self, player):
        return self.stuck is not None and not self.spent and self.owner is player and not player.dead

    def update_pickup(self, d):
        # only whoever threw it picks it up: a LAN teammate gets it from the host (`grant_item`)
        player = self.owner
        if player is None or getattr(player, 'destroyed', False) or not self.pickable(player):
            return False
        r = d.pickup['range']
        px, py, pw, ph = player.outer_rect
        if not (self.x - r < px + pw and px < self.x + self.width + r and
                self.y - r < py + ph and py < self.y + self.height + r):
            return False
        if hasattr(player, 'give'):
            if not player.give(d.pickup['item']):
                return False
        elif getattr(self.scene, 'is_net_host', lambda: False)() and hasattr(player, 'pid'):
            self.scene.net.server.send(player.pid, {'t': 'grant_item', 'item': d.pickup['item'], 'count': 1})
        else:
            return False
        fx = getattr(self.scene, 'particles', None)
        if fx is not None:
            fx.play(d.pickup.get('particles'), self.center_x, self.center_y)
        self.destroy()
        return True

    def burn(self, liquid):
        audio.play_for(self.definition, 'burn', self.center_x, self.center_y)
        fx = getattr(self.scene, 'particles', None)
        if fx is not None:
            fx.play(liquid.get('burn_particles'), self.center_x, self.center_y)
        self.destroy()

    def update_stuck(self, d):
        if not self.world.is_solid(*self.stuck):
            self.stuck, self.age, self.vx, self.vy = None, 0.0, 0.0, 0.0
            self.gravity_scale = d.gravity_scale
            return
        if self.update_pickup(d):
            return
        left = (d.stuck_life if not self.spent else d.in_creature['floor_life']) - self.age
        if left <= 0:
            self.destroy()
            return
        blink = d.blink
        self.visible = left > blink['last'] or int(left * blink['speed']) % 2 == 0
