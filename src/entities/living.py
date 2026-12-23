import math, random
from engine import move_towards
from src import art, audio, config, content, effects, fx, hooks, loot
from src.world.liquids import apply_physics, dominant

HIT_FLASH = config.COMBAT['hit_flash']



def enemy_hit(amount, attacker):
    # no enemy blow or arrow takes more than combat.enemy_damage_cap off a player (0 or null: no cap), except from
    # attackers with a tag of combat.enemy_damage_cap_exempt (the bosses)
    cap = config.COMBAT.get('enemy_damage_cap')
    tags = getattr(attacker, 'tags', ()) if attacker is not None else ()
    if cap and 'enemy' in tags and not any(t in tags for t in config.COMBAT.get('enemy_damage_cap_exempt', ())):
        return min(amount, cap)
    return amount


def held_draw_of(entity, pose):
    # a held item to draw (Living.draw_hires, ProxyEntity.draw_hires) from a pose: (item id, scale, hand offset, angle)
    item = content.items.get(pose[0]) if pose else None
    if item is None:
        return None
    image = art.item_image(item)
    (hx, hy), f = pose[2], entity.facing
    return ((image, pose[1] * config.ITEMS['pixels'] / image.get_width()), entity.center_x + hx * f,
            entity.center_y + hy, -pose[3] * f, f < 0, None)


class Living:
    liquid = None
    liquid_depth = 0.0
    swim_timer = 0.0
    walk_timer = 0.0
    step_timer = 0.0
    voice_timer = None
    fall_start = None
    safe_fall = False  # the next landing doesn't hurt (creatures a boss drops into the arena)
    _prev_vy = 0.0
    flash_time = 0.0
    held_draw = None
    last_attacker = None

    def draw_hires(self):
        """Draws the item queued by draw_held() at window resolution, darkened by the light where it is."""
        art.draw_additive_glow(self)
        held, self.held_draw = self.held_draw, None
        if held is None:
            return
        (surface, scale), x, y, angle, flip, *rest = held
        art.blit_rotated(self.scene, surface, scale, x, y, angle, flip, rest[0] if rest else None)

    def may_target(self, target, kind):
        # an enemy never notices (`aggro`) or shoots at (`shoot`) a player who doesn't have it on screen
        # (`combat.offscreen`; its center `margin` tiles past the edge, negative = inside it, so all of it shows),
        # except with a tag of `<kind>_exempt` (the goblins'
        # hive mind, the boss in its arena). Hired miners and other targets aren't asked
        off = config.COMBAT.get('offscreen')
        if not off or not off.get('enabled') or 'enemy' not in self.tags or 'player' not in getattr(target, 'tags', ()):
            return True
        if any(t in self.tags for t in off.get(kind + '_exempt', ())):
            return True
        view = getattr(self.scene, 'in_view_of', None)
        return view is None or view(target, self.center_x, self.center_y, off.get('margin', 0) * config.TILE)

    def held_pose(self):
        # what a creature holds this frame: (item id, scale, hand offset, angle) or None. draw() queues it and the
        # LAN state sends it (`hd`), so the clients draw the same weapon or tool (ProxyEntity)
        return None

    def queue_held(self):
        self.held_draw = held_draw_of(self, self.held_pose())

    def sound(self, key):
        sid = (self.definition.get('sounds') or {}).get(key)
        if sid:
            self.loud_sound(sid)

    def loud_sound(self, sound_id, gain=1.0):
        # a creature's sound reaches the LAN clients in earshot (the host simulates it); a player's own sounds don't
        # (each PC plays its teammates' from their state)
        if not self.has_tag('player') and hasattr(self.scene, 'play_near'):
            self.scene.play_near(sound_id, self.center_x, self.center_y, gain)
        else:
            audio.play(sound_id, self.center_x, self.center_y, gain)

    def update_voice(self, dt):
        voice = self.definition.get('voice')
        if not voice or self.dying is not None:
            return
        if self.voice_timer is None:
            self.voice_timer = random.uniform(*voice['interval'])
        self.voice_timer -= dt
        if self.voice_timer <= 0:
            self.voice_timer = random.uniform(*voice['interval'])
            self.loud_sound(voice['sound'])

    def setup_health(self, d):
        self.max_health = d.health
        self.health = d.health
        self.invulnerable = 0.0
        self.hurt_time = 0.0
        self.dying = None
        self.statuses = {}
        self.last_attacker = None

    def add_status(self, key, duration, speed_mult=1.0, interval=0.0, on_tick=None, on_end=None, **extra):
        if self.dead or self.destroyed or self.dying is not None:
            return
        st = dict(time=float(duration), speed_mult=float(speed_mult), interval=float(interval),
                  tick=float(interval), on_tick=on_tick, on_end=on_end, **extra)
        self.statuses[key] = st

    def speed_factor(self):
        statuses = getattr(self, 'statuses', None)
        if not statuses:
            return 1.0
        f = 1.0
        for st in statuses.values():
            f *= st.get('speed_mult', 1.0)
        return f

    def update_statuses(self, dt):
        statuses = getattr(self, 'statuses', None)
        if not statuses:
            return
        if self.dead or self.destroyed or self.dying is not None:
            statuses.clear()
            return
        for key in list(statuses):
            st = statuses.get(key)
            if st is None:
                continue
            st['time'] -= dt
            fn = st.get('on_tick')
            if fn is not None:
                iv = st.get('interval', 0.0)
                if iv <= 0:
                    fn(self, st, dt)
                else:
                    st['tick'] -= dt
                    if st['tick'] <= 0:
                        st['tick'] += iv
                        fn(self, st, iv)
            if self.dead or self.destroyed or self.dying is not None:
                statuses.clear()
                return
            if st['time'] <= 0:
                end = st.get('on_end')
                statuses.pop(key, None)
                if end is not None:
                    end(self, st)

    @property
    def dead(self):
        return self.health <= 0

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        if self.dead or self.destroyed or (self.invulnerable > 0 and not ignore_invulnerability):
            return False
        if hooks.has('before_damage'):
            ctx = hooks.modify('before_damage', {'amount': amount, 'source_x': source_x,
                                                 'knockback': knockback, 'crit': crit,
                                                 'attacker': attacker, 'cancel': False}, self)
            if ctx.get('cancel') or ctx['amount'] <= 0:
                return False
            amount, source_x, knockback, crit = ctx['amount'], ctx['source_x'], ctx['knockback'], ctx['crit']
            attacker = ctx.get('attacker', attacker)
        if attacker is not None:
            self.last_attacker = attacker
        d = self.definition
        amount = min(amount, self.health)
        self.health -= amount
        self.invulnerable = d.invulnerability * self.invulnerability_factor()
        self.hurt_time = 0.0
        self.flash_time = HIT_FLASH['duration']
        numbers = getattr(self.scene, 'damage_number', None)
        if numbers is not None:
            numbers(self, amount, crit)
        if knockback:
            if source_x is None:
                direction = -getattr(self, 'facing', 1)
            else:
                direction = 1 if self.center_x >= source_x else -1
            k = d.get('knockback_taken', 1)
            self.velocity = (direction * knockback[0] * k, -knockback[1] * k)
            self.on_knockback(d.get('knockback_stun', 0) * self.knockback_stun_factor())
        self.emit_hit(d.get('hit_particles'))
        self.bleed()
        self.sound('death' if self.dead else 'hurt')
        self.on_damaged(amount)
        if attacker is not None and not self.dead:
            effects.strike(self, attacker, self.scene)
        hooks.emit('after_damage', self, amount, source_x, crit)
        if self.dead:
            self.die()
        return True

    def invulnerability_factor(self):
        return 1.0

    def fall_immune(self):
        return False

    def immune_to(self, tags):
        # whether something with these tags can't hurt it: the definition's `immune` tags (the stone golem: the
        # stalactites); the player overrides it with its effects (fire resistance)
        immune = self.definition.get('immune')
        return bool(immune) and not set(immune).isdisjoint(tags)

    def knockback_stun_factor(self):
        return 1.0

    def on_damaged(self, amount):
        pass

    def on_knockback(self, seconds):
        pass

    def bleed(self):
        blood = self.definition.get('blood')
        if blood and self.scene is not None:
            fx.bleed(self.scene, self.center_x, self.center_y, self.rect.bottom, blood)

    def emit_hit(self, effect):
        fx = getattr(self.scene, 'particles', None)
        if fx is not None and effect:
            fx.play(effect, self.center_x, self.center_y, color=self.definition.get('hit_color'))

    def update_hurt(self, dt):
        self.update_statuses(dt)
        self.flash_time = max(0.0, self.flash_time - dt)
        if self.flash_time > 0:
            self.invulnerable -= dt
            self.hurt_time += dt
            self.tint = tuple(HIT_FLASH['color'])
            return
        if self.invulnerable <= 0:
            self.tint = self.status_tint()
            return
        self.invulnerable -= dt
        self.hurt_time += dt
        blink = self.definition.hurt_blink
        on = math.sin(self.hurt_time * blink['speed'] * math.tau) > -0.3
        self.tint = tuple(blink['color']) if on and self.invulnerable > 0 else self.status_tint()

    def status_tint(self):
        # a status with a `tint` (poisoned: green) colors the creature while it lasts
        for st in (getattr(self, 'statuses', None) or {}).values():
            if st.get('tint'):
                return tuple(st['tint'])
        return None

    def update_liquid(self, dt):
        x, y, w, h = self.outer_rect
        found = self.world.liquids.touching(x, y, w, h)
        for liquid in found:
            liquid.call('on_entity_touch', self, dt)
        liquid, depth = dominant(found)
        if liquid is not None and self.liquid is None:
            self.splash(liquid)
        self.liquid, self.liquid_depth = liquid, depth

    def _contact_block(self, side, hook):
        world = getattr(self, 'world', None)
        if world is None:
            return None
        x, y, w, h = self.outer_rect
        probe_y = (y - 2) if side == 'bottom' else (y + h + 1)
        ty = world.to_tile(x, probe_y)[1]
        tx0 = world.to_tile(x + 1, probe_y)[0]
        tx1 = world.to_tile(x + w - 1, probe_y)[0]
        for tx in range(tx0, tx1 + 1):
            block = world.block_at(tx, ty)
            if block is not None and block.hook(hook) is not None:
                return block, tx, ty
        return None

    def _check_ceiling_spike(self):
        if self.liquid is not None or self.dead or self.dying is not None:
            return
        hit = self._contact_block('bottom', 'on_ceiling_hit')
        if hit is not None:
            block, tx, ty = hit
            block.call('on_ceiling_hit', self, tx, ty)

    def update_fall(self, grounded):
        self._check_ceiling_spike()
        if self.liquid is not None:
            self.fall_start = None
            self._prev_vy = self.velocity[1]
            return
        if not grounded:
            if self.fall_start is None or self.y < self.fall_start:
                self.fall_start = self.y
            self._prev_vy = self.velocity[1]
            return
        if self.fall_start is not None:
            height = (self.y - self.fall_start) / config.TILE
            self.fall_start = None
            if height >= config.AUDIO['land_min_height']:
                self.sound('land')
            self.on_land(height)
            fall = self.definition.get('fall_damage')
            safe, self.safe_fall = self.safe_fall, False
            fall_dmg = (math.ceil((height - fall['min_height']) * fall['per_block'])
                        if (fall and not safe and height > fall['min_height'] and not self.fall_immune()) else 0)
            land_dmg, land_hit = 0, None
            if not safe:
                hit = self._contact_block('top', 'on_land_hit')
                if hit is not None:
                    block, tx, ty = hit
                    dmg = block.call('on_land_hit', self, tx, ty, height, default=0) or 0
                    if dmg > 0:
                        land_dmg, land_hit = dmg, (block, tx, ty)
            amount = max(fall_dmg, land_dmg)
            if amount > 0:
                if land_hit is not None:
                    block, tx, ty = land_hit
                    block.call('on_land_damage', self, tx, ty, amount)
                elif self.damage(amount, ignore_invulnerability=True):
                    self.on_fall_damage(amount)
        self._prev_vy = self.velocity[1]

    def on_land(self, height):
        pass

    def on_fall_damage(self, amount):
        pass

    def update_web(self):
        if self.dying is not None:
            return
        for block in self.world.overlap_blocks(*self.outer_rect):
            block.call('on_overlap', self)

    def swimming(self):
        return self.liquid is not None and self.liquid_depth >= self.liquid.physics['min_depth']

    def update_drag(self, dt):
        if self.swimming():
            p = self.liquid.physics
            apply_physics(self, self.liquid, dt, self.scene.space.gravity[1], max_rise=p['max_rise'])

    def head_liquid(self):
        return self.world.liquids.at_point(self.center_x, self.y + self.definition.head_offset)

    def swim(self, dt, up, down):
        liquid = self.liquid
        s = liquid.swim
        under = self.head_liquid() is not None
        self.swim_timer -= dt
        vx, vy = self.velocity
        if up:
            if under:
                vy = move_towards(vy, -s['speed'], s['accel'] * dt)
            elif self.swim_timer <= 0:
                vy = -self.jump_speed * s['jump']
                self.swim_timer = s['jump_cooldown']
                audio.play_for(liquid, 'swim', self.center_x, self.center_y)
        self.velocity = (vx, vy)
        dive = liquid.physics['dive_fall'] if down else None
        apply_physics(self, liquid, dt, self.gravity, max_fall=dive, max_rise=s['speed'] if under else None)

    def update_bob(self):
        d = self.definition
        walking = self.on_ground and abs(self.velocity[0]) > d.walk_min_speed
        bob = d.walk_bob['pixels'] if walking and math.sin(self.game.time * d.walk_bob['speed']) > 0 else 0
        self.image_offset_y = d.image_offset[1] - bob
        return walking

    def particles(self, effect, color=None):
        fx = getattr(self.scene, 'particles', None)
        if fx is not None and effect:
            x, y, w, h = self.outer_rect
            fx.play(effect, x + w / 2, y + h - 1, color=color)

    def on_jump(self):
        self.particles(self.definition.get('jump_particles'))
        self.sound('jump')

    def emit_steps(self, dt, moving, speed):
        d = self.definition
        self.walk_timer -= dt
        moving = moving and abs(self.velocity[0]) > speed * d.walk_particle_min_speed
        if moving and self.walk_timer <= 0:
            self.walk_timer = d.walk_particle_interval
            self.particles(d.get('walk_particles'))
        self.step_sounds(dt, moving)

    def step_sounds(self, dt, moving):
        self.step_timer -= dt
        if moving and self.step_timer <= 0:
            self.step_timer = self.definition.get('step_interval', 0)
            surface = self.surface_step()
            if surface:
                self.loud_sound(surface, self.definition.get('step_gain', 1.0))
            else:
                self.sound('step')

    def surface_step(self):
        world = getattr(self, 'world', None)
        if not self.definition.get('surface_steps') or world is None:
            return None
        x, y, w, h = self.outer_rect
        block = world.block_at(*world.to_tile(x + w / 2, y + h + 1))
        return (block.get('sounds') or {}).get('step') if block is not None else None

    def splash(self, liquid):
        s = liquid.get('splash')
        fx = getattr(self.scene, 'particles', None)
        if not s or fx is None or abs(self.velocity[1]) < s['min_speed']:
            return
        x, y, w, h = self.outer_rect
        top = self.world.liquids.surface_y(x + w / 2, y + h - 1)
        fx.play(s['particles'], x + w / 2, y + h if top is None else top, color=liquid.particle_color)
        audio.play_for(liquid, 'splash', x + w / 2, y + h if top is None else top)

    def spawn_death_drops(self):
        scene = getattr(self, 'scene', None)
        if scene is None or not hasattr(scene, 'add_drop') or getattr(scene, 'is_net_client', lambda: False)():
            return
        hooks.emit('entity_killed', self, scene)
        killer = self.last_attacker
        if killer is not None and 'player' in getattr(killer, 'tags', ()):
            hooks.emit('player_kill', killer, self, scene)
            if hasattr(scene, 'note_kill'):
                scene.note_kill(self)
        d = self.definition
        table_id = d.get('loot')
        if table_id and table_id in content.loot:
            depth = max(0, self.world.depth_at(*self.world.to_tile(self.center_x, self.center_y))) if self.world else 0
            for item_id, count in loot.roll(content.loot[table_id], depth).items():
                for _ in range(count):
                    scene.add_drop(item_id, self.center_x, self.center_y, pickup_delay=config.DROPS['loot_pickup_delay'])
        # what came out of a container (`spawns.replace_loot`, the mimic) drops the loot that container would have had
        carried = getattr(self, 'carried_loot', None)
        if carried and hasattr(scene, 'spawn_loot'):
            tx, ty, table = carried
            scene.spawn_loot((tx, ty), table, at=(self.center_x, self.center_y))
        drops = d.get('drops')
        if not drops:
            return
        entries = drops if isinstance(drops, list) else [drops]
        for entry in entries:
            if random.random() >= entry.get('chance', 1.0):
                continue
            item_id = entry.get('item')
            if item_id is None and entry.get('tag'):
                pool = content.items.tagged(entry['tag'])
                item_id = random.choice(pool).id if pool else None
            if not item_id:
                continue
            lo, hi = entry.get('count', [1, 1])
            # `count_weights`: the weight of each count from lo to hi (the stone golem: 0, 1 or 2 coins, 1 most often)
            weights = entry.get('count_weights')
            n = random.choices(range(lo, hi + 1), weights=weights)[0] if weights else random.randint(lo, hi)
            for _ in range(n):
                scene.add_drop(item_id, self.center_x, self.center_y, pickup_delay=config.DROPS['loot_pickup_delay'])

    def die(self):
        anim = self.definition.get('death_animation')
        if not anim:
            self.spawn_death_drops()
            self.emit_hit(self.definition.get('death_particles'))
            self.destroy()
            return
        vx, vy = self.velocity
        self.dying = 0.0
        # never asleep while dying (update culling): the animation ends with its drops even far from everyone
        self.update_offscreen = self.simulate_offscreen = self.collide_offscreen = True
        self.spin = 1 if vx >= 0 else -1
        self.base_light = self.light
        self.velocity = (vx, min(vy, -anim['hop']))

    def update_death(self, dt):
        if self.dying is None:
            return False
        anim = self.definition.death_animation
        self.dying += dt
        k = min(1.0, self.dying / anim['duration'])
        self.image_rotation = -self.spin * anim['spin'] * k
        self.image_alpha = round(255 * (1 - k))
        flash = anim['flash']
        self.tint = (flash[0], flash[1], flash[2], round(flash[3] * (1 - k))) if k < 1 else None
        if self.base_light:
            self.light = dict(self.base_light, intensity=self.base_light.get('intensity', 1.0) * (1 - k))
        if k >= 1:
            self.spawn_death_drops()
            self.emit_hit(self.definition.get('death_particles'))
            self.destroy()
        return True
