import math, random
from src import art, audio, config, content, fx, hooks
from src.entities import melee
from src.entities.miner import Miner
from src.entities.player import draw_held
from src.lang import t
from src.ui.widgets import pixel_bar

BAR = config.load_data('ui/hud.json')['player_bar']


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
                if owner is not None:
                    dist_owner = self.distance_to(owner)
                    if dist_owner > self.hire_cfg['teleport_distance'] and self.tp_cd <= 0:
                        if self.teleport_near_owner(owner, force_inside=self.world.fight_arena):
                            dist_owner = self.distance_to(owner)
                    enemy = self.nearest_enemy(owner)
                    if enemy is not None:
                        self._goal_entity = enemy
                        self.digs = True
                        self._try_melee(enemy)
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
        mine = self.definition.mine
        target = None
        if not self.hired:
            target = self.idle_dig if (self.idle_dig is not None and self.on_ground and self.diggable(*self.idle_dig)) else None
            self.tunnel = None
        else:
            goal = self._goal_entity
            self.tunnel = goal if (goal is not None and self.digs and self.path is None) else None
            if goal is not None and self.digs and self.on_ground and self.melee_anim <= 0:
                target = self.dig_target(goal)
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
        self.dig_time += dt
        self.chip_timer -= dt
        x, y = self.world.tile_center(*target)
        if self.chip_timer <= 0:
            self.chip_timer = mine['strike_interval']
            audio.play_for(block, 'mine', x, y)
            self.scene.particles.play(block.get('mine_particles'), x, y, color=block.get('particle_color'))
        if self.dig_time >= block.mine_time * mine['time_factor']:
            self.world.break_block(*target, quiet=True, drops=False)
            if hasattr(self.scene, 'net_tile_changed'):
                self.scene.net_tile_changed(*target, quiet=True)
            self.dig = self.idle_dig = None
            self.repath = 0

    def draw(self):
        if self.dying is not None or self.destroyed:
            return
        tool = self.definition.tool
        angle = tool['idle_angle']
        if self.melee_anim > 0:
            swing = tool['swing']
            progress = 1 - self.melee_anim / max(0.01, self.hire_cfg['swing_time'])
            angle = swing['from'] + swing['range'] * math.sin(progress * math.pi)
        elif self.dig is not None:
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
                    t_sz = config.TILE
                    game.screen.blit(art.cracks(stage), (round(self.dig[0] * t_sz - game._ox),
                                                         round(self.dig[1] * t_sz - game._oy)))
        draw_held(game.screen, self.tool_image, self, tool['hand_offset'], angle, game._ox, game._oy)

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
