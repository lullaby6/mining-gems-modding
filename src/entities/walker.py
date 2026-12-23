import math
from engine import PlatformerBody
from src import config
from src.entities import jumps
from src.entities.chaser import Chaser
from src.entities.entity import entity_image
from src.entities.living import Living
from src.entities.player import MOVEMENT


class Walker(Chaser, Living, PlatformerBody):
    def __init__(self, definition, x, y, world=None):
        d = definition
        w, h = d.size
        ox, oy = d.image_offset
        super().__init__(x=x, y=y, z=d.get('z', 5), width=w, height=h, image=entity_image(d),
                         image_offset_x=ox, image_offset_y=oy, tags=[d.id] + list(d.get('tags', [])),
                         jump_height=d.jump_height * config.TILE, **{k: d.data[k] for k in MOVEMENT if k in d.data})
        self.definition = d
        self.world = world
        self.base_run_speed = self.run_speed
        self.light = d.get('light')
        self.setup_health(d)
        self.setup_chase(d)
        self.up = False
        self.vaulting = 0.0
        self.leap_to, self.leap_air = None, False
        self.leaps = {}
        self.climb_ignore = 0.0
        self._jump_entries = None
        self.escape_to, self.escape_timer = None, 0.0

    def on_knockback(self, seconds):
        self.stun(seconds)

    def touching_wall(self, direction):
        x, y, w, h = self.outer_rect
        i = self.wall_probe_inset
        return self.world.rect_hits_solid(x + direction, y + i, w, h - 2 * i)

    def blocker(self, direction):
        probe = config.COMBAT['vault']['probe']
        x, y, w, h = self.outer_rect
        for o in self.scene.spatial('enemy').query(x - probe, y, w + 2 * probe, h):
            if o.destroyed or o is self or o.dead or getattr(o, 'hanging', False):
                continue
            ox, oy, ow, oh = o.outer_rect
            gap = ox - (x + w) if direction > 0 else x - (ox + ow)
            if -w < gap <= probe and min(y + h, oy + oh) > max(y, oy):
                return o
        return None

    def vault_target(self, direction):
        # the creature in the way, if it's slower and there's room to hop over it
        o = self.blocker(direction)
        if o is None or getattr(o, 'vaulting', 0) > 0:
            return None
        ratio = config.COMBAT['vault']['speed_ratio']
        if o.velocity[0] * direction >= self.run_speed * ratio:
            return None
        x, y, w, h = self.outer_rect
        oy = o.outer_rect[1]
        return None if self.world.rect_hits_solid(x, oy - h - 1, w, h) else o

    def over_gap(self, direction, margin=0):
        x, y, w, h = self.outer_rect
        front = x + w + 1 + margin if direction > 0 else x - 1 - margin
        return not self.world.is_solid(*self.world.to_tile(front, y + h + 1))

    def update(self):
        dt = self.dt
        self.vaulting = max(0.0, self.vaulting - dt)
        self.climb_ignore = max(0.0, self.climb_ignore - dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        self.run_speed = self.base_run_speed * self.speed_factor()
        self.update_liquid(dt)
        self.update_fall(self.on_ground)
        player, distance = self.chase(dt)
        if not self.update_avoid(dt):
            self.update_walk(dt, player, distance)
        if self.swimming():
            self.swim(dt, self.up, False)
        self.update_web()
        self.emit_steps(dt, self.update_bob(), self.run_speed)

    def danger(self):
        # ai.avoid: the nearest object with one of avoid.tags (a lit dynamite) within avoid.radius tiles
        av = self.ai.get('avoid')
        if not av or self.scene is None or not hasattr(self.scene, 'spatial'):
            return None
        cx, cy, r = self.center_x, self.center_y, av['radius'] * config.TILE
        best, best_d = None, r
        for tag in av['tags']:
            for o in self.scene.spatial(tag).near(cx, cy, r):
                d = math.hypot(o.center_x - cx, o.center_y - cy)
                if not o.destroyed and d <= best_d:
                    best, best_d = o, d
        return best

    def update_avoid(self, dt):
        # runs away from danger() (avoid.speed times faster) before chasing, attacking or digging (self.avoiding);
        # jumps up a step or a gap on the way, and stops at a ledge it can't drop from
        threat = self.danger() if getattr(self, 'stunned', 0.0) <= 0 else None
        self.avoiding = threat is not None
        if threat is None:
            return False
        self.run_speed *= self.ai['avoid'].get('speed', 1.0)
        dx = self.center_x - threat.center_x
        direction = (1 if dx > 0 else -1) if abs(dx) > 1 else (self.facing or 1)
        jump = False
        if self.on_ground:
            jump = ((self.touching_wall(direction) and self.ledge(*self.cell(), direction) is not None)
                    or self.over_gap(direction))
        if not jump and not self.safe_ahead(direction):
            direction = 0
        self.move(dt, direction, jump)
        return True

    def leap_speed(self):
        # a jump move carries it forward at least at jumps.air_speed: walking speed alone barely clears one tile
        return max(self.definition.data.get('run_speed', self.run_speed), config.JUMPS['air_speed'])

    def jump_table(self):
        x, y, w, h = self.outer_rect
        return jumps.table(w, h, self.leap_speed(), self.jump_speed, self.gravity, self.max_fall, self.ai['max_drop'])

    def jump_entries(self):
        if self._jump_entries is None:
            entries = tuple(zip(jumps.starts(self.outer_rect[2]), self.jump_table()))
            if not entries:
                return ()  # no gravity yet (not in a scene): try again once it is
            self._jump_entries = self.safe_jumps(entries)
        return self._jump_entries

    def safe_jumps(self, entries):
        # with ai.safe_falls, no jump lands low enough that the fall from its top would hurt (fall_damage.min_height)
        fall = self.definition.get('fall_damage')
        if not self.ai.get('safe_falls') or not fall:
            return entries
        apex = self.jump_speed ** 2 / (2 * self.gravity) / config.TILE
        limit = fall['min_height'] - config.JUMPS['safe_fall_margin'] - apex
        return tuple((start, [(tiles, [(count, dy) for count, dy in landings if dy <= limit])
                              for tiles, landings in table]) for start, table in entries)

    def safe_column(self, tx, ty):
        # stepping into column tx at feet row ty: a wall, or somewhere to stand within ai.max_drop rows down
        solid = self.world.is_solid
        if solid(tx, ty):
            return True
        for ny in range(ty, ty + self.ai['max_drop'] + 1):
            if solid(tx, ny):
                return False
            if self.standable(tx, ny) or self.floats(tx, ny):
                return True
        return False

    def safe_ahead(self, direction):
        # ai.safe_falls: it doesn't walk off a ledge it can't drop from unhurt (it digs or waits instead)
        if not direction or not self.on_ground or not self.ai.get('safe_falls'):
            return True
        x, y, w, h = self.outer_rect
        here = self.world.to_tile(self.center_x, y + h - 1)
        front = self.world.to_tile(x + w + 1 if direction > 0 else x - 1, y + h - 1)
        return front[0] == here[0] or self.safe_column(*front)

    def jump_moves(self, node, skip=()):
        # jumps over gaps and up or down onto ledges that walking can't reach: each one only if every tile its
        # body sweeps on the way (jumps.table) is free, from the first take-off point that works (jumps.starts);
        # yields (target, cost, take-off point)
        x, y = node
        w = self.world
        solid = w.is_solid
        if not solid(x, y + 1):
            return
        cost, found, harmful, standable = config.JUMPS['cost'], set(), self.harmful, self.standable
        for start, table in self.jump_entries():
            for direction in (-1, 1):
                for dx, (tiles, landings) in enumerate(table, 1):
                    k = 0
                    for count, dy in landings:
                        while k < count:
                            tx, ty = x + tiles[k][0] * direction, y + tiles[k][1]
                            if solid(tx, ty) or harmful(tx, ty):
                                break
                            k += 1
                        if k < count:
                            break
                        target = (x + dx * direction, y + dy)
                        if (dx == 1 and dy >= 0) or target in skip or target in found or not standable(*target):
                            continue
                        if dy == 0 and all(standable(x + i * direction, y) for i in range(1, dx)):
                            continue  # it can just walk there
                        found.add(target)
                        yield target, dx + 0.5 * abs(dy) + cost, start

    def climbs(self):
        return self.ai.get('climbs', True)

    def climbable(self, tx, ty):
        return self.world._climb_of[self.world.get(tx, ty)] is not None

    def standable(self, tx, ty):
        # a vine or ladder holds it too
        return super().standable(tx, ty) or (self.climbs() and self.climbable(tx, ty) and not self.world.is_solid(tx, ty)
                                             and not self.harmful(tx, ty))

    def climb_moves(self, node):
        # up and down a vine or ladder, or a short jump from the floor to grab one that hangs above
        x, y = node
        solid = self.world.is_solid
        if self.climbable(x, y):
            for dy, cost in ((-1, config.JUMPS['climb_up_cost']), (1, 1.0)):
                if self.climbable(x, y + dy) and not solid(x, y + dy):
                    yield (x, y + dy), cost
        elif solid(x, y + 1):
            for k in range(1, self.ai['jump_tiles'] + 1):
                if solid(x, y - k):
                    break
                if self.climbable(x, y - k):
                    yield (x, y - k), 1.0 + 1.5 * k
                    break

    def neighbors(self, node):
        walks = []
        for move in super().neighbors(node):
            walks.append(move[0])
            yield move
        if self.climbs():
            for move in self.climb_moves(node):
                walks.append(move[0])
                yield move
        for target, cost, _ in self.jump_moves(node, walks):
            yield target, cost

    def leap_start(self, here, node):
        # if the step from here to node is one of the jump moves (not a walk, a ledge climb or a short gap), where
        # to take off from (px forward from the tile center); None otherwise
        key = here, node
        if key not in self.leaps:
            if len(self.leaps) > 64:
                self.leaps.clear()
            walks = [n for n, _ in Chaser.neighbors(self, here)]
            if self.climbs():
                walks += [n for n, _ in self.climb_moves(here)]
            self.leaps[key] = None if node in walks else next(
                (start for n, _, start in self.jump_moves(here, walks) if n == node), None)
        return self.leaps[key]

    def step_to(self, node):
        here = self.cell()
        x, y = self.world.tile_center(*node)
        leap = self.leap_start(here, node)
        return x, y, leap is None and node[1] == here[1] and abs(node[0] - here[0]) > 1, here[1] - node[1], leap

    def waypoint(self, player, distance):
        here, path = self.cell(), self.path
        if not self.lunging(player, distance):
            if here in path:
                i = path.index(here)
                if i + 1 < len(path):
                    return self.step_to(path[i + 1])
            elif not self.on_ground and not self.swimming() and self.climb_spec() is None:
                return None
            else:
                self.repath = 0
        return player.center_x, player.center_y, False, 0, None

    def update_leap(self, dt):
        # in the air after a jump move: steer to the landing tile, as the jump table assumed
        if self.leap_to is None:
            return False
        if self.on_ground or (self.leap_air and self.velocity[1] >= 0 and self.climb_spec() is not None):
            # landed, or caught a vine on the way down
            if self.leap_air or not self.on_ground:
                self.leap_to, self.leap_air = None, False
            return False
        self.leap_air = True
        dx = self.world.tile_center(*self.leap_to)[0] - self.center_x
        self.move(dt, 0 if abs(dx) <= self.ai['arrive'] else 1 if dx > 0 else -1)
        # straight over the landing tile at the jump's speed, then stops above it (what jumps.table simulated)
        speed = min(self.leap_speed(), abs(dx) / dt) if dt > 0 else 0.0
        self.velocity = (math.copysign(speed, dx), self.velocity[1])
        return True

    def in_harm(self):
        return self.ai.get('swims') and self.liquid is not None and bool(self.liquid.get('damage'))

    def escape_tile(self):
        # nearest tile it can stand on outside a harmful liquid (lava), searching through open tiles: the A* can't
        # start inside one, so without this it would just sink
        start, radius = self.cell(), config.LIQUIDS['escape']['radius']
        solid, seen, queue = self.world.is_solid, {start}, [start]
        for node in queue:
            x, y = node
            if node != start and self.standable(x, y):
                return node
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y - 1), (x, y + 1)):
                if (nx, ny) not in seen and abs(nx - start[0]) <= radius and abs(ny - start[1]) <= radius \
                        and not solid(nx, ny):
                    seen.add((nx, ny))
                    queue.append((nx, ny))
        return None

    def update_escape(self, dt):
        if not self.in_harm():
            self.escape_to = None
            return False
        self.escape_timer -= dt
        if self.escape_timer <= 0:
            self.escape_timer = config.LIQUIDS['escape']['interval']
            self.escape_to = self.escape_tile()
        self.up = True
        if self.escape_to is None:
            self.move(dt, self.facing)
            return True
        dx = self.world.tile_center(*self.escape_to)[0] - self.center_x
        self.move(dt, 0 if abs(dx) <= self.ai['arrive'] else 1 if dx > 0 else -1)
        return True

    def update_walk(self, dt, player, distance):
        if getattr(self, 'stunned', 0.0) > 0:
            return
        if self.update_escape(dt):
            return
        if self.windup is not None:
            self.move(dt, 0)
            self.face(1 if player is not None and player.center_x >= self.center_x else -1)
            if not self.on_ground and self.climb_spec() is not None:
                # winding up on a vine or ladder: it holds on instead of sliding all the way down
                self.velocity = (self.velocity[0], -self.gravity * dt / 2)
                self.fall_start = None
            return
        if self.update_leap(dt):
            return
        if player is not None and not self.fleeing():
            step = self.waypoint(player, distance)
        elif self.on_ground or self.swimming():
            node = self.flee_step(player) if player is not None else self.wander_step()
            step = self.step_to(node) if node else (self.center_x, self.center_y, False, 0, None)
        else:
            step = None
        if step is None:
            if player is not None and self.fleeing():
                direction = 1 if self.center_x >= player.center_x else -1
            else:
                direction = self.facing if player is not None or self.wandering else 0
            self.move(dt, direction if self.safe_ahead(direction) else 0)
            return
        target_x, target_y, gap, rise, leap = step
        dx = target_x - self.center_x
        direction = 0 if abs(dx) <= self.ai['arrive'] else 1 if dx > 0 else -1
        self.up = rise >= 1 or (self.center_y - target_y) / config.TILE >= self.ai['swim_up']
        climb = self.climb_spec()
        if climb is not None and (not self.on_ground or rise >= 1) and not (leap is not None and self.on_ground):
            self.climb_move(dt, climb, direction, rise, self.world.to_tile(target_x, target_y), gap)
            return
        jump, hop = False, None
        if leap is not None and self.on_ground and direction:
            # a jump move: take off from the point of its tile the jump was planned from, or right away if it's
            # already past it
            off = (self.center_x - self.world.tile_center(*self.cell())[0]) * direction
            if off >= leap - config.JUMPS['trigger']:
                jump = True
                self.leap_to, self.leap_air = self.world.to_tile(target_x, target_y), False
                self.velocity = (direction * self.leap_speed(), self.velocity[1])
        elif self.on_ground and not direction and rise >= 1 and self.climb_spec() is None and self.climbs():
            # a vine or ladder hanging above (climb_moves): jump straight up to grab it
            jump = self.climbable(*self.world.to_tile(target_x, target_y))
        elif self.on_ground and direction:
            jump = ((self.touching_wall(direction) and self.ledge(*self.cell(), direction) is not None)
                    or (gap and self.over_gap(direction)))
            if not jump:
                hop = self.vault_target(direction)
                jump = hop is not None
        if not jump and not self.safe_ahead(direction):
            direction = 0
        if self.move(dt, direction, jump) and hop is not None:
            # a short hop just above the other creature, like the player's auto jump, not a full jump
            v = config.COMBAT['vault']
            self.vaulting = v['time']
            rise = self.outer_rect[1] + self.outer_rect[3] - hop.outer_rect[1] + v['lift']
            self.velocity = (self.velocity[0], -min(self.jump_speed, math.sqrt(2 * self.gravity * max(rise, 0))))

    def climb_spec(self):
        if not self.climbs() or self.climb_ignore > 0:
            return None
        return self.world.climb_at(*self.outer_rect)

    def climb_move(self, dt, climb, direction, rise, target, gap=False):
        # on a vine or ladder: up or down toward the next tile of the path; leaving it at the top for a ledge is a
        # jump, like the player's top jump, and so is crossing a gap to the side (steered like a jump move)
        self.move(dt, direction)
        if gap and direction:
            self.climb_ignore = config.JUMPS['climb_ignore']
            self.leap_to, self.leap_air = target, False
            self.velocity = (direction * self.leap_speed(), -self.jump_speed)
            self.on_jump() if hasattr(self, 'on_jump') else None
            self.fall_start = None
            return
        if rise >= 1 and not self.climbable(*target):
            self.climb_ignore = config.JUMPS['climb_ignore']
            vy = -self.jump_speed
            self.on_jump() if hasattr(self, 'on_jump') else None
        elif rise >= 1:
            vy = -climb['up_speed']
        elif rise <= -1:
            vy = climb['down_speed']
        else:
            # a step to the side: feet level with the bottom of the target row first (coming down a ladder in a
            # shaft, the body is still between the walls when the feet reach the tunnel), then hold on
            x, y, w, h = self.outer_rect
            off = (target[1] + 1) * config.TILE - (y + h)
            vy = max(-climb['up_speed'], min(climb['down_speed'], off / dt)) if dt > 0 else 0.0
        self.velocity = (self.velocity[0], vy - self.gravity * dt / 2)
        self.fall_start = None
