import math, random
from src import art, audio, config, content, fx, hooks
from src.entities import melee
from src.entities.miner import Miner
from src.lang import t
from src.ui.widgets import pixel_bar

BAR = config.load_data('ui/hud.json')['player_bar']


class Spot:
    # a tile to walk to, shaped like what Chaser follows (goal() stands on the floor under it)
    tags, dead, destroyed = (), False, False

    def __init__(self, world, tile):
        self.tile = tile
        self.center_x, self.center_y = world.tile_center(*tile)
        self.y, self.height = self.center_y - config.TILE / 2, config.TILE
        self.outer_rect = (self.center_x - config.TILE / 2, self.y, config.TILE, config.TILE)


class LostMiner(Miner):
    """Friendly cave miner found wandering or mining underground. Can be hired with coins to follow
    the player (walking, climbing, or mining through walls), teleport off-screen when left behind,
    defend against enemies, take damage from enemies, and die when health reaches 0."""

    def __init__(self, definition, x, y, world=None, hired=False, owner_pid=None, price=None, health=None):
        super().__init__(definition, x, y, world=world)
        self.hire_cfg = definition.hire
        self.hired = bool(hired)
        self.owner_pid = owner_pid
        self.price = int(price) if price is not None else random.randint(*self.hire_cfg['price'])
        if health is not None:
            self.health = min(self.max_health, max(1, int(health)))
        self.tool_spec = content.items[definition.tool['item']]
        self.says = None
        self.says_time = 0.0
        self.melee_timer = 0.0
        self.melee_anim = 0.0
        self.melee_angle = 0.0
        self.tp_cd = 0.0
        self.idle_mine_t = random.uniform(*self.hire_cfg['idle_mine_interval'])
        self.idle_dig = None
        self._goal_entity = None
        self.vein, self.help, self.help_timer = None, None, 0.0
        self._owner_hp = None

    def should_collide(self, other, arbiter):
        return not ({'player', 'item_drop', 'enemy', 'npc', 'ally', 'dynamite'} & set(other.tags))

    def distance_to(self, other):
        return math.hypot(other.center_x - self.center_x, other.center_y - self.center_y) / config.TILE

    def can_hire(self, player):
        return (not self.hired and not self.dead and self.dying is None
                and player is not None and not player.dead
                and self.distance_to(player) <= self.hire_cfg['talk_range'])

    def say(self, text):
        self.says, self.says_time = text, self.hire_cfg['greet_time']

    def hire(self, owner_pid=1):
        if self.hired or self.dead:
            return False
        self.hired = True
        self.owner_pid = owner_pid
        self.idle_dig = None
        self.dig = None
        self.path = None
        self.say(t('miner.hired'))
        if getattr(self.scene, 'particles', None) is not None:
            self.scene.particles.play('gem_spark', self.center_x, self.center_y)
        if hasattr(self.scene, 'play_sound'):
            self.scene.play_sound('chest_open', self.center_x, self.center_y)
        else:
            audio.play('chest_open', self.center_x, self.center_y)
        return True

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        if not self.hired:
            return False
        return super().damage(amount, source_x, knockback, ignore_invulnerability=ignore_invulnerability,
                              crit=crit, attacker=attacker)

    def die(self):
        was_hired = self.hired
        super().die()
        if was_hired and hasattr(self.scene, 'show_notice'):
            self.scene.show_notice('miner_died')

    def owner(self):
        scene = self.scene
        if scene is None:
            return None
        net = getattr(scene, 'net', None)
        if net is not None and self.owner_pid is not None:
            if self.owner_pid == net.pid and scene.player is not None and not scene.player.dead:
                return scene.player
            rp = net.remotes.get(self.owner_pid)
            if rp is not None and not rp.destroyed and not rp.dead:
                return rp
        if hasattr(scene, 'nearest_player'):
            p = scene.nearest_player(self.center_x, self.center_y)
            if p is not None and not p.dead:
                return p
        p = getattr(scene, 'player', None)
        return p if (p is not None and not p.dead) else None

    def is_threat(self, enemy, owner):
        if enemy.destroyed or 'enemy' not in enemy.tags or getattr(enemy, 'dead', False) or getattr(enemy, 'dying', None) is not None:
            return False
        if getattr(enemy, 'burrowed', False) and getattr(enemy, 'windup', None) is None:
            return False
        if getattr(enemy, 'scared', 0.0) > 0:
            return False
        aggressive = (bool(getattr(enemy, 'aware', False))
                      or getattr(enemy, 'windup', None) is not None
                      or getattr(enemy, 'lunge_time', 0.0) > 0
                      or 'boss' in enemy.tags)
        if not aggressive:
            return False
        d_owner = math.hypot(enemy.center_x - owner.center_x, enemy.center_y - owner.center_y) if owner is not None else math.inf
        d_self = math.hypot(enemy.center_x - self.center_x, enemy.center_y - self.center_y)
        if d_owner <= self.hire_cfg['attack_range'] * config.TILE:
            return True
        return d_self <= self.hire_cfg['self_defend_range'] * config.TILE

    def nearest_enemy(self, owner):
        if self.scene is None:
            return None
        best, best_d = None, math.inf
        for o in list(self.scene.game_objects.values()):
            if not self.is_threat(o, owner):
                continue
            d = (math.hypot(o.center_x - owner.center_x, o.center_y - owner.center_y)
                 if owner is not None else math.hypot(o.center_x - self.center_x, o.center_y - self.center_y))
            if d < best_d:
                best, best_d = o, d
        return best

    def _pick_idle_dig(self):
        cx, cy = self.cell()
        dirs = [self.facing, -self.facing]
        random.shuffle(dirs)
        for dx in dirs:
            for dy in (0, -1):
                if self.diggable(cx + dx, cy + dy):
                    return (cx + dx, cy + dy)
        return None

    def _try_melee(self, enemy):
        cfg = self.hire_cfg
        if self.melee_timer > 0 or enemy is None or enemy.dead or enemy.destroyed:
            return False
        if self.distance_to(enemy) > cfg['melee_range']:
            return False
        if self.world.raycast(self.center_x, self.center_y, enemy.center_x, enemy.center_y) is not None:
            return False
        self.face(1 if enemy.center_x >= self.center_x else -1)
        self.melee_angle = math.atan2(enemy.center_y - self.center_y, enemy.center_x - self.center_x)
        self.melee_timer = cfg['melee_cooldown']
        self.melee_anim = cfg['swing_time']
        self.dig = None
        if enemy.damage(cfg['melee_damage'], self.center_x, cfg['melee_knockback'], attacker=self.owner() or self):
            hooks.emit('melee_hit', self, self.tool_spec, enemy, cfg['melee_damage'], False)
        audio.play_for(self.tool_spec, 'swing', self.center_x, self.center_y)
        audio.play_for(self.tool_spec, 'hit', enemy.center_x, enemy.center_y)
        attack = self.tool_spec.attack
        end = attack['reach'] * config.TILE * attack.get('slash_at', 1.0)
        self.scene.add(fx.Slash(self.center_x + math.cos(self.melee_angle) * end,
                                self.center_y + math.sin(self.melee_angle) * end,
                                self.melee_angle, attack, self.definition.tool['scale']))
        return True

    def update_walk(self, dt, player, distance):
        if self.fight_step(dt):
            return
        super().update_walk(dt, player, distance)

    def fight_step(self, dt):
        # hit and back off: it only walks in when its swing is ready, and after the swing (or while an enemy winds
        # up an attack) it steps back to `keep_distance`, still facing it. Only on the same level and on the ground;
        # anything else (climbing, jumps, tunnels) is the normal path
        cfg, target = self.hire_cfg['combat'], self._goal_entity
        if (not self.hired or target is None or 'enemy' not in target.tags or not self.on_ground
                or self.leap_to is not None or getattr(self, 'stunned', 0.0) > 0
                or abs(target.center_y - self.center_y) / config.TILE > cfg['same_level']):
            return False
        danger = self.closest_threat() or target
        towards = 1 if danger.center_x >= self.center_x else -1
        d = self.distance_to(danger)
        winding = getattr(danger, 'windup', None) is not None
        if (self.melee_timer > 0 or winding) and d < cfg['keep_distance']:
            away = -towards
            self.move(dt, away if self.safe_step(away) else 0)
            self.face(towards)
            return True
        dt_target = self.distance_to(target)
        if self.melee_timer <= 0 and dt_target <= self.hire_cfg['melee_range']:
            self.move(dt, 0)
            self.face(1 if target.center_x >= self.center_x else -1)
            return True
        if self.melee_timer > 0 and dt_target < cfg['keep_distance'] + cfg['hold_margin']:
            # waiting for the next swing at a safe distance
            self.move(dt, 0)
            self.face(1 if target.center_x >= self.center_x else -1)
            return True
        return False

    def closest_threat(self):
        # the threatening enemy nearest to the miner itself, within `danger_range` (not only the one it's after)
        reach = self.hire_cfg['combat']['danger_range'] * config.TILE
        owner, best, best_d = self.owner(), None, reach
        x, y, w, h = self.outer_rect
        for o in self.scene.spatial('enemy').query(x - reach, y - reach, w + 2 * reach, h + 2 * reach):
            if o is self or not self.is_threat(o, owner):
                continue
            d = math.hypot(o.center_x - self.center_x, o.center_y - self.center_y)
            if d < best_d:
                best, best_d = o, d
        return best

    def safe_step(self, direction):
        # backing off never goes into a wall nor off a drop deeper than `max_drop` rows
        if self.touching_wall(direction):
            return False
        x, y, w, h = self.outer_rect
        tx, ty = self.world.to_tile(x + w + 1 if direction > 0 else x - 1, y + h + 1)
        return any(self.world.is_solid(tx, ty + i) for i in range(self.hire_cfg['combat']['max_drop'] + 1))

    def teleport_near_owner(self, owner, force_inside=None):
        world, cfg = self.world, self.hire_cfg
        if world is None or owner is None:
            return False
        t_sz = config.TILE
        cam = self.scene.game.camera
        otx, oty = world.to_tile(owner.center_x, owner.center_y)
        # If forced inside an arena/temple (doors locked), pick a safe spot right inside it
        if force_inside is not None:
            x0, _, x1, y1 = force_inside['interior']
            for tx in range(x0 + 2, x1 - 1):
                if world.get(tx, y1) == world.EMPTY and world.get(tx, y1 - 1) == world.EMPTY and world.is_solid(tx, y1 + 1):
                    px = tx * t_sz + (t_sz - self.width) / 2
                    py = (y1 + 1) * t_sz - self.height - self.definition.corner_radius
                    self._relocate(px, py)
                    return True
            return False
        lo, hi = cfg['teleport_ring']
        for _ in range(cfg['teleport_attempts']):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(lo, hi)
            tx = max(2, min(world.cols - 3, otx + round(math.cos(ang) * dist)))
            ty = max(2, min(world.rows - 3, oty + round(math.sin(ang) * dist * 0.6)))
            if not self.standable(tx, ty) or world.is_solid(tx, ty - 1):
                continue
            px = tx * t_sz + (t_sz - self.width) / 2
            py = (ty + 1) * t_sz - self.height - self.definition.corner_radius
            # Must be outside the camera so the miner walks/mines in naturally from off-screen
            if cam.is_rect_visible(px - t_sz, py - t_sz, self.width + t_sz * 2, self.height + t_sz * 2):
                continue
            self._relocate(px, py)
            return True
        return False

    def _relocate(self, px, py):
        self.set_position(px, py)
        self.velocity = (0.0, 0.0)
        self.fall_start = None
        self.path = None
        self.dig = None
        self.idle_dig = None
        self.tp_cd = self.hire_cfg['teleport_cooldown']

    def update(self):
        dt = self.dt
        self.says_time = max(0.0, self.says_time - dt)
        self.melee_timer = max(0.0, self.melee_timer - dt)
        self.melee_anim = max(0.0, self.melee_anim - dt)
        self.tp_cd = max(0.0, self.tp_cd - dt)
        self._goal_entity = None

        if self.dying is None and not self.destroyed:
            if self.hired:
                owner = self.owner()
                self.update_owner_heal(self.hirer())
                if owner is not None:
                    dist_owner = self.distance_to(owner)
                    if dist_owner > self.hire_cfg['teleport_distance'] and self.tp_cd <= 0:
                        if self.teleport_near_owner(owner, force_inside=self.world.fight_arena):
                            dist_owner = self.distance_to(owner)
                    enemy = self.nearest_enemy(owner)
                    spot = None if enemy is not None else self.update_vein(owner, dist_owner, dt)
                    if enemy is not None:
                        self.vein = self.help = None
                        self._goal_entity = enemy
                        self.digs = True
                        self._try_melee(enemy)
                    elif spot is not None:
                        self._goal_entity = spot
                        self.digs = True
                    elif dist_owner > self.hire_cfg['follow_distance']:
                        self._goal_entity = owner
                        self.digs = True
                    else:
                        self.digs = False
                        self.face(1 if owner.center_x >= self.center_x else -1)
                else:
                    self.digs = False
            else:
                # Wild miner in cave: pauses to face nearby player, otherwise wanders or mines
                near = self.scene.nearest_player(self.center_x, self.center_y) if hasattr(self.scene, 'nearest_player') else getattr(self.scene, 'player', None)
                if near is not None and not near.dead and self.distance_to(near) <= self.hire_cfg['talk_range']:
                    self.idle_dig = None
                    self.dig = None
                    self.digs = False
                    self.wandering = False
                    self.face(1 if near.center_x >= self.center_x else -1)
                else:
                    self.idle_mine_t -= dt
                    if self.idle_dig is not None and not self.diggable(*self.idle_dig):
                        self.idle_dig = None
                    if self.idle_dig is None and self.idle_mine_t <= 0 and self.on_ground:
                        self.idle_mine_t = random.uniform(*self.hire_cfg['idle_mine_interval'])
                        if random.random() < self.hire_cfg['idle_mine_chance']:
                            self.idle_dig = self._pick_idle_dig()
                    self.digs = self.idle_dig is not None

        # Call Walker.update (not Miner.update, which hardcodes scene.player!)
        super(Miner, self).update()
        if self.dying is None and not self.destroyed and not self.in_harm():
            self.update_dig(dt)

    def hirer(self):
        # exactly who hired him (owner() falls back to the nearest player when that one isn't around)
        scene = self.scene
        net = getattr(scene, 'net', None)
        if net is None or self.owner_pid is None:
            return getattr(scene, 'player', None)
        if self.owner_pid == net.pid:
            return scene.player
        return net.remotes.get(self.owner_pid)

    def update_owner_heal(self, owner):
        # when his owner heals (a potion, a heart, hiveblood...), he heals too (hire.owner_heal). It reads the owner's
        # health, so a LAN teammate's heal (his health comes to the host in his state) works the same. What raises
        # max health along with health (equipping a charm) isn't a heal, and neither is coming back from death
        cfg = self.hire_cfg.get('owner_heal')
        if not cfg or owner is None or owner.destroyed:
            self._owner_hp = None
            return
        now, last = (owner, owner.health, owner.max_health), self._owner_hp
        self._owner_hp = now
        if last is None or last[0] is not owner or last[1] <= 0:
            return
        healed = (owner.health - last[1]) - max(0, owner.max_health - last[2])
        if healed <= 0 or self.health >= self.max_health:
            return
        self.health = min(self.max_health, self.health + cfg['amount'])
        if cfg.get('particles'):
            scene = self.scene
            if hasattr(scene, 'play_particles'):
                scene.play_particles(cfg['particles'], self.center_x, self.center_y)
            elif getattr(scene, 'particles', None) is not None:
                scene.particles.play(cfg['particles'], self.center_x, self.center_y)

    def update_vein(self, owner, dist_owner, dt):
        # the owner mining an ore of a vein (hire.vein.tags): he joins in on the other blocks of that same vein,
        # from a spot beside each one, until it's gone or the owner walks off (hire.vein.leave)
        cfg, world = self.hire_cfg['vein'], self.world
        tile = getattr(owner, 'mining', None) or getattr(owner, 'mining_tile', None)
        block = world.block_at(*tile) if tile else None
        if block is not None and any(block.has_tag(tag) for tag in cfg['tags']) \
                and (self.vein is None or self.vein[0] != block.num or tuple(tile) not in self.vein[1]):
            self.vein, self.help = (block.num, self.flood(tuple(tile), block.num, cfg['max_tiles'])), None
        if self.vein is None:
            return None
        if dist_owner > cfg['leave']:
            self.vein = self.help = None
            return None
        self.help_timer -= dt
        if self.help is not None and (world.grid[self.help[0][1] * world.cols + self.help[0][0]] != self.vein[0]
                                      or not self.reach_spot(self.help[1])):
            self.help = None
        if self.help is None and self.help_timer <= 0:
            self.help_timer = cfg['repick']
            self.help = self.pick_vein(tuple(tile) if tile else None)
            if self.help is None and not any(world.grid[y * world.cols + x] == self.vein[0] for x, y in self.vein[1]):
                self.vein = None
        return Spot(world, self.help[1]) if self.help is not None else None

    def flood(self, start, num, limit):
        world, seen, todo = self.world, {start}, [start]
        while todo and len(seen) < limit:
            x, y = todo.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (x + dx, y + dy)
                    if n not in seen and 0 <= n[0] < world.cols and 0 <= n[1] < world.rows \
                            and world.grid[n[1] * world.cols + n[0]] == num:
                        seen.add(n)
                        todo.append(n)
        return seen

    @staticmethod
    def stands(tile):
        # where he can mine a block from: beside it, with it at his feet or at his head
        tx, ty = tile
        return (tx - 1, ty), (tx + 1, ty), (tx - 1, ty + 1), (tx + 1, ty + 1)

    def reach_spot(self, tile):
        # free floor to stand on, or rock he can dig out with floor under it (he tunnels there)
        return self.standable(*tile) or (self.diggable(*tile) and self.world.is_solid(tile[0], tile[1] + 1)
                                         and not self.spared(tile))

    def pick_vein(self, owner_tile):
        # a block of the vein for him: first one nobody else is on (even if he has to dig his way to it), then one
        # another miner is on (they mine it together, faster), and last the one the owner is mining. Among those,
        # one he can reach without digging, from a spot nobody else uses, the closest
        world, (num, tiles) = self.world, self.vein
        cx, cy = self.cell()
        taken = [o.help for o in self.scene.spatial('ally').near(self.center_x, self.center_y,
                                                                  self.hire_cfg['vein']['leave'] * config.TILE)
                 if o is not self and getattr(o, 'help', None) is not None]
        blocks, spots = {h[0] for h in taken}, {h[1] for h in taken}
        best, best_key = None, None
        for tx, ty in tiles:
            if world.grid[ty * world.cols + tx] != num or not self.diggable(tx, ty) or self.spared((tx, ty)):
                continue
            shared = 2 if (tx, ty) == owner_tile else 1 if (tx, ty) in blocks else 0
            for stand in self.stands((tx, ty)):
                dig = 0 if self.standable(*stand) else 1 if self.reach_spot(stand) else None
                if dig is None:
                    continue
                key = (shared, dig, stand in spots, abs(stand[0] - cx) + abs(stand[1] - cy))
                if best_key is None or key < best_key:
                    best, best_key = ((tx, ty), stand), key
        return best

    def goal(self, target):
        # a spot beside a vein block is the goal itself, even rock he still has to dig out
        if isinstance(target, Spot):
            return target.tile
        return super().goal(target)

    def chase(self, dt):
        target = self._goal_entity
        if target is None or getattr(target, 'dead', False) or target.destroyed:
            self.path, self.aware = None, False
            self.update_telegraph(dt, None, 0.0)
            if not self.hired and self.idle_dig is None:
                near = self.scene.nearest_player(self.center_x, self.center_y) if hasattr(self.scene, 'nearest_player') else getattr(self.scene, 'player', None)
                if near is None or near.dead or self.distance_to(near) > self.hire_cfg['talk_range']:
                    self.update_wander(dt)
                else:
                    self.wandering = False
            else:
                self.wandering = False
            return None, 0.0
        ai = self.ai
        distance = self.distance_to(target)
        self.aware = True
        self.repath -= dt
        start = self.cell()
        if self.repath <= 0 and self.standable(*start):
            self.repath = ai['repath_interval']
            goal = self.goal(target)
            self.path = self.plan(start, goal)
        if self.path is None:
            return None, distance
        return target, distance

    def update_dig(self, dt):
        if getattr(self, 'avoiding', False):
            return
        mine = self.definition.mine
        target = None
        if not self.hired:
            target = self.idle_dig if (self.idle_dig is not None and self.on_ground and self.diggable(*self.idle_dig)) else None
            self.tunnel = None
        else:
            goal = self._goal_entity
            self.tunnel = goal if (goal is not None and self.digs and self.path is None) else None
            if isinstance(goal, Spot) and self.help is not None and self.on_ground \
                    and self.cell() in self.stands(self.help[0]):
                target = self.help[0]  # at the spot beside the vein block: mine it
            elif goal is not None and self.digs and self.on_ground and self.melee_anim <= 0:
                target = self.dig_target(goal)
        if target is not None and self.spared(target):
            target = None
        if target != self.dig:
            self.dig, self.dig_time, self.chip_timer = target, 0.0, mine['strike_interval'] / 2
        if target is None:
            return
        block = self.world.block_at(*target)
        if block is None:
            self.dig = self.idle_dig = None
            return
        cx = self.cell()[0]
        self.face(1 if target[0] > cx else -1 if target[0] < cx else self.facing)
        # miners and players on the same block share how far it is and mine it faster together
        # (co_mining.per_miner each); a player's progress is a fraction of the block, a miner's is seconds
        need = block.mine_time * mine['time_factor']
        mates = [o for o in self.scene.spatial('ally').near(self.center_x, self.center_y, 3 * config.TILE)
                 if o is not self and getattr(o, 'dig', None) == target and not o.destroyed]
        players = [p for p in self.scene.all_players(alive_only=True)
                   if (getattr(p, 'mining', None) or getattr(p, 'mining_tile', None)) == target]
        for o in mates:
            self.dig_time = max(self.dig_time, o.dig_time)
        for p in players:
            self.dig_time = max(self.dig_time, p.mine_progress * need)
        self.dig_time += dt * (1 + self.hire_cfg['co_mining']['per_miner'] * (len(mates) + len(players)))
        self.chip_timer -= dt
        x, y = self.world.tile_center(*target)
        if self.chip_timer <= 0:
            self.chip_timer = mine['strike_interval']
            audio.play_for(block, 'mine', x, y)
            self.scene.particles.play(block.get('mine_particles'), x, y, color=block.get('particle_color'))
        if self.dig_time >= need:
            # what he digs on his way is just rubble; ores (mine.drop_tags) drop their items
            drops = any(block.has_tag(tag) for tag in mine.get('drop_tags', ()))
            self.world.break_block(*target, quiet=True, drops=drops)
            if hasattr(self.scene, 'net_tile_changed'):
                self.scene.net_tile_changed(*target, quiet=True)
            if self.help is not None and target == self.help[0]:
                self.help = None
            self.dig = self.idle_dig = None
            self.repath = 0

    def held_pose(self):
        # the pickaxe swings when it fights too (Miner.held_pose: only when it digs)
        if self.melee_anim > 0:
            tool = self.definition.tool
            swing = tool['swing']
            progress = 1 - self.melee_anim / max(0.01, self.hire_cfg['swing_time'])
            return tool['item'], tool['scale'], tool['hand_offset'], swing['from'] + swing['range'] * math.sin(progress * math.pi)
        return super().held_pose()

    def draw_hires(self):
        super().draw_hires()
        if not self.hired or self.dead or self.dying is not None or self.destroyed:
            return
        game = self.game
        sx, sy = game.to_display(self.center_x, self.y - BAR['tag']['above'], snap=True)
        k = max(1, round(game.display_zoom))
        bar = pixel_bar(BAR['width'], BAR['height'], max(0, self.health) / max(1, self.max_health), BAR['style'], scale=k)
        game.screen.blit(bar, (round(sx - bar.get_width() / 2), round(sy - bar.get_height())))

    def to_save(self):
        return {
            'x': round(self.x, 2),
            'y': round(self.y, 2),
            'health': self.health,
            'price': self.price,
            'owner_pid': self.owner_pid,
        }
