import math, random
from src import art, audio, config, fx
from src.entities.archer import Archer
from src.entities.swordsman import Swordsman
from src.entities.walker import Walker


class Buried:
    # waits buried in the floor (`buried`): only the top `peek_rows` pixels of its head show, it doesn't move and
    # can't be hit. When a player comes within `wake_range` tiles with nothing solid in between (or it gets hurt,
    # or awaken() is called: a temple wave) it rises out of the floor shaking and throwing dirt (`rise`), hops out
    # (`hop`) and chases. With no player within `rebury.range` tiles for `rebury.delay` seconds it sinks back into
    # the floor (`rebury.time`) and waits again. LAN: the visible rows go as `peek` (ProxyEntity.apply_peek, like
    # the mole). `peek_rows` counts from the first drawn row of the image (art.opaque_top), not the canvas top
    def setup_buried(self):
        self.dormant, self.rising, self.peek = 'buried', 0.0, None
        self.full_image, self.full_offset_y = self.image, self.image_offset_y
        self.floor_y = None
        self.dirt_timer, self.alone = 0.0, 0.0

    def awaken(self):
        # comes out right away (a creature that must fight now: a temple wave)
        if self.dormant == 'buried':
            self.start_rise()

    def set_floor(self):
        # standing on the floor: where it stands and how deep it sinks (only `peek_rows` of its head stay above)
        b = self.definition.buried
        self.floor_y = self.y + self.height
        self.stand_y = self.floor_y - self.height
        peek = art.opaque_top(self.full_image) + b['peek_rows']
        self.buried_y = self.floor_y - peek - self.full_offset_y

    def bury(self):
        self.set_floor()
        self.shape.sensor = True
        self.hold(self.buried_y)

    def hold(self, y):
        self.y, self.velocity = y, (0.0, 0.0)
        rows = round(self.floor_y - (y + self.full_offset_y))
        self.show_rows(rows)

    def show_rows(self, rows):
        h = self.full_image.get_height()
        if rows >= h:
            if self.image is not self.full_image:
                self.set_image(self.full_image)
            self.image_offset_y, self.peek = self.full_offset_y, None
            self.visible = True
            return
        if rows <= 0:
            self.visible, self.peek = False, None
            return
        self.set_image(art.top_rows(self.full_image, rows))
        self.image_offset_y, self.visible = self.full_offset_y, True
        self.peek = [rows, round(self.full_offset_y, 1)]

    def start_rise(self):
        if self.floor_y is None:
            self.bury()
        b = self.definition.buried
        self.dormant, self.rising = 'rising', 0.0
        x, y = self.center_x, self.floor_y
        self.loud('emerge', x, y)
        self.loud('rise', x, y)
        fx.world_particles(self.scene, b['burst'], x, y, color=self.dirt_color())
        fx.world_shake(self.scene, x, y, b['shake'])

    def loud(self, key, x, y):
        # a sound from its definition that the LAN clients hear too
        sid = (self.definition.get('sounds') or {}).get(key)
        if sid:
            fx.world_sound(self.scene, sid, x, y)

    def dirt_color(self):
        world = self.world
        block = world.block_at(*world.to_tile(self.center_x, self.floor_y + 1))
        return block.get('particle_color') if block is not None else None

    def update_buried(self, dt):
        # True while it's still in the floor (the normal update waits)
        if self.dormant is None:
            return False
        b = self.definition.buried
        if self.floor_y is None:
            self.bury()
        if self.dormant == 'buried':
            self.hold(self.buried_y)
            self.update_hurt(dt)
            near = self.scene.nearest_player(self.center_x, self.floor_y) if hasattr(self.scene, 'nearest_player') else None
            if near is not None and not near.dead and \
                    math.hypot(near.center_x - self.center_x, near.center_y - self.floor_y) <= b['wake_range'] * config.TILE \
                    and self.world.raycast(self.center_x, self.floor_y - 2, near.center_x, near.center_y) is None:
                self.target_player = near
                self.start_rise()
            return True
        sinking = self.dormant == 'sinking'
        # rising: comes up out of the floor shaking, throwing dirt (sinking: the same, backwards)
        self.rising += dt
        k = min(1.0, self.rising / (b['rebury']['time'] if sinking else b['rise']))
        ease = k * k if sinking else 1 - (1 - k) ** 2
        a, z = (self.stand_y, self.buried_y) if sinking else (self.buried_y, self.stand_y)
        self.hold(a + (z - a) * ease)
        self.x += random.uniform(-b['jitter'], b['jitter']) * (k if sinking else 1 - k)
        self.dirt_timer -= dt
        if self.dirt_timer <= 0:
            self.dirt_timer = b['dirt_interval']
            fx.world_particles(self.scene, b['dirt'], self.center_x, self.floor_y, color=self.dirt_color())
        if sinking:
            if k >= 1:
                self.dormant = 'buried'
            return True
        if k >= 1:
            self.dormant = None
            self.shape.sensor = False
            self.show_rows(10 ** 6)
            self.aware = True
            self.velocity = (0.0, -math.sqrt(2 * self.scene.space.gravity[1] * b['hop'] * config.TILE))
        return True

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        if getattr(self, 'dormant', None) == 'buried':
            self.start_rise()       # hurt in the floor (a blast): it comes out, unhurt
            return False
        if getattr(self, 'dormant', None) in ('rising', 'sinking'):
            return False
        return super().damage(amount, source_x, knockback, ignore_invulnerability, crit, attacker)

    def update_rebury(self, dt):
        # awake, nobody near for a while, standing still on solid floor: back into the ground
        r = self.definition.buried.get('rebury')
        if not r or self.dead or self.windup is not None or not self.on_ground:
            self.alone = 0.0
            return False
        near = self.scene.nearest_player(self.center_x, self.center_y) if hasattr(self.scene, 'nearest_player') else None
        if near is not None and not near.dead and \
                math.hypot(near.center_x - self.center_x, near.center_y - self.center_y) <= r['range'] * config.TILE:
            self.alone = 0.0
            return False
        self.alone += dt
        world = self.world
        if self.alone < r['delay'] or not world.is_solid(*world.to_tile(self.center_x, self.y + self.height + 1)):
            return False
        self.start_sink()
        return True

    def start_sink(self):
        b = self.definition.buried
        self.set_floor()
        self.dormant, self.rising, self.alone = 'sinking', 0.0, 0.0
        self.shape.sensor = True
        self.aware, self.path, self.target_player = False, None, None
        self.velocity = (0.0, 0.0)
        self.loud('bury', self.center_x, self.floor_y)
        fx.world_particles(self.scene, b['burst'], self.center_x, self.floor_y, color=self.dirt_color())

    def held_pose(self):
        # its weapon stays in the floor with it
        return None if self.dormant == 'buried' else super().held_pose()

    def update(self):
        if self.update_buried(self.dt):
            return
        if self.update_rebury(self.dt):
            return
        super().update()


class Mummy(Buried, Walker):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_buried()


class MummySwordsman(Buried, Swordsman):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_buried()


class MummyArcher(Buried, Archer):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_buried()
