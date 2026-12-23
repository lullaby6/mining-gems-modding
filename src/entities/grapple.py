import math, random
import numpy as np
import pymunk
from src import art, audio, config, pixel_fx
from engine import gfx


class Grapple:
    """The grappling hook while it's out: thrown in an arc that lands on the mouse (like the dynamite, with the same
    preview), it sticks in the first solid block and holds the player with a rope (a pymunk SlideJoint, so the
    physics swings it). Values in the item's `grapple`."""
    def __init__(self, player, item):
        self.player, self.item, self.spec = player, item, item.grapple
        self.x, self.y = player.center_x, player.center_y
        self.vx, self.vy = player.launch_velocity(self.spec)
        self.heading = math.degrees(math.atan2(-self.vy, self.vx))
        self.state = 'fly'
        self.length = 0.0
        self.joint = None
        self.tile = None
        self.tired = 0.0
        self.dust = 0.0
        self.jump_climb = False
        self.last_tap = None
        self.last_down = None

    @classmethod
    def restore(cls, player, item, data):
        # a hook that was stuck when the game was saved, stuck again in the same spot with the same rope
        hook = cls(player, item)
        hook.x, hook.y, hook.tile = data['x'], data['y'], tuple(data['tile'])
        hook.state, hook.length = 'stuck', min(hook.max_length(), max(hook.min_length(), data['length']))
        hook.heading = math.degrees(math.atan2(-(hook.y - player.center_y), hook.x - player.center_x))
        hook.attach()
        return hook

    def to_save(self):
        # only a stuck hook is saved: flying or coming back, it loads already in the hand
        if self.state != 'stuck':
            return None
        return dict(item=self.item.id, x=round(self.x, 2), y=round(self.y, 2), tile=list(self.tile),
                    length=round(self.length, 2))

    @property
    def done(self):
        return self.state == 'done'

    def hand(self):
        p, (hx, hy) = self.player, self.spec['hand']
        return p.center_x + hx * p.facing, p.center_y + hy

    def max_length(self):
        return self.spec['max_length'] * config.TILE

    def min_length(self):
        return self.spec['min_length'] * config.TILE

    def update(self, dt):
        p = self.player
        if p.death_time is not None or p.destroyed:
            return self.remove()
        if self.state == 'fly':
            self.fly(dt)
        elif self.state == 'stuck':
            self.hold(dt)
        elif self.state == 'back':
            self.reel_back(dt)

    def fly(self, dt):
        # same integration as the preview (Player.trajectory), in short steps so it can't pass through a corner
        world, s = self.player.world, self.spec
        self.vy += s['gravity'] * dt
        self.heading = math.degrees(math.atan2(-self.vy, self.vx))
        travel = math.hypot(self.vx, self.vy) * dt
        n = max(1, math.ceil(travel / s['step']))
        for _ in range(n):
            self.x += self.vx * dt / n
            self.y += self.vy * dt / n
            tile = world.to_tile(self.x, self.y)
            if world.is_solid(*tile):
                return self.stick(tile)
            hx, hy = self.hand()
            if math.hypot(self.x - hx, self.y - hy) > self.max_length():
                return self.retract()

    def stick(self, tile):
        p = self.player
        self.state, self.tile = 'stuck', tile
        self.length = min(self.max_length(), max(self.min_length(), math.hypot(self.x - p.center_x, self.y - p.center_y)))
        c = p.controls
        self.jump_climb = bool(c is not None and p.game.has_input(p.scene) and p.game.input.key(c['jump']))
        self.attach()
        audio.play_for(self.item, 'stick', self.x, self.y)

    def attach(self):
        p = self.player
        self.joint = pymunk.SlideJoint(p.body, p.scene.space.static_body, (0, 0), (self.x, self.y), 0, self.length)
        p.scene.space.add(self.joint)

    def detach(self):
        if self.joint is not None:
            space = self.joint.a.space
            if space is not None:
                space.remove(self.joint)
            self.joint = None
        self.player.air_accel = self.player.base_air_accel

    def hold(self, dt):
        p, s, inp, c = self.player, self.spec, self.player.game.input, self.player.controls
        if not p.world.is_solid(*self.tile) or p.hang is not None:
            return self.retract()
        if self.joint is None or self.joint.a is not p.body:
            self.detach()
            self.attach()
        dist = math.hypot(self.x - p.center_x, self.y - p.center_y)
        airborne = not p.on_ground
        if airborne and dist < self.length:
            # swinging closer takes up the slack: the rope never sags
            self.length = max(self.min_length(), dist)
        if c is not None and p.game.has_input(p.scene):
            jump_held = inp.key(c['jump'])
            if airborne and inp.key_pressed(c['jump']) and not p.jumped_this_frame:
                # in the air the jump key climbs the rope; tapping it twice within grapple.double_tap seconds
                # jumps off it instead: keeps the swing and adds a jump
                now = p.game.time
                if self.last_tap is not None and now - self.last_tap <= s['double_tap']:
                    vx, vy = p.velocity
                    p.velocity = (vx, min(vy, -p.jump_speed * s['jump_boost']))
                    p.on_jump()
                    return self.retract()
                self.last_tap = now
                self.jump_climb = True
            if inp.key_pressed(c['down']):
                # tapping down twice within grapple.double_tap seconds lets go of the rope without jumping
                now = p.game.time
                if self.last_down is not None and now - self.last_down <= s['double_tap']:
                    return self.retract()
                self.last_down = now
            if not jump_held:
                self.jump_climb = False
            elif not airborne or p.jumped_this_frame:
                self.jump_climb = True
            if inp.key(c['down']):
                self.length = min(self.max_length(), self.length + s['reel_speed'] * dt)
            elif inp.key(config.CONTROLS['sneak']):
                self.shorten(s['reel_speed'] * dt, dist)
            elif airborne and self.jump_climb and jump_held:
                self.shorten(s.get('climb_speed', s['reel_speed']) * dt, dist)
        else:
            self.jump_climb = False
        self.joint.max = self.length
        if self.update_grip(dt, airborne):
            return
        if airborne and dist >= self.length - s['taut']:
            # hanging from the rope isn't falling: lowering yourself with S doesn't add up into fall damage
            p.fall_start = p.y
        # a swing isn't damped by the air control, which would brake it to a stop
        p.air_accel = s['air_accel'] if airborne else p.base_air_accel

    def shorten(self, amount, dist):
        # the rope is only pulled in up to climb_lead px ahead of where the player really is: if a block stops them,
        # it stops shortening, instead of the joint dragging the body into the block
        self.length = max(self.min_length(), dist - self.spec['climb_lead'], self.length - amount)

    def update_grip(self, dt, airborne):
        # hanging in the air spends the player's stamina (a full bar lasts grip.time seconds; on the ground it
        # refills like after running): near the end the hook trembles, slides out of the block dropping dust,
        # and finally pops out
        p, g = self.player, self.spec['grip']
        if airborne and p.tire(g['time'], dt):
            self.pop()
            return True
        self.tired = p.tiredness(g['tired_at']) if airborne else 0.0
        if self.tired:
            p.image_offset_x = p.definition.image_offset[0] + random.choice((-1, 0, 1)) * g['tremble']
            self.dust -= dt
            if self.dust <= 0:
                lo, hi = g['dust_interval']
                self.dust = lo + (hi - lo) * self.tired
                self.particles(g['dust'], 1 + round(self.tired * 2), 90, g['dust_angle'])
        return False

    def particles(self, effect, count, base, spread):
        emitter, block = getattr(self.player.scene, 'particles', None), self.player.world.block_at(*self.tile)
        if emitter is not None:
            emitter.play(effect, self.x, self.y, count=count, angle=(base - spread, base + spread),
                         color=block.get('particle_color') if block is not None else None)

    def pop(self):
        p, g = self.player, self.spec['grip']
        self.particles(g['pop'], None, self.heading + 180, g['pop_angle'])
        audio.play_for(self.item, 'release', self.x, self.y)
        p.squash = list(g['squash'])
        p.image_offset_x = p.definition.image_offset[0]
        self.tired = 0.0
        self.jump_climb = False
        self.detach()
        self.state = 'back'

    def retract(self):
        if self.state == 'stuck':
            audio.play_for(self.item, 'release', self.x, self.y)
            self.player.image_offset_x = self.player.definition.image_offset[0]
        self.tired = 0.0
        self.jump_climb = False
        self.detach()
        self.state = 'back'

    def reel_back(self, dt):
        hx, hy = self.hand()
        dx, dy = hx - self.x, hy - self.y
        d = math.hypot(dx, dy)
        move = self.spec['retract_speed'] * dt
        if d <= move:
            audio.play_for(self.item, 'catch', hx, hy)
            return self.remove()
        self.x += dx / d * move
        self.y += dy / d * move

    def remove(self):
        self.jump_climb = False
        self.detach()
        self.state = 'done'

    def draw(self):
        # the rope in world pixels (a brown line between two dark ones), then the hook rotated: flying, along its
        # velocity; stuck or reeled back, in line with the rope (head away from the hand, so it comes back upside down)
        p, s = self.player, self.spec
        scene, game, scale = p.scene, p.game, s['scale']
        if self.state != 'fly':
            hx, hy = self.hand()
            if math.hypot(self.x - hx, self.y - hy) > 1:
                self.heading = math.degrees(math.atan2(-(self.y - hy), self.x - hx))
        # a tired grip shakes the hook and pulls it out of the block
        g = s['grip']
        angle = self.heading - s['hook_angle'] + random.uniform(-1, 1) * g['tremble_angle'] * self.tired
        back = s['hook_back'] * scale + g['slip'] * self.tired
        # pulled back along its heading so only the tip goes into the block
        h = math.radians(self.heading)
        cx, cy = self.x - math.cos(h) * back, self.y + math.sin(h) * back
        tx, ty = art.spun(angle, *s['hook_tail'])
        self.draw_rope(game, scene, *self.hand(), cx + tx * scale, cy + ty * scale)
        art.blit_rotated(scene, art.image(s['hook_image']), scale, cx, cy, angle)

    def draw_rope(self, game, scene, x0, y0, x1, y1):
        # the rope's world pixels (a line with a 1 px outline, shaded by the light every light_every pixels) go into
        # one small image drawn on the world grid: one draw however long it is (a fill per pixel cost thousands of
        # calls a frame with a long rope, very slow on the GPU backends)
        s = self.spec
        n = max(1, int(max(abs(x1 - x0), abs(y1 - y0))))
        k = np.arange(n + 1)
        xs = np.floor(x0 + (x1 - x0) * k / n).astype(np.int64)
        ys = np.floor(y0 + (y1 - y0) * k / n).astype(np.int64)
        keep = np.ones(n + 1, bool)
        keep[1:] = (xs[1:] != xs[:-1]) | (ys[1:] != ys[:-1])
        xs, ys = xs[keep], ys[keep]
        lighting, every = getattr(scene, 'lighting', None), s['light_every']
        if lighting is not None:
            light = np.array([lighting.color_at(px, py) for px, py in zip(xs[::every], ys[::every])], np.int64)
            light = np.repeat(light, every, axis=0)[:len(xs)]
        else:
            light = np.full((len(xs), 3), 255, np.int64)
        ox, oy = int(xs.min()) - 1, int(ys.min()) - 1
        surf = gfx.new((int(xs.max()) - ox + 2, int(ys.max()) - oy + 2))
        rgb, alpha = gfx.pixels_rgb(surf), gfx.pixels_alpha(surf)
        lx, ly = xs - ox, ys - oy
        outline = np.array(s['rope_outline'][:3], np.int64) * light // 255
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                rgb[lx + dx, ly + dy] = outline
                alpha[lx + dx, ly + dy] = 255
        rgb[lx, ly] = np.array(s['rope_color'][:3], np.int64) * light // 255
        del rgb, alpha
        pixel_fx.blit(game, surf, ox, oy)
