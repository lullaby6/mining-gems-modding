import math
from engine import GameObject, Sprite
from src import art, audio, config, fx
from src.entities.item_drop import ItemDrop
from src.entities.living import Living


class Flash(GameObject):
    saveable = False

    def __init__(self, x, y, spec):
        super().__init__(x=x, y=y, width=1, height=1, color=None)
        self.spec, self.left = spec, spec['duration']
        self.update_light()

    def update_light(self):
        s = self.spec
        self.light = dict(radius=s['radius'], color=tuple(s['color']),
                          intensity=s['intensity'] * max(0.0, self.left / s['duration']))

    def update(self):
        self.left -= self.dt
        if self.left <= 0:
            self.destroy()
            return
        self.update_light()


class Dynamite(Sprite):
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), owner=None):
        d = definition
        w, h = d.size
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=art.image(d.image), tags=list(dict.fromkeys(['dynamite', *d.tags])),
                         physics=dict(body='dynamic', shape='box', friction=d.friction, fixed_rotation=True,
                                      gravity_scale=d.gravity_scale))
        self.definition, self.world, self.owner = d, world, owner
        self.velocity = self.last_velocity = velocity
        self.fuse = d.fuse
        self.spark = 0.0
        self.light = dict(d.light)
        # drawn rotated at window resolution (draw_hires): rotating the low-res sprite breaks its pixels
        self.surface, self.angle, self.image_alpha = self.image, 0.0, 0
        self.flames = fx.Flames(d)
        # sticky dynamite (`stick`): the block it got stuck to, and where; it falls again if that block breaks
        self.anchor, self.stuck_at = None, None

    def draw_hires(self):
        art.blit_rotated(self.scene, self.surface, self.width / self.surface.get_width(), self.center_x,
                         self.center_y, self.angle)

    def fuse_tip(self):
        dx, dy = art.spun(self.angle, *self.definition.fuse_tip)
        k = self.width / self.surface.get_width()
        return self.center_x + dx * k, self.center_y + dy * k

    def should_collide(self, other, arbiter):
        return not ({'item_drop', 'player', 'enemy', 'npc', 'dynamite'} & set(other.tags))

    def bounce(self):
        b = self.definition.bounce
        (px, py), (vx, vy) = self.last_velocity, self.velocity
        stopped = lambda now, before: abs(before) >= b['min_speed'] and abs(now) < abs(before) * b['stop_ratio']
        if stopped(vx, px):
            vx = -px * b['wall']
        if stopped(vy, py):
            vy = -py * (b['floor'] if py > 0 else b['wall'])
            if abs(vy) < b['min_speed']:
                vy = 0.0
        self.velocity = self.last_velocity = (vx, vy)
        return vx, vy

    def stick_tile(self, sides, probe):
        # the physics leaves a small gap against the tile edge, so probe a few pixels beyond the body
        for side in sides:
            for gap in range(1, probe + 1):
                reach = (self.width / 2 + gap, self.height / 2 + gap)
                tile = self.world.to_tile(self.center_x + side[0] * reach[0], self.center_y + side[1] * reach[1])
                if self.world.is_solid(*tile):
                    return tile, side, reach
        return None

    def update_stick(self):
        d = self.definition
        if self.anchor is not None:
            if self.world.is_solid(*self.anchor):
                self.velocity = self.last_velocity = (0.0, 0.0)
                if (self.x, self.y) != self.stuck_at:
                    self.set_position(*self.stuck_at)
                return True
            self.anchor = None
            return False
        s = d.stick
        (px, py), (vx, vy) = self.last_velocity, self.velocity
        stopped = lambda now, before: abs(before) >= s['min_speed'] and abs(now) < abs(before) * s['stop_ratio']
        # both axes can stop on the same frame (friction against a ceiling also kills vx): try every stopped side
        sides = [(math.copysign(1, px), 0)] if stopped(vx, px) else []
        if stopped(vy, py):
            sides.insert(0 if abs(py) >= abs(px) else 1, (0, math.copysign(1, py)))
        if not sides and self.is_grounded():
            sides = [(0, 1)]
        found = self.stick_tile(sides, s.get('probe', 6))
        if not found:
            return False
        tile, side, reach = found
        self.anchor, self.stuck_at = tile, (self.x, self.y)
        self.velocity = self.last_velocity = (0.0, 0.0)
        block = self.world.block_at(*tile)
        self.scene.particles.play(s.get('particles'), self.center_x + side[0] * reach[0],
                                  self.center_y + side[1] * reach[1], color=block.get('particle_color') if block else None)
        audio.play_for(d, 'stick', self.center_x, self.center_y)
        return True

    def update(self):
        d, dt = self.definition, self.dt
        if d.get('stick') and self.update_stick():
            self.update_fuse(d, dt, 0.0)
            return
        vx, vy = self.bounce()
        # only on the floor: at the top of the arc vy is also ~0, and slowing it there made it land short and low
        grounded = abs(vy) < d.rest_speed and self.is_grounded()
        if grounded:
            vx *= max(0.0, 1 - d.roll_damping * dt)
            self.velocity = (vx, vy)
        self.angle = (self.angle - d.spin * dt * max(-1.0, min(1.0, vx / d.spin_speed))) % 360
        if grounded and abs(vx) < d.settle['below']:
            # resting: it lies down straight (nearest 90°) instead of staying tilted
            target = round(self.angle / 90) * 90
            step = d.settle['speed'] * dt
            self.angle = (target if abs(target - self.angle) <= step
                          else self.angle + step * (1 if target > self.angle else -1)) % 360
        self.update_fuse(d, dt, math.hypot(vx, vy))

    def update_fuse(self, d, dt, speed):
        tip = self.fuse_tip()
        self.spark -= dt
        if self.spark <= 0:
            self.spark = d.spark_interval
            self.scene.particles.play(d.spark_particles, *tip)
        self.flames.update(self.scene, dt, speed, tip)
        self.fuse -= dt
        if self.fuse <= 0:
            self.explode()

    def push_velocity(self, o, cx, cy):
        p, t = self.definition.push, config.TILE
        dx, dy = o.center_x - cx, o.center_y - cy
        dist = math.hypot(dx, dy)
        k = 1 - dist / (p['range'] * t)
        if k <= 0 or getattr(o, 'anchor', None) is not None:
            return None  # a stuck sticky dynamite stays put
        nx, ny = (dx / dist, dy / dist) if dist > 1e-3 else (0.0, -1.0)
        speed = p['speed'][0] + (p['speed'][1] - p['speed'][0]) * k
        if isinstance(o, Living):
            speed *= o.definition.get('knockback_taken', 1)
        return nx * speed, ny * speed - p['lift'] * k

    def blast_teammate(self, o, cx, cy):
        # LAN host: a teammate (RemotePlayer) simulates their own body, so the blast is sent to them: at most
        # player_damage, the same push and (player_safe_fall) a landing that doesn't hurt; a dynamite jump works too
        d, net = self.definition, self.scene.net
        if o.dead or math.hypot(o.center_x - cx, o.center_y - cy) > d.radius * config.TILE + max(o.width, o.height) / 2:
            return
        v = self.push_velocity(o, cx, cy)
        net.server.send(o.pid, {'t': 'blast', 'dmg': int(min(d.damage, d.get('player_damage', d.damage))),
                                'sx': round(cx, 1), 'v': None if v is None else [round(v[0], 1), round(v[1], 1)],
                                'sf': bool(d.get('player_safe_fall'))})

    def push(self, o, cx, cy):
        v = self.push_velocity(o, cx, cy)
        if v is None:
            return
        o.velocity = v
        if isinstance(o, Dynamite):
            o.last_velocity = o.velocity

    def explode(self):
        d, world, scene, t = self.definition, self.world, self.scene, config.TILE
        cx, cy = self.center_x, self.center_y
        self.destroy()
        r = d.radius
        ctx, cty = world.to_tile(cx, cy)
        n = math.ceil(r)
        for ty in range(cty - n, cty + n + 1):
            for tx in range(ctx - n, ctx + n + 1):
                if math.hypot(tx - ctx, ty - cty) > r or not world.can_break(tx, ty):
                    continue
                block = world.block_at(tx, ty)
                if block is not None and block.mine_time <= d.max_block_time:
                    world.break_block(tx, ty, quiet=True)
        for o in list(scene.game_objects.values()):
            if o.destroyed or o is self:
                continue
            reach = max(o.width, o.height) / 2
            if isinstance(o, Living) and not o.dead and math.hypot(o.center_x - cx, o.center_y - cy) <= r * t + reach:
                player = o.has_tag('player')
                # a player takes at most player_damage (a dynamite jump costs 1 heart) and, with player_safe_fall,
                # the landing after the blast doesn't hurt
                o.damage(min(d.damage, d.get('player_damage', d.damage)) if player else d.damage, cx, tuple(d.knockback),
                         ignore_invulnerability=True, attacker=self.owner)
                if player and d.get('player_safe_fall'):
                    o.safe_fall = True
            if isinstance(o, (Living, ItemDrop, Dynamite)) and not getattr(o, 'dead', False):
                self.push(o, cx, cy)
            elif hasattr(o, 'pid') and o.has_tag('player') and scene.is_net_host() and scene.net.server is not None:
                self.blast_teammate(o, cx, cy)
        scene.particles.play(d.particles, cx, cy)
        scene.add(Flash(cx, cy, d.flash))
        fx.shake(scene.game.camera, **d.shake)
        fx.hit_stop(scene.game, d.hit_stop)
        audio.play_for(d, 'explode', cx, cy)
