from engine import Sprite, clamp
from src import audio, config

F = config.FALLING_BLOCKS


class FallingBlock(Sprite):
    def __init__(self, world, block, tx, ty, damage=None):
        t = config.TILE
        super().__init__(x=tx * t, y=ty * t, z=F['z'], width=t, height=t,
                         image=world.tile_image(tx, ty, block.num),
                         tags=['falling_block'])
        self.world, self.block, self.tx = world, block, tx
        self.start_row = ty
        self.start_y = self.y   # where it began to fall (falls.min_drop)
        self.vy = 0.0
        self.damage_amount = damage
        world.falling.append(self)

    def on_destroy(self):
        if self in self.world.falling:
            self.world.falling.remove(self)

    @property
    def row(self):
        return int(self.y // config.TILE)

    def floor_y(self):
        below = [o.y for o in self.world.falling if o is not self and o.tx == self.tx and o.y > self.y]
        return min(below) - config.TILE if below else float('inf')

    def update(self):
        world, t, dt = self.world, config.TILE, self.dt
        liquid = world.liquids.at_point(self.center_x, self.center_y)
        if liquid is not None:
            self.start_row = self.row
            if liquid.id in self.block.falls.get('break_in', []):
                self.shatter(self.row)
                return
        gravity = self.scene.space.gravity[1]
        if liquid is None:
            self.vy = min(F['max_speed'], self.vy + gravity * dt)
        else:
            p = liquid.physics
            self.vy += gravity * p['gravity'] * dt
            if self.vy > p['max_fall']:
                self.vy = max(p['max_fall'], self.vy - p['brake'] * dt)
        if self.crush():
            return
        move, floor = self.vy * dt, self.floor_y()
        while move > 0:
            step = min(move, t / 2)
            move -= step
            self.y += step
            if self.y >= floor:
                self.y = floor
                return
            row = self.row
            if world.get(self.tx, row + 1) != world.EMPTY:
                self.y = row * t
                self.land(row)
                return

    def crush(self):
        rules = F['damage']
        fixed = self.block.falls.get('damage') if self.damage_amount is None else self.damage_amount
        if fixed == 0:
            return False
        if fixed is None and self.vy < rules['min_speed']:
            return False
        # with min_drop (rock, pot) it only hurts after falling more than that many blocks
        drop = self.block.falls.get('min_drop')
        if drop is not None and self.y - self.start_y <= drop * config.TILE:
            return False
        # every creature it lands on takes the same damage (players, enemies, hired miners: falling_blocks.damage.tags)
        spatial, area = self.scene.spatial, (self.x, self.y, self.width, self.height)
        lo, hi = rules['range']
        amount = fixed if fixed is not None else clamp(round(self.vy * rules['per_speed']), lo, hi)
        hit, seen = False, set()
        for tag in rules['tags']:
            for o in spatial(tag).query(*area):
                if (id(o) in seen or o.destroyed or 'proxy' in o.tags
                        or getattr(o, 'dead', True) or not callable(getattr(o, 'damage', None))):
                    continue
                # `immune` to the falling block's tags (the stone golem and the stalactites): it falls on past
                if callable(getattr(o, 'immune_to', None)) and o.immune_to(self.block.tags):
                    continue
                seen.add(id(o))
                x, y, w, h = o.outer_rect
                if x < self.x + self.width and self.x < x + w and y < self.y + self.height and self.y < y + h:
                    o.damage(amount, self.center_x, rules['knockback'])
                    hit = True
        if hit:
            self.shatter(self.row)
        return hit

    def land(self, row):
        rules, world = self.block.falls, self.world
        if row - self.start_row > rules.get('break_height', float('inf')):
            self.shatter(row)
            return
        while row > 0 and world.get(self.tx, row) != world.EMPTY:
            row -= 1
        if not world.has_support(self.tx, row, self.block):   # a stalactite can't rest on the floor
            self.shatter(row)
            return
        self.destroy()
        world.set(self.tx, row, self.block.num)
        audio.play_for(self.block, 'land', *world.tile_center(self.tx, row))

    def shatter(self, row):
        self.destroy()
        self.world.shatter(self.block, self.tx, row)

    def to_save(self):
        return [self.tx, self.row, self.block.id]
