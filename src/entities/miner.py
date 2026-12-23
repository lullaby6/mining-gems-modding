import math
from src import art, audio, config, content
from src.entities.player import draw_held, held_image
from src.entities.walker import Walker


class Miner(Walker):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.setup_dig()
        tool = content.items[definition.tool['item']]
        self.tool_image = held_image(tool, definition.tool['scale'])

    def setup_dig(self):
        # the digging state, also for a creature that digs its own way (the stalactite golem throws rocks instead)
        self.dig = None
        self.tunnel = None
        self.stair_dir = None
        self.digs = False
        self.searched = False
        self.dig_time = 0.0
        self.chip_timer = 0.0
        max_time = self.definition.mine['max_block_time']
        self._dig_ok = [False] * 256
        for b in content.blocks:
            if b.get('solid', True) and b.get('breakable', True) and b.mine_time <= max_time:
                self._dig_ok[b.num] = True

    def update(self):
        player = self.foe()
        self.digs = (player is not None and not player.dead and self.aware and
                     math.hypot(player.center_x - self.center_x, player.center_y - self.center_y)
                     <= self.definition.mine['range'] * config.TILE)
        super().update()
        if self.dying is None and not self.destroyed:
            self.update_dig(self.dt)

    def sees(self, player):
        return True

    def diggable(self, tx, ty):
        w = self.world
        if not (0 <= tx < w.cols and 0 <= ty < w.rows):
            return False
        if not self._dig_ok[w.grid[ty * w.cols + tx]]:
            return False
        return not w.is_border(tx, ty) and not w.locked(tx, ty)

    def neighbors(self, node):
        yield from super().neighbors(node)
        if not self.digs:
            return
        x, y = node
        solid, cost = self.world.is_solid, self.definition.mine['path_cost']
        for dx in (-1, 1):
            nx = x + dx
            if not solid(nx, y + 1):
                continue
            if self.diggable(nx, y):
                yield (nx, y), 1.0 + cost
            above = ((nx, y - 1), (x, y - 1))
            if solid(nx, y) and any(self.diggable(*tile) for tile in above) \
                    and all(not solid(*tile) or self.diggable(*tile) for tile in above):
                yield (nx, y - 1), 2.5 + cost * sum(solid(*tile) for tile in above)
        if self.diggable(x, y + 1) and solid(x, y + 2):
            yield (x, y + 1), 1.0 + cost

    def plan(self, start, goal):
        # walking first: with digging every rock cell is a step, so the search runs out of nodes (ai.max_nodes) and he'd
        # tunnel straight at the player even with a free way there. Digging only if there's no walk or it's a long detour
        if goal is None:
            return None
        self.searched = True
        digs, self.digs = self.digs, False
        walk = super().plan(start, goal)
        self.digs = digs
        direct = abs(goal[0] - start[0]) + abs(goal[1] - start[1])
        if not digs or (walk is not None and len(walk) <= direct * self.definition.mine['walk_detour'] + 1):
            return walk
        return super().plan(start, goal) or walk

    def clear_tiles(self, here, nxt):
        tiles = [nxt]
        if nxt[1] < here[1]:
            tiles.insert(0, (here[0], nxt[1]))
        return [tile for tile in tiles if self.diggable(*tile)]

    def dig_target(self, player):
        world = self.world
        here = self.cell()
        if self.path and here in self.path:
            i = self.path.index(here)
            if i + 1 < len(self.path):
                tiles = self.clear_tiles(here, self.path[i + 1])
                return tiles[0] if tiles else None
        if self.path is not None or not self.searched:
            return None
        cx, cy = here
        px, py = world.to_tile(player.center_x, player.center_y)
        dx, dy = px - cx, py - cy
        side = (1 if dx > 0 else -1) if dx else 0
        if self.stair_dir and dy < 0:
            # mine.stairs: up a staircase he can walk (headroom, then the step beside it), not a shaft; with no
            # wall in front yet he just walks on to it
            d = self.stair_dir
            order = [(cx, cy - 1), (cx + d, cy - 1)] if world.is_solid(cx + d, cy) else []
        elif abs(dy) > abs(dx):
            order = [(cx, cy - 1)] if dy < 0 else [(cx, cy + 1)]
        else:
            # sideways only: when the next tile is free he walks (and falls) there instead of digging the floor
            order = [(cx + side, cy)] + ([(cx + side, cy - 1)] if dy < 0 else [])
            if self.ai.get('safe_falls') and side and not self.safe_column(cx + side, cy):
                # the way on is a drop that would hurt: dig down here a step at a time instead of jumping
                order = [(cx, cy + 1)]
        for tile in order:
            if self.diggable(*tile):
                return tile
        return None

    def under_player(self, tile):
        # mine.spare_players: never the block a player is standing on (he could fall to his death)
        if not self.definition.mine.get('spare_players') or not hasattr(self.scene, 'all_players'):
            return False
        tx, ty = tile
        for p in self.scene.all_players(alive_only=True):
            x, y, w, h = p.outer_rect
            left, feet = self.world.to_tile(x, y + h + 1)
            if feet == ty and left <= tx <= self.world.to_tile(x + w - 1, y)[0]:
                return True
        return False

    def holds_liquid(self, tile):
        # mine.spare_liquids: never a block with a harmful liquid (lava) beside it or above it, or breaking it
        # would let the lava flow out onto him and the players
        if not self.definition.mine.get('spare_liquids'):
            return False
        tx, ty = tile
        return self.harmful(tx - 1, ty) or self.harmful(tx + 1, ty) or self.harmful(tx, ty - 1)

    def spared(self, tile):
        return self.under_player(tile) or self.holds_liquid(tile)

    def update_dig(self, dt):
        if getattr(self, 'avoiding', False):
            return
        mine = self.definition.mine
        player = self.foe()
        target = None
        self.tunnel = player if self.digs and self.path is None else None
        if self.tunnel is None:
            self.stair_dir = None
        if self.digs and self.on_ground:
            target = self.dig_target(player)
        if target is not None and self.spared(target):
            target = None
        if target != self.dig:
            self.dig, self.dig_time, self.chip_timer = target, 0.0, mine['strike_interval'] / 2
        if target is None:
            return
        block = self.world.block_at(*target)
        cx = self.cell()[0]
        self.face(1 if target[0] > cx else -1 if target[0] < cx else self.facing)
        self.dig_time += dt
        self.chip_timer -= dt
        x, y = self.world.tile_center(*target)
        if self.chip_timer <= 0:
            self.chip_timer = mine['strike_interval']
            audio.play_for(block, 'mine', x, y)
            self.scene.particles.play(block.get('mine_particles'), x, y, color=block.get('particle_color'))
        if self.dig_time >= block.mine_time * mine['time_factor']:
            self.world.break_block(*target, quiet=True, drops=False)
            self.dig, self.repath = None, 0

    def update_walk(self, dt, player, distance):
        if self.update_escape(dt):
            # getting out of lava comes before digging
            self.dig = None
            return
        if self.dig is not None:
            self.move(dt, 0)
            return
        if player is None and self.tunnel is not None and getattr(self, 'stunned', 0.0) <= 0:
            dx = self.tunnel.center_x - self.center_x
            direction = 0 if abs(dx) <= self.ai['arrive'] else 1 if dx > 0 else -1
            dy = self.tunnel.center_y - self.center_y
            stairs = self.definition.mine.get('stairs')
            if stairs and self.stair_dir is None and dy < 0 and -dy > abs(dx):
                # mostly above: first to the nearest wall where a staircase can start (open air overhead has
                # nothing to dig), then up it until he's as high as the player
                self.stair_dir = self.wall_side()
            elif self.stair_dir is not None and (not stairs or dy >= -config.TILE / 2):
                self.stair_dir = None
            if self.stair_dir is not None:
                direction = self.stair_dir  # 0: no wall he can reach to start one, he waits
                if direction and self.ai.get('safe_falls') and not self.safe_column(self.cell()[0] + direction,
                                                                                    self.cell()[1]):
                    direction = 0
            jump = (self.on_ground and direction != 0 and self.touching_wall(direction)
                    and self.ledge(*self.cell(), direction) is not None)
            self.move(dt, direction, jump)
            return
        super().update_walk(dt, player, distance)

    def wall_side(self):
        # the side with the nearest wall he can dig (two tiles high at his feet), as far as mine.stairs_scan tiles;
        # a side that runs into something he can't dig first (their treasure room's bricks) doesn't count
        cx, cy = self.cell()
        solid = self.world.is_solid
        best = None
        for side in (self.facing, -self.facing):
            for k in range(1, self.definition.mine.get('stairs_scan', 24) + 1):
                x = cx + side * k
                if solid(x, cy):
                    if self.diggable(x, cy) and (self.diggable(x, cy - 1) or not solid(x, cy - 1)):
                        if best is None or k < best[0]:
                            best = (k, side)
                    break
                if not solid(x, cy + 1):
                    break  # only along the same floor: never off a ledge to look for a wall
        return best[1] if best else 0

    def draw(self):
        if self.dying is not None or self.destroyed:
            return
        tool = self.definition.tool
        angle = tool['idle_angle']
        if self.dig is not None:
            swing = tool['swing']
            phase = self.dig_time * math.pi / self.definition.mine['strike_interval']
            angle = swing['from'] + swing['range'] * abs(math.sin(phase))
        game = self.game
        if self.dig is not None:
            block = self.world.block_at(*self.dig)
            if block is not None:
                stages = config.VISUALS['cracks']['stages']
                progress = self.dig_time / (block.mine_time * self.definition.mine['time_factor'])
                stage = min(stages, int(progress * (stages + 1)))
                if stage > 0:
                    t = config.TILE
                    game.screen.blit(art.cracks(stage), (round(self.dig[0] * t - game._ox), round(self.dig[1] * t - game._oy)))
        draw_held(game.screen, self.tool_image, self, tool['hand_offset'], angle, game._ox, game._oy)
