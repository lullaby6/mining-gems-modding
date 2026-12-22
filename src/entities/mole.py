import math, random
from engine import move_towards
from src import art, audio, config, fx
from src.entities.free_mover import FreeMover


class Mole(FreeMover):
    """Moves underground through the top layer of the floor (dirt flies up where it goes), following the player
    there. Right under the player it winds up and jumps out to bite; it stays out a moment (that's when it can
    be hit) and digs back in. Its body doesn't collide while it's underground (`sensor`)."""

    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.burrow = definition.burrow
        self.outside = definition.surface
        self.burrowed = False
        self.home = None
        self.out_time = 0.0
        self.trail_timer = 0.0
        self.dig_sound_timer = 0.0
        self.full_image, self.full_offset_y = self.image, self.image_offset_y
        self.peek, self.peek_time = None, 0.0

    # --- the floor layer it moves through ---

    def diggable(self, tx, ty):
        world, block = self.world, self.world.block_at(tx, ty)
        return (block is not None and block.get('solid', True) and world.can_break(tx, ty)
                and world.zone_at(tx, ty) == 'cave'
                and block.mine_time <= self.burrow['max_block_time']
                and not any(block.has_tag(tag) for tag in self.burrow.get('avoid_tags', ())))

    def standable(self, tx, ty):
        # a block of the floor: one it can dig through, with open air (and no lava) right above
        return self.diggable(tx, ty) and not self.world.is_solid(tx, ty - 1) and not self.harmful(tx, ty - 1)

    def neighbors(self, node):
        x, y = node
        for dx in (-1, 1):
            for dy in (0, -1, 1):  # the floor goes up or down a block
                if self.standable(x + dx, y + dy):
                    yield (x + dx, y + dy), 1.0 + 0.5 * abs(dy)
                    break

    def cell(self):
        if self.burrowed:
            # going up or down a step its middle crosses a block that isn't floor: it still counts as where it was
            here = self.world.to_tile(self.center_x, self.center_y)
            if self.home is None or self.standable(*here):
                self.home = here
            return self.home
        x, y, w, h = self.outer_rect
        return self.world.to_tile(x + w / 2, y + h + 1)  # out: the block under its feet

    def feet_cell(self, player):
        x, y, w, h = player.outer_rect
        return self.world.to_tile(x + w / 2, y + h + 1)

    def goal(self, player):
        tx, ty = self.feet_cell(player)
        for k in range(self.ai['max_drop'] + 1):
            if self.standable(tx, ty + k):
                return tx, ty + k
        return None

    def sees(self, player):
        # underground it hears the steps close by, and farther it notices the player from the surface right above it
        x, y = self.center_x, self.center_y
        if self.burrowed:
            if math.hypot(player.center_x - x, player.center_y - y) <= self.ai['hear_range'] * config.TILE:
                return True
            tx, ty = self.cell()
            x, y = self.world.tile_center(tx, ty - 1)
        return self.world.raycast(x, y, player.center_x, player.center_y) is None

    def can_lunge(self, player, distance):
        if not self.burrowed:
            return False
        tx, ty = self.cell()
        reach = self.burrow['emerge_range'] * config.TILE
        return self.feet_cell(player)[1] == ty and abs(player.center_x - self.center_x) <= reach

    def damage(self, amount, *args, **kwargs):
        if self.burrowed:
            return False
        return super().damage(amount, *args, **kwargs)

    # --- going in and out ---

    def set_burrowed(self, on):
        self.burrowed = on
        self.home = None
        self.shape.sensor = on
        self.visible = not on
        self.show_peek(None)
        self.tint = None  # the wind-up pulse
        self.velocity = (0.0, 0.0)
        self.fall_start = None

    def dig_in(self):
        tx, ty = self.cell()
        if not self.standable(tx, ty):
            return False
        self.set_burrowed(True)
        x, y = self.world.tile_center(tx, ty)
        self.x, self.y = x - self.width / 2, y - self.height / 2
        self.dirt_burst(tx, ty)
        return True

    def come_out(self, tx, ty):
        self.set_burrowed(False)
        x, _ = self.world.tile_center(tx, ty)
        self.x, self.y = x - self.width / 2, ty * config.TILE - self.height - self.corner
        self.out_time = random.uniform(*self.outside['time'])
        self.dirt_burst(tx, ty)

    def on_lunge(self):
        player = getattr(self.scene, 'player', None)
        if player is None or not self.burrowed:
            return
        self.come_out(*self.cell())
        direction = 1 if player.center_x >= self.center_x else -1
        c = self.ai['charge']
        self.velocity = (direction * c['speed'], -c['hop'])
        self.look(direction)
        self.sound('emerge')

    def dirt_burst(self, tx, ty):
        block = self.world.block_at(tx, ty)
        x, y = self.world.tile_center(tx, ty)
        if block is not None:
            fx.world_particles(self.scene, self.burrow['burst_particles'], x, ty * config.TILE,
                               color=block.get('particle_color'))
            sid = (block.get('sounds') or {}).get('break')
            if sid:
                fx.world_sound(self.scene, sid, x, y)

    def look(self, direction):
        self.facing = direction
        self.flip_x = direction < 0

    # --- update ---

    def update(self):
        if self.burrowed:
            self.update_burrowed(self.dt)
        else:
            self.update_outside(self.dt)

    def update_burrowed(self, dt):
        world = self.world
        if not world.rect_hits_solid(*self.outer_rect):
            # the block it was in got mined or blown up: it's out in the open
            self.set_burrowed(False)
            self.out_time = random.uniform(*self.outside['time'])
            return
        player, distance = self.chase(dt)
        if not self.burrowed:
            return  # just jumped out (on_lunge)
        if self.windup is not None:
            target = None  # holds still while it winds up: time to step away
        elif player is not None:
            target = self.dig_target(player)
        else:
            target = self.wander_target()
        self.steer(dt, target)
        self.update_trail(dt)
        self.update_peek(dt)

    def update_peek(self, dt):
        # burrow.peek: while it moves underground (or always, with "when": "always"; and while it winds up) the top
        # `fraction` of the sprite shows above the floor, bobbing `bob` px, like its back sticking out of the dirt
        p = self.burrow.get('peek')
        moving = abs(self.velocity[0]) + abs(self.velocity[1]) > self.motion['turn_speed']
        if not p or not (moving or self.windup is not None or p.get('when') == 'always'):
            self.show_peek(None)
            return
        self.peek_time += dt
        top = art.opaque_top(self.full_image)      # `fraction` of the drawn body, not of the empty canvas above it
        rows = top + max(1, round((self.full_image.get_height() - top) * p['fraction']))
        _, ty = self.top_cell()
        bob = p['bob'] if moving and int(self.peek_time * p['bob_speed']) % 2 else 0
        self.show_peek([rows, round(ty * config.TILE - rows + bob - self.y, 1)])

    def show_peek(self, peek):
        # peek = [rows, image offset y] or None; out of the ground the whole sprite is back (LAN: ProxyEntity)
        self.peek = peek
        if peek is None:
            if self.image is not self.full_image:
                self.set_image(self.full_image)
                self.image_offset_y = self.full_offset_y
            if self.burrowed:
                self.visible = False
            return
        self.set_image(art.top_rows(self.full_image, peek[0]))
        self.image_offset_y = peek[1]
        self.visible = True

    def dig_target(self, player):
        here, path = self.cell(), self.path
        if here in path:
            i = path.index(here)
            if i + 1 < len(path):
                return self.node_point(path[i + 1])
        else:
            self.repath = 0
        # end of the path: right under the player, without leaving the block it's in
        tx, ty = here
        t, margin = config.TILE, self.width / 2
        x = min(max(player.center_x, tx * t + margin), (tx + 1) * t - margin)
        return x, self.world.tile_center(tx, ty)[1]

    def wander_target(self):
        if not self.wandering:
            return None
        step = self.wander_step()
        return self.node_point(step) if step is not None else None

    def top_cell(self):
        # the block at the surface right above it (between two blocks of a step it can be in the open one)
        tx, ty = self.world.to_tile(self.center_x, self.center_y)
        solid = self.world.is_solid
        for y in (ty, ty - 1, ty + 1):
            if solid(tx, y) and not solid(tx, y - 1):
                return tx, y
        return tx, ty

    def update_trail(self, dt):
        trail = self.burrow['trail']
        moving = abs(self.velocity[0]) + abs(self.velocity[1]) > self.motion['turn_speed']
        busy = moving or self.windup is not None
        self.trail_timer -= dt
        if self.trail_timer <= 0:
            self.trail_timer = trail['windup_interval'] if self.windup is not None else \
                trail['move_interval'] if moving else trail['idle_interval']
            tx, ty = self.top_cell()
            block = self.world.block_at(tx, ty)
            fx.world_particles(self.scene, trail['particles'], self.center_x, ty * config.TILE,
                               color=block.get('particle_color') if block is not None else None)
        self.dig_sound_timer -= dt
        if busy and self.dig_sound_timer <= 0:
            self.dig_sound_timer = trail['sound_interval']
            self.sound('dig')

    def on_floor(self):
        x, y, w, h = self.outer_rect
        return self.velocity[1] >= 0 and self.world.rect_hits_solid(x + 1, y + h, w - 2, 1)

    def update_outside(self, dt):
        grounded = self.on_floor()
        if not grounded or self.dying is not None:
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.update_liquid(dt)
        self.chase(dt)
        self.stun -= dt
        self.out_time -= dt
        if self.stun > 0 or self.lunge_time > 0:
            return  # knocked back or in the middle of the bite: keeps its momentum
        if grounded and self.out_time <= 0 and self.liquid is None and self.dig_in():
            return
        # weak out in the open: it keeps away from the player until it digs back in
        player = getattr(self.scene, 'player', None)
        direction = self.facing
        if player is not None and not player.dead:
            direction = 1 if self.center_x >= player.center_x else -1
        o = self.outside
        vx, vy = self.velocity
        accel = o['accel'] if grounded else o['air_accel']
        self.velocity = (move_towards(vx, direction * o['speed'], accel * dt), vy)
        self.look(direction)
        self.step_sounds(dt, grounded and abs(vx) > self.motion['turn_speed'])
        self.update_web()
