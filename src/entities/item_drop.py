import math, random
from engine import Sprite, lerp, move_towards, gfx
from src import art, audio, config, content, fx
from src.world.liquids import apply_physics, dominant

D = config.DROPS


class ItemDrop(Sprite):
    def __init__(self, item_id, x, y, age=0.0, launch=True, pickup_delay=None, count=1):
        item = content.items[item_id]
        size = D['size']
        self.count = max(1, int(count))
        image, ox, oy = art.stacked_item_image(item, self.count)
        super().__init__(x=x - size / 2, y=y - size / 2, z=D['z'], width=size, height=size, image=image,
                         image_width=image.get_width(), image_height=image.get_height(), tags=['item_drop'],
                         physics=dict(body='dynamic', shape='box', friction=D['friction'], fixed_rotation=True,
                                      gravity_scale=D['gravity_scale'], max_speed=D['max_speed']))
        self.item = item
        self.image_offset_x = ox
        self.base_offset_y = oy
        self.image_offset_y = oy
        self.age = age
        self.pickup_delay = D['pickup_delay'] if pickup_delay is None else pickup_delay
        self.phase = random.uniform(0, math.tau)
        self.white = None
        # lit items (a torch on the floor) keep burning: small flames and light, until they touch a liquid
        self.flames = fx.Flames(item) if item.get('flame') else None
        self.light = dict(item.drop_light) if item.get('drop_light') else None
        self.wet = False
        self.swarming = False
        self._clock = None   # the scene's sim_clock at its last update
        if launch:
            self.velocity = (random.uniform(*D['launch_x']), random.uniform(*D['launch_y']))

    def refresh_visual(self):
        image, ox, oy = art.stacked_item_image(self.item, self.count)
        self.set_image(image, image.get_width(), image.get_height())
        self.image_offset_x = ox
        self.base_offset_y = oy
        self.white = None

    def should_collide(self, other, arbiter):
        if self.swarming:
            return False
        return not ({'item_drop', 'player', 'enemy', 'npc'} & set(other.tags))

    @property
    def time_left(self):
        return D['lifetime'] - self.age

    def asleep_time(self):
        # time the world ran while this drop slept (update culling: far from every player it isn't updated)
        clock = getattr(self.scene, 'sim_clock', None)
        if clock is None or self._clock is None:
            return 0.0
        return max(0.0, clock - self._clock - self.dt)

    def update(self):
        self.age += self.dt + self.asleep_time()   # asleep it still ages, so far-off drops expire as always
        self._clock = getattr(self.scene, 'sim_clock', None)
        if self.time_left <= 0:
            self.destroy()
            return
        if self.update_liquid():
            return
        bob = D['bob']
        self.image_offset_y = self.base_offset_y - bob['pixels'] * (0.5 + 0.5 * math.sin(self.age * bob['speed'] + self.phase))
        self.update_flames()
        self.update_despawn()
        self.swarming = False
        player = getattr(self.scene, 'player', None)
        if self.age < self.pickup_delay:
            return
        if player is not None and not player.dead and player.active:
            r = D['pickup_range']
            near = (self.x - r < player.x + player.width and player.x < self.x + self.width + r and
                    self.y - r < player.y + player.height and player.y < self.y + self.height + r)
            if player.inventory.can_add(self.item.id):
                if near:
                    self.pick_up(player)
                    return
                if self.attract(player):
                    return
            elif near:
                self.scene.inventory_full()
        # in LAN host mode, remote players with Gathering Swarm also attract drops toward them
        all_players = getattr(self.scene, 'all_players', None)
        if all_players is not None:
            for other in all_players(alive_only=True):
                if other is not player and getattr(other, '_charm_gathering', None) is not None:
                    if self.attract(other):
                        return

    def attract(self, player):
        m = D['magnet']
        g = getattr(player, '_charm_gathering', None)
        rng = (g['range'] if g else m['range']) * config.TILE
        dx, dy = player.center_x - self.center_x, player.center_y - self.center_y
        dist = math.hypot(dx, dy)
        if dist <= 0 or dist > rng:
            return False
        through = bool(g and g.get('through_walls'))
        if not through and self.scene.world.raycast(self.center_x, self.center_y, player.center_x, player.center_y) is not None:
            return False
        speed = m['speed'] * (g['speed_mult'] if g else 1.0)
        accel = m['accel'] * (g['accel_mult'] if g else 1.0)
        vx, vy = self.velocity
        step = accel * self.dt
        nx = move_towards(vx, dx / dist * speed, step)
        ny = move_towards(vy, dy / dist * speed, step)
        if through:
            self.swarming = True
            ny -= self.scene.space.gravity[1] * D['gravity_scale'] * self.dt / 2
        self.velocity = (nx, ny)
        return True

    def update_liquid(self):
        found = self.scene.liquids.touching(self.x, self.y, self.width, self.height)
        for liquid in found:
            if liquid.call_first('on_item_touch', self):
                return True
        liquid, depth = dominant(found)
        self.wet = self.wet or liquid is not None
        if liquid is not None and depth >= liquid.physics['min_depth']:
            apply_physics(self, liquid, self.dt, self.scene.space.gravity[1] * D['gravity_scale'],
                          max_rise=liquid.physics['max_rise'])
        return False

    def update_flames(self):
        if self.flames is None:
            return
        if self.wet:
            self.flames, self.light = None, None
            return
        dx, dy = self.item.flame['at']
        k = self.width / art.item_image(self.item).get_width()
        self.flames.update(self.scene, self.dt, 0.0,
                           (self.center_x + dx * k, self.center_y + (self.image_offset_y - self.base_offset_y) + dy * k))

    def warning(self):
        return max(0.0, 1 - self.time_left / D['despawn']['warning'])

    def update_despawn(self):
        k = self.warning()
        self.image_alpha = round(255 * lerp(1, D['despawn']['fade_to'], k))

    def blinking(self):
        k = self.warning()
        if not k:
            return False
        speed = lerp(*D['despawn']['blink_speed'], k)
        return math.sin(self.age * speed * math.tau) > 0

    def draw(self):
        if not self.blinking():
            return
        if self.white is None:
            self.white = gfx.silhouette(self.drawing_image_surface())
        self.white.set_alpha(round(D['despawn']['blink_alpha'] * self.image_alpha / 255))
        g = self.game
        self.game.screen.blit(self.white, (round(self.x + self.image_offset_x - g._ox),
                                           round(self.y + self.image_offset_y - g._oy)))

    def drawing_image_surface(self):
        return self.image

    def pick_up(self, player):
        added = player.give(self.item.id, self.count)
        if added <= 0:
            return
        fx_em = getattr(self.scene, 'particles', None)
        if fx_em is not None:
            fx_em.play(D['pickup_particles'], self.center_x, self.center_y, color=self.item.get('particle_color'))
        self.count -= added
        if self.count <= 0:
            self.destroy()
        else:
            self.refresh_visual()

    def to_save(self):
        row = [self.item.id, round(self.center_x, 2), round(self.center_y, 2), round(self.age + self.asleep_time(), 2)]
        if self.count > 1:
            row.append(self.count)
        return row
