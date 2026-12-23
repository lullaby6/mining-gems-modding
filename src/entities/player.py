import math, random
from engine import PlatformerBody, gfx
from src import art, audio, config, content, effects, fx, hooks, settings
from src.entities.entity import entity_image
from src.entities import melee
from src.entities.living import Living, enemy_hit
from src.entities.grapple import Grapple
from src.entities.remote_player import apply_corpse_visuals, draw_revive_fx
from src.effects import ActiveEffects, Swirl
from src.inventory import Inventory

C = config.CONTROLS
REV = config.NET['revive']
MOVE_KEYS = ('left', 'right', 'jump', 'down')
MOVEMENT = ('run_speed', 'ground_accel', 'air_accel', 'jump_margin', 'jump_cut', 'max_fall', 'fast_fall',
            'coyote_time', 'jump_buffer', 'hold_to_jump', 'hold_jump_delay', 'jump_cooldown', 'wall_probe_inset', 'corner_radius',
            'mass', 'friction')


_hotkeys = (None, {})


def item_hotkeys():
    # items with `"hotkey": <action>` (the map: `map`, M): that action's key calls their `on_hotkey` hook
    global _hotkeys
    if _hotkeys[0] != content.generation:
        found = {}
        for item in content.items:
            if item.get('hotkey'):
                found.setdefault(item.hotkey, set()).add(item.id)
        _hotkeys = (content.generation, found)
    return _hotkeys[1]


def held_image(item, scale):
    image = art.item_image(item)
    return image, scale * config.ITEMS['pixels'] / image.get_width()


def draw_held(screen, image, entity, hand_offset, angle, ox, oy, hide=None):
    """Queues the held item: Living.draw_hires draws it at window resolution after the zoom, so it rotates
    without breaking its pixels. `screen`, `ox`, `oy` are kept for the callers but no longer used. `hide`: a world
    rect where the item isn't drawn (the part of a stuck pickaxe that's inside the block)."""
    entity.held_draw = (image, entity.center_x + hand_offset[0] * entity.facing,
                        entity.center_y + hand_offset[1], -angle * entity.facing, entity.facing < 0, hide)


WHEEL = config.load_data('ui/hud.json')['wheel']
CYCLE = config.INVENTORY['hotbar']['cycle']

class Player(Living, PlatformerBody):
    def __init__(self, definition, x, y, world=None):
        d = definition
        w, h = d.size
        ox, oy = d.image_offset
        super().__init__(x=x, y=y, z=d.get('z', 5), width=w, height=h, image=entity_image(d),
                         image_offset_x=ox, image_offset_y=oy, tags=[d.id], jump_height=d.jump_height * config.TILE,
                         controls={k: C[k] for k in MOVE_KEYS},
                         **{k: d.data[k] for k in MOVEMENT if k in d.data})
        self.definition = d
        self.world = world
        self.inventory = Inventory(tool=d.tool)
        for item_id, count in d.get('start_items', {}).items():
            self.inventory.add(item_id, count, new=False)
        self.selected = 0
        self.hearts = 0
        self.map_return = None
        self.mine_lock = False
        self.wheel = None
        self.cooldowns = {}
        self.effects = ActiveEffects()
        self.effect_ticks = {}     # effect id -> seconds to its next tick (poison, on_effect_update)
        self.swirl = Swirl()
        self.held_images = {}
        self.held_fire, self.held_fire_t = None, 0.0
        self.target = None
        self.mining = None
        self.mine_progress = 0.0
        self.swing = 0.0
        self.walk_timer = 0.0
        self.fall_start = None
        self.climbing = False
        self.climb_ignore = 0.0
        self.vine_top = 0.0
        self.vine_jump = None
        self.slowed = False
        self.light = self.base_light = d.get('light')
        self.setup_health(d)
        self.base_max_health = d.health
        self.charm_hp_pool = None
        self.breath = d.breath['seconds']
        self.holding_breath = False
        self.drown_timer = 0.0
        self.swim_timer = 0.0
        self.bubble_timer = 0.0
        self.attack_timer = 0.0
        self.attack_anim = 0.0
        self.attack_swing_time = 0.01
        self.swing_angle = 0.0
        self.parry_time, self.parried = 0.0, set()
        self.held_blows = []   # enemy blows waiting combat.melee_parry.window seconds: a swing back parries them
        self.enemy = None
        self.base_run_speed = self.run_speed
        self.sneaking = False
        self.sprinting = False
        self.stamina = d.sprint['stamina']
        self.stamina_delay = 0.0
        self.exhausted = False
        self.tap_dir, self.tap_timer, self.tap_sprint = 0, 0.0, 0
        self.sprint_dust_timer = 0.0
        self.autojump_timer = 0.0
        self.place_repeat = 0.0
        self.autojump_push = 0.0
        self.squash = [1.0, 1.0]
        self.strike_time = 0.0
        self.strike_offset = (0, 0)
        self.death_time = None
        self.hang = None
        self.hang_cooldown = 0.0
        self.grapple = None
        self.boomerang = None
        self.jumped_this_frame = False
        self.base_air_accel = self.air_accel
        self.recoil_time, self.recoil_dir = 0.0, 0
        self.stuck_time = 0.0
        self.combo_count, self.combo_timer, self.riposte_time, self.crit_ready = 0, 0.0, 0.0, False
        self.wall_sliding, self.wall_dust, self.wall_scrape = 0, 0.0, 0.0
        self.long_jumping, self.long_jump_air, self.sprint_recent = False, False, 0.0
        self.dash_time = 0.0
        self.dash_cd = 0.0
        self.dash_dir = (0, 0)
        self.dash_air = 0
        self.dash_trail = 0.0
        self.dash_tap_dir = 0
        self.dash_tap_timer = 0.0
        self.hive_pending = 0
        self.hive_timer = 0.0
        self.fury_timer = 0.0
        self.reviving = None
        self.being_revived = 0.0
        self.revive_source = None
        self._revive_cd = 0.0
        self.chat_text = None
        self.chat_time = 0.0
        self.sync_charms(heal=False)

    def sync_charms(self, heal=True):
        """Rebuilds cached O(1) charm multipliers/specs from equipped charm slots and updates max health cleanly."""
        self._equipped_charms = []
        self._charm_dash = None
        self._charm_fury = None
        self._charm_gathering = None
        self._charm_hive = None
        self._charm_thorns = None
        self._charm_kb = [1.0, 1.0]
        self._charm_attack_reach = 1.0
        self._charm_mining_reach = 1.0
        self._charm_attack_speed = 1.0
        self._charm_mining_speed = 1.0
        self._charm_invuln = 1.0
        self._charm_stun = 1.0
        self._charm_recoil = 1.0
        self._charm_max_hp = 0
        for s in self.inventory.charms:
            if s is None:
                continue
            item = content.items.get(s['item'])
            c = item.get('charm') if item is not None else None
            if not c:
                continue
            self._equipped_charms.append(item)
            if 'dash' in c:
                self._charm_dash = c['dash']
            if 'fury' in c:
                self._charm_fury = c['fury']
            if 'gathering' in c:
                self._charm_gathering = c['gathering']
            if 'hiveblood' in c:
                self._charm_hive = c['hiveblood']
            if 'thorns' in c:
                self._charm_thorns = c['thorns']
            if 'knockback_mult' in c:
                self._charm_kb[0] *= c['knockback_mult'][0]
                self._charm_kb[1] *= c['knockback_mult'][1]
            self._charm_attack_reach *= c.get('attack_reach', 1.0)
            self._charm_mining_reach *= c.get('mining_reach', 1.0)
            self._charm_attack_speed *= c.get('attack_speed', 1.0)
            self._charm_mining_speed *= c.get('mining_speed', 1.0)
            self._charm_invuln *= c.get('invulnerability', 1.0)
            self._charm_stun *= c.get('knockback_stun', 1.0)
            self._charm_recoil *= c.get('recoil', 1.0)
            self._charm_max_hp += c.get('max_health', 0)
        old_max = self.max_health
        new_max = self.base_max_health + self.hearts + self._charm_max_hp
        if new_max != old_max:
            self.max_health = new_max
            if new_max > old_max and heal:
                delta = new_max - old_max
                avail = delta if self.charm_hp_pool is None else self.charm_hp_pool
                add = min(delta, avail)
                self.health = min(new_max, self.health + add)
                self.charm_hp_pool = max(0, avail - add)
            elif new_max < old_max:
                overflow = max(0, self.health - new_max)
                self.charm_hp_pool = overflow if self.charm_hp_pool is None else self.charm_hp_pool + overflow
                self.health = min(self.health, new_max)
        if self._charm_hive is None:
            self.hive_pending, self.hive_timer = 0, 0.0
        if self._charm_dash is None:
            self.dash_time = 0.0
            self.dash_tap_dir, self.dash_tap_timer = 0, 0.0

    def has_charm(self, item_id):
        return any(c.id == item_id for c in self._equipped_charms)

    def get_charm(self, item_id):
        return next((c for c in self._equipped_charms if c.id == item_id), None)

    def fury_active(self):
        return self._charm_fury is not None and not self.dead and self.health <= self._charm_fury['at_health']

    def damage_factor(self):
        k = self.effects.factor('damage')
        if self.fury_active():
            k *= self._charm_fury['damage_mult']
        return hooks.modify('player_stat', k, self, 'damage')

    def invulnerability_factor(self):
        return hooks.modify('player_stat', self._charm_invuln, self, 'invulnerability')

    def knockback_stun_factor(self):
        return hooks.modify('player_stat', self._charm_stun, self, 'knockback_stun')

    def recoil_factor(self):
        return hooks.modify('player_stat', self._charm_recoil, self, 'recoil')

    def start_recoil(self, angle):
        # Hollow Knight style: a melee hit pushes you back, away from where you struck, for a few frames at a fixed
        # speed (controls ignored meanwhile). Only for strikes close to horizontal (recoil.max_angle); a charm with
        # "recoil": 0 (or the player_stat hook) turns it off
        r = self.definition.recoil
        dx = math.cos(angle)
        if abs(dx) < math.cos(math.radians(r['max_angle'])) or self.recoil_factor() <= 0:
            return
        if self.hang is not None or self.climbing or self.dash_time > 0 or self.grapple is not None:
            return
        self.recoil_dir = -1 if dx > 0 else 1
        self.recoil_time = r['time']

    def pogo(self, angle):
        # Hollow Knight's pogo: a hit striking downwards (within pogo.max_angle of straight down) while in the air
        # bounces you up pogo.height tiles, whatever you were falling at; it also resets the fall (no fall damage).
        # Like in Hollow Knight, turning the recoil off (Steady Body) doesn't turn the pogo off
        p = self.definition.pogo
        if self.on_ground or math.sin(angle) < math.cos(math.radians(p['max_angle'])):
            return False
        if self.hang is not None or self.climbing or self.grapple is not None or self.liquid is not None:
            return False
        speed = math.sqrt(2 * self.gravity * p['height'] * config.TILE)
        self.velocity = (self.velocity[0], -speed)
        self.fall_start = None
        self.recoil_time = 0.0
        self.sound('pogo')
        hooks.emit('player_pogo', self)
        for item in self._equipped_charms:
            item.call('on_charm_event', self, 'pogo')
        return True

    def pogo_tile(self, angle, reach):
        # the first block along the strike that's tagged for pogo (pogo.block_tags: the stalagmite), within reach and
        # with nothing solid in between
        p, world = self.definition.pogo, self.world
        cx, cy, ca, sa = self.center_x, self.center_y, math.cos(angle), math.sin(angle)
        d = p['scan_step']
        while d <= reach:
            tile = world.to_tile(cx + ca * d, cy + sa * d)
            block = world.block_at(*tile)
            if block is not None and block.has_tag(*p['block_tags']):
                return tile
            if world.is_solid(*tile):
                return None
            d += p['scan_step']
        return None

    def pogo_swing(self):
        # striking down at a pogo block in midair swings instead of mining it, and bounces off it (Player.pogo)
        p = self.definition.pogo
        if self.on_ground or self.tool is None or self.attack_timer > 0 or self.liquid is not None:
            return False
        angle = self.aim_angle()
        if math.sin(angle) < math.cos(math.radians(p['max_angle'])) or not self.using_mouse():
            return False
        tile = self.pogo_tile(angle, self.tool.attack['reach'] * config.TILE * self._charm_attack_reach)
        if tile is None:
            return False
        self.swing_at(pogo_tile=tile)
        return True

    def pogo_hit_fx(self, tile):
        block = self.world.block_at(*tile)
        if block is None:
            return
        x, y = self.world.tile_center(*tile)
        audio.play_for(block, 'mine', x, y)
        emitter = getattr(self.scene, 'particles', None)
        if emitter is not None and block.get('mine_particles'):
            emitter.play(block.get('mine_particles'), x, y, color=block.get('particle_color'))

    def recoil(self, angle):
        if not self.pogo(angle):
            self.start_recoil(angle)

    def update_unstuck(self, dt):
        # if the body ends up inside solid blocks (more than unstuck.inset px deep) for unstuck.delay seconds, it's moved
        # to the nearest spot where it fits (standing on the bottom of a free tile, up to unstuck.radius tiles away)
        # and pushed that way at unstuck.push px/s
        u = self.definition.unstuck
        x, y, w, h = self.outer_rect
        i = u['inset']
        if self.hang is not None or not self.world.rect_hits_solid(x + i, y + i, w - 2 * i, h - 2 * i):
            self.stuck_time = 0.0
            return
        self.stuck_time += dt
        if self.stuck_time < u['delay']:
            return
        spot = self.free_spot(u['radius'])
        if spot is None:
            return
        ox, oy = spot
        dx, dy = ox - x, oy - y
        d = math.hypot(dx, dy) or 1.0
        self.x, self.y = self.x + dx, self.y + dy
        self.velocity = (dx / d * u['push'], dy / d * u['push'])
        self.fall_start = None
        self.stuck_time = 0.0
        g = self.grapple
        if g is not None and g.state == 'stuck':
            # a shorter rope would drag the body right back in
            g.length = min(g.max_length(), max(g.length, math.hypot(g.x - self.center_x, g.y - self.center_y)))
            if g.joint is not None:
                g.joint.max = g.length

    def free_spot(self, radius):
        # top-left of the outer rect, centered on the closest tile where the whole body fits, with its feet on the
        # bottom of the tile
        world, t = self.world, config.TILE
        x, y, w, h = self.outer_rect
        cx, cy = x + w / 2, y + h / 2
        ptx, pty = world.to_tile(cx, cy)
        best, best_d = None, None
        for ty in range(pty - radius, pty + radius + 1):
            for tx in range(ptx - radius, ptx + radius + 1):
                if world.is_solid(tx, ty):
                    continue
                left, top, _, _ = world.tile_rect(tx, ty)
                ox, oy = left + (t - w) / 2, top + t - h
                if world.rect_hits_solid(ox, oy, w, h):
                    continue
                d = math.hypot(ox + w / 2 - cx, oy + h / 2 - cy)
                if best_d is None or d < best_d:
                    best, best_d = (ox, oy), d
        return best

    def try_long_jump(self):
        # long_jump: jumping with sneak held while running (or up to long_jump.grace s after) is a low, long jump that
        # keeps its speed in the air (low air_accel) until landing
        lj, c = self.definition.long_jump, self.controls
        if (c is None or self.sprint_recent <= 0 or self.liquid is not None or self.climbing or self.grapple is not None
                or not self.game.input.key(C['sneak'])):
            return
        self.long_jumping, self.long_jump_air, self.sneaking, self.sprint_recent = True, False, False, 0.0
        self.air_accel = lj['air_accel']
        self.velocity = (self.facing * lj['speed'], -math.sqrt(2 * self.gravity * lj['height'] * config.TILE))
        self.squash = list(self.definition.squash['jump'])
        self.sound('long_jump')

    def end_long_jump(self):
        if self.long_jumping:
            self.long_jumping = False
            if self.grapple is None:
                self.air_accel = self.base_air_accel

    def update_wall_slide(self, dt):
        # wall_slide: falling in the air while holding towards a wall slides down it at wall_slide.max_fall, with dust;
        # it isn't a fall (no fall damage builds up). It spends a little stamina (a full bar lasts `grip` seconds,
        # Player.tire): out of it you can't slide until it refills (can_grip), like hanging, and you fall
        w, inp = self.definition.wall_slide, self.game.input
        self.wall_sliding = 0
        if (self.on_ground or self.velocity[1] <= 0 or self.liquid is not None or self.climbing or self.hang is not None
                or self.grapple is not None or self.dash_time > 0 or self.controls is None
                or not self.game.has_input(self.scene)):
            return
        move = inp.axis(C['left'], C['right'])
        side = 1 if move > 0 else -1 if move < 0 else 0
        if not side or not self.touching_wall(side) or not self.can_grip():
            return
        if w.get('grip') and self.tire(w['grip'], dt):
            self.fall_start = self.y      # worn out: the fall counts from where it let go
            return
        self.wall_sliding = side
        self.max_fall = min(self.max_fall, w['max_fall'])
        if self.velocity[1] > w['max_fall']:
            self.velocity = (self.velocity[0], w['max_fall'])
        self.fall_start = self.y
        self.wall_scrape -= dt
        if self.wall_scrape <= 0 and w.get('sound_interval'):
            self.wall_scrape = w['sound_interval']
            self.sound('wall_slide')
        self.wall_dust -= dt
        emitter = getattr(self.scene, 'particles', None)
        if self.wall_dust <= 0 and emitter is not None and w.get('particles'):
            self.wall_dust = w['interval']
            x, y, ww, h = self.outer_rect
            emitter.play(w['particles'], x + ww if side > 0 else x, y + h / 2, count=1)

    def update_recoil(self, dt):
        if self.recoil_time <= 0:
            return
        self.recoil_time -= dt
        if self.recoil_time <= 0 or self.touching_wall(self.recoil_dir) or self.hang is not None or self.climbing:
            self.recoil_time = 0.0
            self.stunned = 0.0
            self.velocity = (0.0, self.velocity[1])
            return
        self.stunned = max(getattr(self, 'stunned', 0.0), dt * 2)
        speed = self.definition.recoil['speed'] * self.recoil_factor()
        self.velocity = (self.recoil_dir * speed, self.velocity[1])

    def charm_overlay(self, item_id):
        """HUD feedback for an equipped charm icon: (fraction 0..1, kind) or None."""
        item = content.items.get(item_id)
        return item.call_first('charm_overlay', self) if item is not None else None

    def update_charms(self, dt):
        self.dash_cd = max(0.0, self.dash_cd - dt)
        self.dash_tap_timer = max(0.0, self.dash_tap_timer - dt)
        if self._charm_dash is None:
            self.dash_time = 0.0
            self.dash_tap_dir, self.dash_tap_timer = 0, 0.0
        inp = self.game.input
        if (self.controls is not None and self.game.has_input(self.scene) and not self.wheel_open()
                and inp.key_pressed(C['charm_activate'])):
            for item in self._equipped_charms:
                item.call('on_charm_activate', self)
        for item in self._equipped_charms:
            item.call('on_charm_update', self, dt)

    def refresh_controls(self):
        if getattr(self, 'game', None) is not None and self.game.is_overlay_open('chat'):
            self.controls = None
            return
        self.controls = {k: C[k] for k in MOVE_KEYS}

    def using_mouse(self):
        held_down = self.game.input.mouse(config.MINE_BUTTON)
        if self.mine_lock:
            if held_down:
                return False
            self.mine_lock = False
        return self.holding_tool and self.game.has_input(self.scene) and held_down and not self.wheel_open()

    @property
    def held(self):
        return self.inventory.hotbar_slot(self.selected)

    @property
    def tool(self):
        """The held item if it's a tool (pickaxe): without one you can't mine or attack."""
        held = self.held
        item = content.items[held['item']] if held is not None else None
        return item if item is not None and item.get('tool') else None

    @property
    def holding_tool(self):
        return self.tool is not None

    def draw_hires(self):
        if self.grapple is not None:
            self.grapple.draw()
        super().draw_hires()
        if self.dead and self.visible and self.being_revived > 0 and self.revive_source is not None:
            draw_revive_fx(self.game, self.revive_source, (self.center_x, self.center_y), self.being_revived)

    def held_image(self, item):
        if item.id not in self.held_images:
            self.held_images[item.id] = held_image(item, item.get('held_scale', 1))
        return self.held_images[item.id]

    def update_hotbar(self, dt):
        inp = self.game.input
        self.effects.update(dt)
        for gone in [e for e in self.effect_ticks if e not in self.effects.left]:
            del self.effect_ticks[gone]
        if not self.dead:
            self.effects.call('on_effect_update', self, dt)
            self.tint = effects.tint_of(self.effects.ids())    # poisoned: green
        self.swirl.update(self, [] if self.dead else self.effects.ids(), dt)
        for group in list(self.cooldowns):
            self.cooldowns[group] -= dt
            if self.cooldowns[group] <= 0:
                del self.cooldowns[group]
        self.update_light()
        if not self.game.has_input(self.scene) or self.controls is None:
            return
        controls = config.CONTROLS
        for k in range(len(self.inventory.hotbar)):
            if any(inp.key_pressed(key) for key in controls.get(f'hotbar_{k + 1}', ())):
                if not (k == self.selected and self.cycle_slot(k)):
                    self.select(k)
        for action, ids in item_hotkeys().items():
            if any(inp.key_pressed(key) for key in controls.get(action, ())):
                self.use_hotkey(ids)
        if self.update_wheel(dt, inp, controls['cycle_item']):
            return
        self.place_repeat = max(0.0, self.place_repeat - dt)
        if inp.mouse_pressed(config.MINE_BUTTON):
            held = self.held
            item = content.items[held['item']] if held is not None else None
            if item is not None and item.hook('on_primary') is not None:
                if self.cooldown_left(item.id) <= 0:
                    item.call_first('on_primary', self)
            elif not self.usable(held):
                self.grab_tool()
        picker = getattr(self.scene, 'drop_picker', None)
        if not config.ZOOM_ENABLED and inp.wheel_y and not (picker is not None and picker.active):
            self.scroll_hotbar(-inp.wheel_y)
        if inp.mouse_pressed(config.USE_BUTTON):
            self.use_held()
        self.hold_place(inp)

    def use_hotkey(self, ids):
        # the first of those items: in the hotbar (its slot goes to the hook), else anywhere in the inventory
        inv = self.inventory
        for k in range(len(inv.hotbar)):
            s = inv.hotbar_slot(k)
            if s is not None and s['item'] in ids:
                content.items[s['item']].call_first('on_hotkey', self, k)
                return
        for s in inv.slots[:inv.size]:
            if s is not None and s['item'] in ids:
                content.items[s['item']].call_first('on_hotkey', self, None)
                return

    def hold_place(self, inp):
        # keep a button held while moving (climbing a ladder, walking a tunnel) and it keeps placing blocks
        held = self.held
        item = content.items[held['item']] if held is not None else None
        if item is None or not item.get('places') or self.place_repeat > 0 or self.mine_lock:
            return
        if inp.mouse(config.MINE_BUTTON) or (inp.mouse(config.USE_BUTTON) and not item.get('throws')):
            self.place(item)

    def usable(self, stack):
        item = content.items[stack['item']] if stack is not None else None
        return item is not None and (item.script is not None or bool(item.get('tool')))

    def cyclable(self, stack):
        # what the slot cycler moves: usable items, never the map nor one that's out (grappling hook, boomerang)
        return self.usable(stack) and not stack.get('in_use') and not self.opens_map(stack)

    def cycle_list(self, k):
        # inventory slots of hotbar slot k's cycle (the hotbar slot first); empty if that slot holds something else
        hand = self.inventory.hotbar_slot(k)
        if not (CYCLE['enabled'] and settings.get('slot_cycler')) or (hand is not None and not self.cyclable(hand)):
            return []
        return self.inventory.cycle_slots(k, self.cyclable)

    def cycle_slot(self, k):
        # pressing the key of the slot that's already selected swaps it with the next usable item of its column
        if not self.cycle_list(k) or not self.inventory.cycle(k, self.cyclable):
            return False
        audio.play(CYCLE['sound'])
        return True

    def wheel_slots(self):
        return [k for k in range(len(self.inventory.hotbar)) if self.usable(self.inventory.hotbar_slot(k))]

    def wheel_layout(self):
        # screen positions of the wheel's slots around the player, clockwise from the top
        slots = self.wheel_slots()
        cx, cy = self.game.camera.world_to_screen(self.center_x, self.center_y)
        step = 2 * math.pi / max(1, len(slots))
        start = math.radians(WHEEL['start_angle'])
        return (cx, cy), [(k, cx + math.cos(start + i * step) * WHEEL['radius'], cy + math.sin(start + i * step) * WHEEL['radius'])
                          for i, k in enumerate(slots)]

    def wheel_pick(self):
        (cx, cy), layout = self.wheel_layout()
        inp = self.game.input
        if math.hypot(inp.mouse_x - cx, inp.mouse_y - cy) < WHEEL['dead_zone']:
            return self.wheel['choice']
        return min(layout, key=lambda s: math.hypot(inp.mouse_x - s[1], inp.mouse_y - s[2]))[0]

    def update_wheel(self, dt, inp, keys):
        # tap the key: next usable item. Hold it: a wheel of the usable items, pick with the mouse, release to take it
        w = self.wheel
        if w is None:
            if any(inp.key_pressed(key) for key in keys):
                self.wheel = dict(time=0.0, open=False, choice=self.selected)
            return False
        w['time'] += dt
        if not w['open'] and w['time'] >= WHEEL['hold'] and len(self.wheel_slots()) > 1:
            w['open'] = True
            audio.play(WHEEL['open_sound'])
        if w['open']:
            choice = self.wheel_pick()
            if choice != w['choice']:
                w['choice'] = choice
                audio.play(WHEEL['hover_sound'])
        held = any(inp.key(key) for key in keys)
        if held and not (w['open'] and inp.mouse_pressed(config.MINE_BUTTON)):
            return w['open']
        if w['open']:
            if w['choice'] in self.wheel_slots():
                self.select(w['choice'])
            self.mine_lock = True
        else:
            self.cycle_item()
        self.wheel = None
        return True

    def wheel_open(self):
        return self.wheel is not None and self.wheel['open']

    def cycle_item(self):
        size = len(self.inventory.hotbar)
        for step in range(1, size):
            k = (self.selected + step) % size
            if self.usable(self.inventory.hotbar_slot(k)):
                self.select(k)
                return

    def tool_slot(self):
        tools = [(content.items[s['item']].get('tool') != self.definition.mining_tool, k)
                 for k, s in ((k, self.inventory.hotbar_slot(k)) for k in range(len(self.inventory.hotbar)))
                 if s is not None and content.items[s['item']].get('tool')]
        return min(tools)[1] if tools else None

    def grab_tool(self):
        tile = self.world.to_tile(*self.game.input.mouse_world)
        if self.world.block_at(*tile) is None or not self.world.can_break(*tile):
            return
        k = self.tool_slot()
        if k is not None:
            self.select(k)

    def auto_tool(self):
        # the held stack ran out: back to the pickaxe. mine_lock waits for the mine button to be released, so
        # placing the last ladder with it doesn't start breaking that same ladder
        if self.held is not None or not settings.get('auto_tool'):
            return
        k = self.tool_slot()
        if k is not None:
            self.select(k)
            self.mine_lock = True

    def select(self, k):
        stack = self.inventory.hotbar_slot(k)
        item = content.items[stack['item']] if stack is not None else None
        if item is not None and item.call_first('on_select', self, k):
            return
        if k != self.selected:
            self.selected = k
            audio.play('hotbar_select')

    def opens_map(self, stack):
        return stack is not None and bool(content.items[stack['item']].get('opens_map'))

    def map_closed(self):
        if self.map_return is not None:
            if self.opens_map(self.inventory.hotbar_slot(self.selected)):
                self.selected = self.map_return
            self.map_return = None

    def hand_slot(self):
        # the slot that's saved: while the map is open, or hanging from a ledge grab, the one it goes back to
        if self.map_return is not None:
            return self.map_return
        back = self.hang.get('back') if self.hang is not None else None
        return back[0] if back is not None and self.selected == back[1] else self.selected

    def scroll_hotbar(self, notches):
        # the mouse wheel goes past the map instead of opening it
        size, k = len(self.inventory.hotbar), self.selected
        for _ in range(abs(notches)):
            for _ in range(size):
                k = (k + (1 if notches > 0 else -1)) % size
                if not self.opens_map(self.inventory.hotbar_slot(k)):
                    break
        self.select(k)

    def cooldown_left(self, item_id):
        group = content.items[item_id].get('cooldown')
        left = self.cooldowns.get(group, 0) if group else 0
        return left / config.COOLDOWNS[group] if left > 0 else 0.0

    def use_held(self):
        if getattr(self.scene, 'talk_at_mouse', lambda: False)():
            return
        if getattr(self.scene, 'loot_at_mouse', lambda: False)():
            return
        if self.interact_block():
            return
        held = self.held
        item = content.items[held['item']] if held is not None else None
        if item is None or self.cooldown_left(item.id) > 0:
            return
        item.call_first('on_use', self)

    def interact_block(self):
        # right click on a block with the `on_interact` hook in its script (a waystone), in reach: the block handles
        # it instead of the item in the hand
        tile = self.world.to_tile(*self.game.input.mouse_world)
        block = self.world.block_at(*tile)
        if block is None or not block.hooks('on_interact') or not self.can_reach(tile, self.interact_range):
            return False
        return bool(block.call_first('on_interact', self, *tile))

    def update_grapple(self, dt):
        g = self.grapple
        if g is not None:
            g.update(dt)
            if g.done:
                self.grapple = None
                self.set_in_use(g.item.id, False)
        self.jumped_this_frame = False

    def grapple_save(self):
        return self.grapple.to_save() if self.grapple is not None else None

    def load_grapple(self, data):
        item = content.items.get(data['item']) if data else None
        if item is None or not item.get('grapple') or not self.world.is_solid(*data['tile']):
            return
        if not any(s is not None and s['item'] == item.id for s in self.inventory.slots):
            return
        self.grapple = Grapple.restore(self, item, data)
        self.set_in_use(item.id, True)

    def set_in_use(self, item_id, on):
        # while the hook is out the hand that threw it stays empty; the flag isn't saved
        for s in self.inventory.slots:
            if s is not None and s['item'] == item_id:
                s['in_use'] = on

    def consume(self, item):
        self.inventory.take(self.inventory.size + self.selected)
        if item.get('cooldown'):
            self.cooldowns[item.cooldown] = config.COOLDOWNS[item.cooldown]
        self.auto_tool()

    def can_place(self, block, tile):
        world = self.world
        tx, ty = tile
        x, y, w, h = world.tile_rect(tx, ty)
        nx, ny = min(max(self.center_x, x), x + w), min(max(self.center_y, y), y + h)
        if math.hypot(nx - self.center_x, ny - self.center_y) > self.reach:
            return False
        if world.get(tx, ty) != world.EMPTY or self.scene.liquids.get(tx, ty)[1] > 0:
            return False
        if world.raycast(self.center_x, self.center_y, x + w / 2, y + h / 2) not in (None, tile):
            return False
        if block.get('place_on') == 'below':
            return world.can_rest_on(block, tx, ty + 1)
        near = ((tx - 1, ty), (tx + 1, ty), (tx, ty - 1), (tx, ty + 1))
        return bool(world.get_wall(tx, ty)) or any(world.is_solid(*n) or world.block_at(*n) is block for n in near)

    def can_place_at_mouse(self, item):
        return bool(item.get('places')) and self.can_place(
            content.blocks[item.places], self.world.to_tile(*self.game.input.mouse_world))

    def place(self, item):
        block = content.blocks[item.places]
        tile = self.world.to_tile(*self.game.input.mouse_world)
        if not self.can_place(block, tile):
            return
        if self.scene.is_net_client():
            self.scene.net_send({'t': 'place_block', 'tx': tile[0], 'ty': tile[1], 'item': item.id})
        else:
            self.world.set(*tile, block.num)
            block.call('on_placed', self.world, tile[0], tile[1], self)
            hooks.emit('block_placed', self.scene, block, tile[0], tile[1], self)
            self.scene.net_tile_changed(*tile)
        self.place_repeat = config.ITEMS['place_repeat']
        self.consume(item)
        audio.play_for(item, 'use', *self.world.tile_center(*tile))

    def boomerang_back(self, boomerang, item_id):
        if boomerang is None or boomerang is self.boomerang:
            self.boomerang = None
        self.set_in_use(item_id, False)

    def launched(self):
        held = self.held
        item = content.items[held['item']] if held is not None else None
        spec = item.call_first('trajectory_spec', self) if item is not None else None
        return spec or None

    def launch_gravity(self, spec):
        # what flies with its own `gravity` (the grappling hook) or the gravity of the entity it creates
        if 'gravity' in spec:
            return spec['gravity']
        return config.GRAVITY * content.entities[spec['entity']].gravity_scale

    def launch_velocity(self, spec, origin=None, target=None):
        mx, my = target or self.game.input.mouse_world
        ox, oy = origin or (self.center_x, self.center_y)
        dx, dy = mx - ox, my - oy
        flight = max(spec['flight_time'][0], min(spec['flight_time'][1],
                                                 math.hypot(dx, dy) / config.TILE * spec['time_per_tile']))
        gravity = self.launch_gravity(spec)
        vx, vy = dx / flight, dy / flight - gravity * flight / 2
        speed = math.hypot(vx, vy)
        if speed > spec['max_speed']:
            vx, vy = vx * spec['max_speed'] / speed, vy * spec['max_speed'] / speed
        return vx, vy

    def update_light(self):
        base = self.base_light
        if base:
            pulse = config.LIGHTING['player_pulse']
            self.light = dict(base, radius=base['radius'] * self.effects.factor('light_radius'),
                              intensity=base.get('intensity', 1.0) * self.effects.factor('light_intensity'),
                              flicker=pulse['amount'] if pulse['enabled'] else 0, flicker_speed=pulse['speed'])

    def update(self):
        dt = self.dt
        if self.death_time is not None:
            self.update_dying(dt)
            return
        self.update_hurt(dt)
        self.update_held_blows(dt)
        self.update_liquid(dt)
        self.update_swim(dt)
        self.update_breath(dt)
        self.update_climb(dt)
        self.update_slow(dt)
        self.update_fall(self.on_ground)
        self.update_hang(dt)
        self.update_charms(dt)
        self.update_walk(dt)
        self.update_squash(dt)
        self.strike_time = max(0.0, self.strike_time - dt)
        self.update_revive(dt)
        self.update_unstuck(dt)
        self.update_combo(dt)
        self.update_recoil(dt)
        self.update_moves(dt)
        self.update_wall_slide(dt)
        if self.reviving is None:
            self.face_aim()
        self.update_hotbar(dt)
        self.update_grapple(dt)
        self.update_held_fire(dt)
        hooks.emit('player_update', self, dt)
        if self.hang is not None:
            self.stop_mining()
            self.target = None
            return
        if self.update_attack(dt):
            self.stop_mining()
            self.target = None
            return
        if self.holding_tool and self.pogo_swing():
            self.stop_mining()
            self.target = None
            return
        self.update_target()
        if not self.holding_tool:
            self.target = None
        if self.target is None or not self.can_mine(self.target):
            if self.target is not None and self.world.locked(*self.target) and self.using_mouse():
                self.game.emit('biome_locked', self.target)
            self.swing_at()
        self.update_mining(dt)

    def update_moves(self, dt):
        d, inp = self.definition, self.game.input
        free = self.liquid is None and not self.climbing and self.controls is not None and self.hang is None and self.dash_time <= 0
        if self.long_jumping:
            # on_ground still reads True on the frame after the take-off: it ends on landing after being in the air
            if not self.on_ground:
                self.long_jump_air = True
            elif self.long_jump_air or not free:
                self.end_long_jump()
        self.sneaking = free and inp.key(C['sneak']) and not self.long_jumping
        factor = d.mining_move_factor if self.mining is not None and self.on_ground else 1
        if self.reviving is not None:
            factor *= REV['move_factor']
        if self.sneaking:
            factor *= d.sneak['speed']
        tapped = self.update_double_tap(dt, inp)
        factor *= self.update_stamina(dt, free and not self.sneaking and (inp.key(C['sprint']) or tapped))
        self.run_speed = self.base_run_speed * factor * self.effects.factor('run_speed')
        lj = d.long_jump
        self.sprint_recent = lj['grace'] if self.sprinting else max(0.0, self.sprint_recent - dt)
        if self.long_jumping:
            self.run_speed = max(self.run_speed, lj['speed'])
        self.jump_height = d.jump_height * config.TILE * self.effects.factor('jump_height')
        self.max_fall = d.max_fall * self.effects.factor('max_fall')
        self.autojump_timer = max(0.0, self.autojump_timer - dt)
        if self.sneaking and self.velocity[1] > -d.sneak['max_rise']:
            # not only on_ground: stepping past a block's corner bumps the body up for a frame, and that frame
            # used to let it slide off the edge. A real jump (fast upward) is left alone
            self.hold_edge(dt)
        else:
            self.safe_x = None
            if free and settings.get('autojump'):
                self.auto_jump()

    def update_double_tap(self, dt, inp):
        # tapping left / right twice within sprint.double_tap seconds sprints that way while the key stays held
        self.tap_timer = max(0.0, self.tap_timer - dt)
        for direction, key in ((-1, C['left']), (1, C['right'])):
            if inp.key_pressed(key):
                if self.tap_dir == direction and self.tap_timer > 0:
                    self.tap_sprint = direction
                self.tap_dir, self.tap_timer = direction, self.definition.sprint['double_tap']
        if self.tap_sprint and not inp.key(C['left'] if self.tap_sprint < 0 else C['right']):
            self.tap_sprint = 0
        return self.tap_sprint != 0

    def update_stamina(self, dt, wants_sprint):
        """Sprint while the key is held and there's stamina left; it drains while running and
        refills after a short delay once you stop."""
        s = self.definition.sprint
        moving = abs(self.velocity[0]) > s['min_speed']
        if self.exhausted and self.stamina >= s['stamina'] * s['exhausted_until']:
            self.exhausted = False
        self.sprinting = wants_sprint and moving and not self.exhausted
        if self.sprinting:
            self.stamina = max(0.0, self.stamina - s['drain'] * dt)
            self.stamina_delay = s['delay']
            if self.stamina <= 0:
                self.exhausted, self.sprinting = True, False
        else:
            self.stamina_delay = max(0.0, self.stamina_delay - dt)
            if self.stamina_delay <= 0:
                self.stamina = min(s['stamina'], self.stamina + s['refill'] * dt)
        return s['speed'] if self.sprinting else 1

    @property
    def max_stamina(self):
        return self.definition.sprint['stamina']

    def tire(self, full_time, dt):
        # hanging (from the pickaxe or the hook) spends stamina so that a full bar lasts `full_time` seconds, and holds
        # off its refill like running does; True when it runs out (you're exhausted and let go)
        s = self.definition.sprint
        self.stamina = max(0.0, self.stamina - self.max_stamina / full_time * dt)
        self.stamina_delay = s['delay']
        if self.stamina <= 0:
            self.exhausted = True
            return True
        return False

    def can_grip(self):
        # out of stamina you can't hang again until it refills to sprint.exhausted_until, like running
        return self.stamina > 0 and not self.exhausted

    def tiredness(self, tired_at):
        # 0 until the stamina drops under `tired_at` of the bar, then up to 1 when it's empty (trembling, dust)
        return max(0.0, 1 - self.stamina / (self.max_stamina * tired_at))

    def supported(self, x):
        world, margin = self.world, self.definition.sneak['edge_margin']
        foot = self.y + self.height + self.corner_radius + 1
        tx0, ty = world.to_tile(x + margin, foot)
        tx1, _ = world.to_tile(x + self.width - margin, foot)
        return any(world.is_solid(tx, ty) for tx in range(tx0, tx1 + 1))

    def hold_edge(self, dt):
        vx, vy = self.velocity
        if self.supported(self.x):
            self.safe_x = self.x
            if vx and not self.supported(self.x + vx * dt):
                self.velocity = (0, vy)
        elif getattr(self, 'safe_x', None) is not None and self.supported(self.safe_x):
            # the physics still slid a fraction of a pixel past the limit: back to the last spot with ground
            self.set_position(self.safe_x, self.y)
            self.velocity = (0, vy)

    def auto_jump(self):
        c = self.controls
        direction = self.game.input.axis(c['left'], c['right'])
        x, y, w, h = self.outer_rect
        a = self.definition.autojump
        rise = config.TILE + a['lift']
        if (not self.on_ground or self.autojump_timer > 0 or not direction or not self.touching_wall(direction)
                or self.world.rect_hits_solid(x + direction * a['probe'], y - rise, w, h)):
            self.autojump_push = 0.0
            return
        self.autojump_push += self.dt
        if self.autojump_push < a['hold']:
            return
        self.autojump_push = 0.0
        self.autojump_timer = a['cooldown']
        self.velocity = (self.velocity[0], -math.sqrt(2 * self.gravity * rise))
        self.on_jump()

    def on_knockback(self, seconds):
        self.dash_time = 0.0
        if self.hang is not None:
            self.release_hang()
        self.stun(seconds)

    def hang_tool(self):
        tool = self.tool
        return tool is not None and tool.get('tool') == self.definition.hang['tool']

    def update_hang(self, dt):
        # right click with the pickaxe in the air, next to a wall: it sticks in the block and you hang there until
        # you jump off, let go (down) or your stamina runs out (a full bar lasts hang.grip seconds)
        h, inp = self.definition.hang, self.game.input
        self.hang_cooldown = max(0.0, self.hang_cooldown - dt)
        hang = self.hang
        if hang is None:
            self.image_offset_x = self.definition.image_offset[0]
            if (not self.on_ground and inp.mouse(config.USE_BUTTON) and self.hang_cooldown <= 0 and self.can_grip()
                    and not self.climbing and self.liquid is None and self.controls is not None and self.hang_tool()
                    and self.game.has_input(self.scene) and not self.wheel_open()):
                self.try_hang()
            elif (settings.get('ledge_grab') and not self.on_ground and self.hang_cooldown <= 0 and self.can_grip()
                    and not self.climbing and self.liquid is None and self.controls is not None and self.grapple is None
                    and self.game.has_input(self.scene) and not self.wheel_open()
                    and not inp.key(C['down']) and not inp.key(C['sneak'])
                    and self.mining is None and not (inp.mouse(config.MINE_BUTTON) and self.hang_tool())):
                self.try_ledge(dt)      # not while mining, nor holding the mine button with the pickaxe in hand
            return
        if (not self.hang_tool() or not self.world.is_solid(*hang['tile']) or self.liquid is not None
                or self.controls is None or self.on_ground):
            self.release_hang()
            return
        if inp.key_pressed(C['jump']):
            self.release_hang(jump=True)
            return
        if inp.key_pressed(C['down']) or inp.key_pressed(C['sneak']):
            self.release_hang()
            return
        if self.tire(h['grip'], dt):
            self.release_hang(tired=True)
            return
        self.stunned = max(getattr(self, 'stunned', 0.0), dt * 2)
        self.set_position(*hang['pos'])
        self.velocity = (0.0, -self.gravity * dt / 2)
        self.fall_start = None
        self.face(hang['dir'])
        tired = self.tiredness(h['tired_at'])
        hang['tired'] = tired
        self.image_offset_x = self.definition.image_offset[0] + (random.choice((-1, 0, 1)) * h['tremble'] if tired else 0)
        if tired:
            hang['dust'] -= dt
            if hang['dust'] <= 0:
                lo, hi = h['dust_interval']
                hang['dust'] = lo + (hi - lo) * tired
                self.hang_particles(h['chips']['particles'], 1 + round(tired * 2), downward=True)

    def wall_rect(self, hang):
        # the solid blocks of the wall around the stuck point (one above and below too): the pickaxe is hidden there
        world, (tx, ty) = self.world, hang['tile']
        top = ty - 1 if world.is_solid(tx, ty - 1) else ty
        bottom = ty + 1 if world.is_solid(tx, ty + 1) else ty
        x, y, w, h = world.tile_rect(tx, top)
        return x, y, w, (bottom - top + 1) * h

    def hang_particles(self, effect, count, downward=False):
        emitter = getattr(self.scene, 'particles', None)
        hang = self.hang
        if emitter is None or not effect or hang is None:
            return
        block = self.world.block_at(*hang['tile'])
        spread = self.definition.hang['chips']['angle']
        base = 90 if downward else (180 if hang['dir'] > 0 else 0)
        emitter.play(effect, *hang['point'], count=count, angle=(base - spread, base + spread),
                     color=block.get('particle_color') if block is not None else None)

    def hang_spot(self):
        # the wall to stick in, wherever the mouse is: the side it points to first, then the other one; at hand
        # height, or at the body's height if there's only wall lower down
        h, t, world = self.definition.hang, config.TILE, self.world
        first = 1 if self.game.input.mouse_world[0] >= self.center_x else -1
        x, y, w, hh = self.outer_rect
        for d in (first, -first):
            edge = x + w if d > 0 else x
            for hand_y in (self.center_y + h['hand_y'], self.center_y):
                tile = world.to_tile(edge + d * h['reach'] * t, hand_y)
                if world.is_solid(*tile) and not world.is_solid(*world.to_tile(edge - d, hand_y)):
                    return d, edge, hand_y, tile
        return None

    def hang_slot(self):
        # the hotbar slot of a tool that sticks in walls (hang.tool): the one in hand first
        if self.hang_tool():
            return self.selected
        for k in range(len(self.inventory.hotbar)):
            s = self.inventory.hotbar_slot(k)
            if s is not None and not s.get('in_use') and content.items[s['item']].get('tool') == self.definition.hang['tool']:
                return k
        return None

    def try_ledge(self, dt):
        # Spelunky's ledge grab: falling past the top corner of a block while pushing toward it, the pickaxe (taken
        # by itself if it's elsewhere in the hotbar) sticks right under the edge and you hang there, as with a right
        # click, with the same stamina drain. Option ledge_grab (Options → Gameplay)
        h, t, world = self.definition.hang, config.TILE, self.world
        L, vy = h['ledge'], self.velocity[1]
        if vy <= 0:
            return False
        c, inp = self.controls, self.game.input
        d = inp.axis(c['left'], c['right'])
        if not d:
            return False
        x, y, w, hh = self.outer_rect
        edge = x + w if d > 0 else x
        hand = self.center_y + h['hand_y']
        prev = hand - vy * dt            # where the hand was last frame: a fast fall can't skip the edge
        tx = world.to_tile(edge + d * h['reach'] * t, hand)[0]
        for ty in range(world.to_tile(edge, prev - L['window'])[1], world.to_tile(edge, hand + L['window'])[1] + 1):
            if not world.is_solid(tx, ty) or world.is_solid(tx, ty - 1):
                continue                  # a corner: a solid block with nothing on top
            top = world.tile_rect(tx, ty)[1]
            grip = top + L['grip_y']
            if not (prev - L['window'] <= top <= hand + L['window']) or world.is_solid(*world.to_tile(edge - d, grip)):
                continue
            dy = grip - hand
            if world.rect_hits_solid(x, y + dy, w, hh) or world.rect_hits_solid(x, y + dy + L['floor_gap'], w, hh):
                continue                  # no room there, or the feet would almost touch the floor (a 1-block step)
            slot, back = self.hang_slot(), self.selected
            if slot is None:
                return False
            if slot != self.selected:
                self.select(slot)
            if not self.hang_tool():
                return False
            self.set_position(self.x, self.y + dy)
            self.try_hang(spot=(d, edge, grip, (tx, ty)), ledge=True)
            if self.hang is not None and back != slot:
                self.hang['back'] = (back, slot)     # release_hang goes back to the item that was in hand
            return self.hang is not None
        return False

    def try_hang(self, spot=None, ledge=False):
        h, t, world = self.definition.hang, config.TILE, self.world
        spot = spot or self.hang_spot()
        if spot is None:
            return
        d, edge, hand_y, tile = spot
        x, y, w, hh = self.outer_rect
        face = tile[0] * t if d > 0 else (tile[0] + 1) * t
        dx = face - edge - d * 0.01
        if dx and not world.rect_hits_solid(x + dx, y, w, hh):
            self.set_position(self.x + dx, self.y)
        fall = self.velocity[1]
        self.hang = dict(tile=tile, dir=d, pos=(self.x, self.y), point=(face, hand_y), tired=0.0, dust=0.0, ledge=ledge)
        self.velocity = (0.0, 0.0)
        self.face(d)
        self.squash = list(h['squash'])
        audio.play_for(self.tool, 'stick', face, hand_y)
        k = min(1.0, max(0.0, (fall - h['shake']['min_fall']) / (h['shake']['max_fall'] - h['shake']['min_fall'])))
        self.hang_particles(h['chips']['particles'], round(h['chips']['count'] * (1 + k)))
        if fall >= h['sparks']['min_fall']:
            self.hang_particles(h['sparks']['particles'], round(h['sparks']['count'] * (0.5 + k)))
        if fall >= h['shake']['min_fall']:
            lo, hi = h['shake']['intensity']
            fx.shake(self.game.camera, intensity=lo + (hi - lo) * k, duration=h['shake']['duration'], decay=True)
            fx.hit_stop(self.game, h['hit_stop'][0] + (h['hit_stop'][1] - h['hit_stop'][0]) * k)

    def release_hang(self, jump=False, tired=False):
        h, hang = self.definition.hang, self.hang
        if hang is None:
            return
        if tired:
            self.hang_particles(h['pop']['particles'], None)
            audio.play_for(self.tool, 'slip', *hang['point'])
            self.squash = list(h['pop']['squash'])
        self.hang = None
        back = hang.get('back')
        if back is not None and self.selected == back[1]:     # a ledge grab took the pickaxe by itself: give back
            self.selected = back[0]                           # the slot from before, unless it was changed meanwhile
        self.stunned = 0.0
        self.hang_cooldown = h['cooldown']
        self.image_offset_x = self.definition.image_offset[0]
        if jump:
            # a plain jump goes up along the wall; with the key away from the wall held, it kicks off to that side
            c, inp = self.controls, self.game.input
            away = inp.key(c['left'] if hang['dir'] > 0 else c['right'])
            if away:
                self.velocity = (-hang['dir'] * h['jump_push'], -self.jump_speed * h['jump_boost'])
                self.face(-hang['dir'])
                self.stun(h['jump_lock'])
            else:
                self.velocity = (0.0, -self.jump_speed * h['jump_up'])
            self.on_jump()
        else:
            self.velocity = (0.0, 0.0)

    def cancel_active_states(self):
        # cleanly tears down every transient player state (used before teleporting, dying, or entering spectator)
        if self.grapple is not None:
            item_id = self.grapple.item.id
            self.grapple.remove()
            self.grapple = None
            self.set_in_use(item_id, False)
            self.air_accel = self.base_air_accel
            self.image_offset_x = self.definition.image_offset[0]
        self.jumped_this_frame = False
        if self.boomerang is not None:
            self.boomerang.destroy()
            self.boomerang = None
        for s in self.inventory.slots:
            if s is not None and s.get('in_use') and content.items[s['item']].get('boomerang'):
                s['in_use'] = False
        if self.hang is not None:
            self.release_hang(jump=False, tired=False)
        if self.climbing:
            self.climbing = False
            self.gravity_scale = self.definition.get('gravity_scale', 1.0)
        self.vine_jump = None
        self.climb_ignore = 0.0
        self.stop_mining()
        self.target = None
        self.place_repeat = 0.0
        self.wheel = None
        self.parry_time, self.parried = 0.0, set()
        self.held_blows = []
        self.fall_start = None
        self.recoil_time = 0.0
        self.stuck_time = 0.0
        self.wall_sliding = 0
        self.end_long_jump()
        self.dash_time = 0.0
        self.dash_dir = (0, 0)
        self.dash_tap_dir = 0
        self.dash_tap_timer = 0.0
        self.hive_pending = 0
        self.hive_timer = 0.0
        self.stunned = 0.0
        self.slowed = False
        self.reviving = None
        self.holding_breath = False
        self.drown_timer = 0.0
        self.velocity = (0.0, 0.0)
        scene = getattr(self, 'scene', None)
        if scene is not None:
            for o in list(scene.game_objects.values()):
                if getattr(o, 'host', None) is self and hasattr(o, 'drop_off'):
                    o.drop_off()
        game = getattr(self, 'game', None)
        if game is not None:
            for ov in ('inventory', 'loot', 'map', 'shop', 'dialogue'):
                if game.is_overlay_open(ov):
                    game.hide_overlay(ov)

    def teleport(self, x, y, snap_camera=True):
        self.cancel_active_states()
        streamer = getattr(getattr(self, 'scene', None), 'biome_streamer', None)
        if streamer is not None and self.world is not None:
            streamer.ensure(self.world.index_at(int(y // config.TILE)))     # a biome left behind: generated now
        self.x, self.y = float(x), float(y)
        self.velocity = (0.0, 0.0)
        self.fall_start = None
        if self.world is not None and hasattr(self.world, 'update'):
            self.world.track(self)
        if snap_camera and getattr(self, 'game', None) is not None and not self.dead:
            self.game.camera.follow(self, delay=config.CAMERA_DELAY, snap=True)
        emitter = getattr(self.scene, 'particles', None)
        if emitter is not None:
            fx_ = self.definition.teleport_fx
            emitter.play(fx_['particles'], self.center_x, self.center_y, color=tuple(fx_['color']))

    def sacrifice_health(self, amount):
        """Spends health voluntarily (e.g. reviving a teammate); never allows dropping below 1 HP."""
        amount = max(1, int(amount))
        if self.dead or self.health <= amount:
            return False
        self.health -= amount
        self.flash_time = config.COMBAT['hit_flash']['duration']
        numbers = getattr(self.scene, 'damage_number', None)
        if numbers is not None:
            numbers(self, amount, False)
        self.sound('hurt')
        self.emit_hit(REV['channel_particles'])
        if getattr(self, 'game', None) is not None and getattr(self.game, 'camera', None) is not None:
            fx.shake(self.game.camera, **REV['shake'])
        return True

    def revive(self, x, y, health=None, invulnerability=None, reviver=None):
        self.death_time = None
        self.dying = None
        self.being_revived = 0.0
        self.revive_source = None
        self.health = self.max_health if health is None else max(1, min(self.max_health, int(health)))
        self.charm_hp_pool = 0 if self._charm_max_hp else None
        self.hive_pending, self.hive_timer = 0, 0.0
        self.invulnerable = 2.0 if invulnerability is None else float(invulnerability)
        self.image_rotation = 0.0
        self.image_offset_y = self.definition.image_offset[1]
        self.tint = None
        self.visible = True
        self.light = self.base_light
        self.breath = self.definition.breath['seconds']
        self.refresh_controls()
        self.teleport(x, y, snap_camera=True)
        emitter = getattr(self.scene, 'particles', None)
        if emitter is not None:
            emitter.play(REV['complete_particles'], self.center_x, self.center_y)
        audio.play(REV['complete_sound'], self.center_x, self.center_y)
        if getattr(self, 'game', None) is not None and getattr(self.game, 'camera', None) is not None:
            cam = self.game.camera
            fx.shake(cam, **REV['shake'])
            fl = dict(REV['flash'])
            fl['color'] = tuple(fl['color'])
            cam.flash(**fl)
        hooks.emit('player_revived', self, reviver)

    def update_revive(self, dt):
        self._revive_cd = max(0.0, self._revive_cd - dt)
        scene = getattr(self, 'scene', None)
        if scene is None or not scene.is_net() or scene.net.team_wiped or self.dead:
            self.reviving = None
            return
        inp = self.game.input
        if not self.game.has_input(scene) or self.controls is None or self.wheel_open() or not inp.key(C['interact']):
            self.reviving = None
            return
        corpse = scene.net.revivable_corpse(self)
        if corpse is None:
            self.reviving = None
            return
        if self.health < REV['min_health']:
            if inp.key_pressed(C['interact']):
                scene.show_notice('revive_low_hp')
            self.reviving = None
            return
        if self._revive_cd > 0:
            self.reviving = None
            return
        r = self.reviving
        if r is None or r['pid'] != corpse.pid:
            r = self.reviving = {'pid': corpse.pid, 'target': corpse, 'time': 0.0, 'progress': 0.0, 'pt': 0.0, 'st': 0.0}
            audio.play(REV['channel_sound'], corpse.center_x, corpse.center_y, gain=REV['channel_sound_gain'])
            if getattr(scene, 'particles', None) is not None:
                scene.particles.play(REV['channel_particles'], corpse.center_x, corpse.center_y)
        self.face(1 if corpse.center_x >= self.center_x else -1)
        r['time'] += dt
        r['progress'] = min(1.0, r['time'] / max(0.05, REV['duration']))
        r['pt'] += dt
        r['st'] += dt
        if r['pt'] >= REV['particle_interval']:
            r['pt'] = 0.0
            emitter = getattr(scene, 'particles', None)
            if emitter is not None:
                u = random.uniform(0.35, 1.0)
                px = self.center_x + (corpse.center_x - self.center_x) * u
                py = self.center_y + (corpse.center_y - self.center_y) * u
                emitter.play(REV['channel_particles'], px, py)
        if r['st'] >= REV['channel_sound_interval']:
            r['st'] = 0.0
            audio.play(REV['channel_sound'], corpse.center_x, corpse.center_y, gain=REV['channel_sound_gain'])
        if r['progress'] >= 1.0:
            self.reviving = None
            self._revive_cd = 0.6
            scene.net.complete_revive(corpse)

    def net_state(self):
        held = self.held
        grp = None
        if self.grapple is not None and not self.grapple.done:
            g = self.grapple
            grp = {'item': g.item.id, 'x': round(g.x, 1), 'y': round(g.y, 1),
                   'st': g.state, 'h': round(g.heading, 1), 't': round(g.tired, 2),
                   'tile': list(g.tile) if g.tile else None}
        hang = None
        if self.hang is not None:
            hang = {'dir': self.hang['dir'], 'tile': list(self.hang['tile']), 't': round(self.hang['tired'], 2)}
        sw = 0.0
        if self.attack_anim > 0 and self.tool is not None:
            sw = 55.0 * (self.attack_anim / max(0.01, self.attack_swing_time))
        elif self.mining is not None:
            sw = math.sin(self.swing * self.definition.tool_swing['speed']) * 30.0
        return {
            'x': round(self.x, 1), 'y': round(self.y, 1),
            'vx': round(self.velocity[0], 1), 'vy': round(self.velocity[1], 1),
            'f': self.facing, 'hp': self.health, 'mhp': self.max_health,
            'dead': bool(self.dead),
            'held': held['item'] if (held is not None and not held.get('in_use')) else None,
            'aim': round(self.aim_angle(), 2), 'sw': round(sw, 1),
            'grp': grp, 'hang': hang,
            'mt': list(self.mining) if self.mining else None,
            'mp': round(self.mine_progress, 2) if self.mining else 0.0,
            'g': bool(self.on_ground), 'sq': [round(v, 3) for v in self.squash],
            'ch': self.inventory.charms_to_save(),
            'fx': self.effects.ids(),
            'rev': [self.reviving['pid'], round(self.reviving['progress'], 2)] if self.reviving else None,
        }

    def die(self):
        self.cancel_active_states()
        self.death_time = 0.0
        self.controls = None
        self.squash = [1.0, 1.0]
        self.scene.player_died()
        hooks.emit('player_death', self)

    def update_dying(self, dt):
        anim = self.definition.death_animation
        scene = getattr(self, 'scene', None)
        if scene is not None and scene.is_net() and not scene.net.team_wiped:
            apply_corpse_visuals(self, dt, self.being_revived)
        else:
            self.death_time += dt
            k = min(1.0, self.death_time / anim['duration'])
            self.image_rotation = -self.facing * anim['tip'] * k
            flash = anim['flash']
            self.tint = (flash[0], flash[1], flash[2], round(flash[3] * (1 - k))) if k < 1 else None
            self.image_scale_x = self.image_scale_y = 1
        if self.is_grounded():
            vx, vy = self.velocity
            self.velocity = (vx * max(0.0, 1 - anim['friction'] * dt), vy)

    def on_jump(self):
        super().on_jump()
        self.jumped_this_frame = True
        self.try_long_jump()
        self.squash = list(self.definition.squash['jump'])
        self.game.emit('player_jumped')
        hooks.emit('player_jump', self)

    def on_land(self, height):
        s, dust = self.definition.squash, self.definition.land_dust
        k = min(1.0, max(s['min_land'], height / s['land_height']))
        self.squash = [1 + (s['land'][0] - 1) * k, 1 + (s['land'][1] - 1) * k]
        if height >= dust['min_height']:
            lo, hi = dust['scale']
            amount = lo + (hi - lo) * min(1.0, height / dust['max_height'])
            effect = self.definition.get('land_particles')
            emitter = getattr(self.scene, 'particles', None)
            if emitter is not None and effect:
                x, y, w, h = self.outer_rect
                emitter.play(effect, x + w / 2, y + h - 1, count=round(emitter.presets[effect]['count'] * amount))
        self.effects.call('on_effect_land', self, height)
        hooks.emit('player_land', self, height)

    def on_fall_damage(self, amount):
        f = self.definition.fall_feedback
        fx.shake(self.game.camera, **f['shake'])
        fx.hit_stop(self.game, f['hit_stop'])
        self.squash = list(f['squash'])

    def update_squash(self, dt):
        s = self.definition.squash
        k = min(1.0, s['recover'] * dt)
        self.squash = [v + (1 - v) * k for v in self.squash]
        sx, sy = self.squash
        self.image_scale_x, self.image_scale_y = sx, sy
        self.image_offset_y += self.image_height * (1 - sy) / 2
    def hovered_enemy(self):
        mx, my = self.game.input.mouse_world
        margin = self.definition.attack_aim_margin
        for o in self.scene.spatial('enemy').query(mx - margin, my - margin, 2 * margin, 2 * margin):
            if o.destroyed or getattr(o, 'dead', False):
                continue
            x, y, w, h = o.outer_rect
            if not (x - margin <= mx <= x + w + margin and y - margin <= my <= y + h + margin):
                continue
            reach = max(self.reach, self.tool.attack['reach'] * config.TILE * self._charm_attack_reach)
            if math.hypot(o.center_x - self.center_x, o.center_y - self.center_y) > reach + max(w, h) / 2:
                continue
            if self.world.raycast(self.center_x, self.center_y, o.center_x, o.center_y) is not None:
                continue
            return o
        return None

    def enemy_ahead(self):
        # an enemy the swing toward the mouse would hit (in its cone, in reach, nothing solid between): the click
        # strikes instead of mining whatever is under the mouse (a vine, a torch, grass). Hidden ones (a buried mummy,
        # a burrowed mole) can't be hit, so they don't count. Off with player.json > attack_ahead
        if not self.definition.get('attack_ahead', True):
            return None
        attack = self.tool.attack
        reach = attack['reach'] * config.TILE * self._charm_attack_reach
        half, angle = math.radians(attack['cone']) / 2, self.aim_angle()
        for o in self.scene.spatial('enemy').near(self.center_x, self.center_y, reach):
            if o.destroyed or getattr(o, 'dead', False) or getattr(o, 'burrowed', False) or getattr(o, 'dormant', None):
                continue
            if not melee.in_cone(self.center_x, self.center_y, angle, reach, half, o.outer_rect):
                continue
            if self.world.raycast(self.center_x, self.center_y, o.center_x, o.center_y) is not None:
                continue
            return o
        return None

    def crit_chance(self):
        # always a crit while falling (like Minecraft), on the last hit of a combo and on the riposte after a parry
        crit = self.definition.crit
        falling = not self.on_ground and self.liquid is None and self.velocity[1] >= crit['fall_speed']
        chance = 1.0 if falling or self.crit_ready else crit['chance'] * self.effects.factor('crit_chance')
        return hooks.modify('player_stat', chance, self, 'crit_chance')

    def update_combo(self, dt):
        self.riposte_time = max(0.0, self.riposte_time - dt)
        if self.combo_count:
            self.combo_timer -= dt
            if self.combo_timer <= 0:
                self.combo_count = 0

    def after_strike(self, hits):
        # crit.combo: every hit that lands within combo.window of the last one counts; the combo.hits-th is a crit and
        # the count starts over. A riposte (crit.riposte, after a parry) is spent by the next hit that lands
        if not hits:
            return
        c = self.definition.crit['combo']
        if self.combo_count >= c['hits'] - 1:
            self.combo_count = 0
        else:
            self.combo_count += 1
            self.combo_timer = c['window']
        self.riposte_time = 0.0

    def start_riposte(self):
        self.riposte_time = self.definition.crit['riposte']['window']

    def update_attack(self, dt):
        self.attack_timer -= dt
        self.attack_anim = max(0.0, self.attack_anim - dt)
        self.update_parry(dt)
        self.enemy = (self.hovered_enemy() or self.enemy_ahead()) if self.tool is not None else None
        if self.enemy is None and (self.tool is None or self.hovered_shot() is None):
            return False
        self.swing_at()
        return True

    def hovered_shot(self):
        # an enemy's arrow under the mouse and within reach: clicking it swings at it (parry)
        if not melee.PROJECTILE_PARRY['enabled']:
            return None
        mx, my = self.game.input.mouse_world
        margin = melee.PROJECTILE_PARRY['aim_margin']
        reach = max(self.reach, self.tool.attack['reach'] * config.TILE * self._charm_attack_reach)
        client = self.scene.is_net_client()
        for o in self.scene.spatial(melee.PROJECTILE_PARRY['tag']).query(mx - margin, my - margin, 2 * margin, 2 * margin):
            if o.destroyed:
                continue
            if not client and not melee.can_parry(self, o):
                continue
            if not (o.x - margin <= mx <= o.x + o.width + margin and o.y - margin <= my <= o.y + o.height + margin):
                continue
            if math.hypot(o.center_x - self.center_x, o.center_y - self.center_y) > reach + margin:
                continue
            return o
        return None

    def update_parry(self, dt):
        # while the swing lasts (combat.projectile_parry.window), an enemy's arrow inside its cone is knocked away where it
        # points; a LAN client asks the host, which owns the arrows
        if self.parry_time <= 0 or self.tool is None:
            return
        self.parry_time -= dt
        attack = self.tool.attack
        reach = attack['reach'] * config.TILE * self._charm_attack_reach
        shots = [o for o in melee.parry_targets(self, self.swing_angle, reach, math.radians(attack['cone']) / 2)
                 if o not in self.parried]
        if not shots:
            return
        self.parried.update(shots)
        if self.scene.is_net_client():
            eids = [o.net_id for o in shots if hasattr(o, 'net_id')]
            if eids:
                self.scene.net_send({'t': 'parry', 'eids': eids, 'a': round(self.swing_angle, 3)})
                if melee.PROJECTILE_PARRY['enabled']:
                    self.start_riposte()
            return
        if any(melee.can_parry(self, o) and o.deflect(self, self.swing_angle) for o in shots):
            self.start_riposte()
            fx.hit_stop(self.game, melee.PROJECTILE_PARRY['hit_stop'])
            if self.tool.get('hit_shake'):
                fx.shake(self.game.camera, **self.tool.hit_shake)

    def swing_at(self, pogo_tile=None):
        if self.tool is None or not self.using_mouse() or self.attack_timer > 0:
            return
        tool = self.tool
        self.attack_timer = tool.attack_cooldown / self._charm_attack_speed
        self.attack_swing_time = tool.swing_time / self._charm_attack_speed
        self.attack_anim = self.attack_swing_time
        mx, my = self.game.input.mouse_world
        self.face(1 if mx >= self.center_x else -1)
        self.swing_angle = self.aim_angle()
        # decided before this swing's own parry, so a riposte is the hit after the parry
        self.crit_ready = (self.riposte_time > 0
                           or self.combo_count >= self.definition.crit['combo']['hits'] - 1)
        self.parry_time, self.parried = melee.PROJECTILE_PARRY['window'] if melee.PROJECTILE_PARRY['enabled'] else 0.0, set()
        self.update_parry(0.0)
        parried = self.parry_blows(self.swing_angle, math.radians(tool.attack['cone']) / 2) if self.held_blows else ()
        reach = tool.attack['reach'] * config.TILE * self._charm_attack_reach
        enemies = [o for o in self.scene.spatial('enemy').near(self.center_x, self.center_y, reach) if o not in parried]
        damage = round(tool.damage * self.damage_factor())
        if self.scene.is_net_client():
            attack = tool.attack
            reach_mult = self._charm_attack_reach
            reach = attack['reach'] * config.TILE * reach_mult
            half = math.radians(attack['cone']) / 2
            crit = random.random() < self.crit_chance()
            kb = self.hit_knockback(tool) or tool.get('knockback') or [120, 100]
            hits = []
            for o in enemies:
                if o.destroyed or getattr(o, 'dead', False) or not hasattr(o, 'net_id'):
                    continue
                if not melee.in_cone(self.center_x, self.center_y, self.swing_angle, reach, half, o.outer_rect):
                    continue
                if self.world.raycast(self.center_x, self.center_y, o.center_x, o.center_y) is None:
                    dmg = round(damage * self.definition.crit['multiplier']) if crit else damage
                    self.scene.net_send({'t': 'attack', 'eid': o.net_id, 'dmg': dmg, 'crit': crit,
                                         'sx': round(self.center_x, 1), 'kb': kb})
                    hits.append(o)
                    if crit:
                        self.scene.particles.play(self.definition.crit['particles'], o.center_x, o.center_y)
                        melee.crit_fx(self.scene, o.center_x, o.center_y)
            audio.play_for(tool, 'swing', self.center_x, self.center_y)
            end = reach * attack.get('slash_at', 1.0)
            self.scene.add(fx.Slash(self.center_x + math.cos(self.swing_angle) * end,
                                    self.center_y + math.sin(self.swing_angle) * end,
                                    self.swing_angle, attack, tool.get('held_scale', 1) * reach_mult))
            self.after_strike(hits)
            if pogo_tile is not None:
                self.pogo_hit_fx(pogo_tile)
            if hits or parried or pogo_tile is not None:
                self.recoil(self.swing_angle)
            if hits:
                audio.play_for(tool, 'hit', hits[0].center_x, hits[0].center_y)
                fx.hit_stop(self.game, tool.get('hit_stop'))
                if tool.get('hit_shake'):
                    fx.shake(self.game.camera, **tool.hit_shake)
            return
        hits = melee.swing(self, tool, self.swing_angle, enemies, self.crit_chance(), self.definition.crit, damage,
                           self.hit_knockback(tool), reach_mult=self._charm_attack_reach)
        self.after_strike(hits)
        if pogo_tile is not None:
            self.pogo_hit_fx(pogo_tile)
        if hits or parried or pogo_tile is not None:
            self.recoil(self.swing_angle)
        if hits:
            fx.hit_stop(self.game, tool.get('hit_stop'))
            if tool.get('hit_shake'):
                fx.shake(self.game.camera, **tool.hit_shake)

    def hit_knockback(self, tool):
        """Sprinting and Heavy Blow push enemies harder (each multiplies the tool's [x, y] knockback)."""
        base = tool.get('knockback')
        if not base:
            return None
        mx, my = self._charm_kb
        if self.sprinting:
            sm = self.definition.sprint['hit_knockback']
            mx, my = mx * sm[0], my * sm[1]
        return None if (mx == 1.0 and my == 1.0) else [base[0] * mx, base[1] * my]

    def aim_angle(self):
        mx, my = self.game.input.mouse_world
        return math.atan2(my - self.center_y, mx - self.center_x)

    def update_swim(self, dt):
        if self.liquid is None:
            return
        self.fall_start = None
        if self.swimming():
            inp = self.game.input
            self.swim(dt, inp.key(C['jump']), inp.key(C['down']))

    def update_bubbles(self, dt, liquid):
        bubbles = liquid.get('bubbles') if liquid else None
        self.bubble_timer -= dt
        if not bubbles or self.bubble_timer > 0:
            return
        self.bubble_timer = random.uniform(*bubbles['interval'])
        ox, oy = self.definition.bubble_offset
        x, y = self.center_x + self.facing * ox, self.y + oy
        top = self.world.liquids.surface_y(x, y)
        if top is None or y <= top:
            return
        effect = content.particles[bubbles['particles']]
        reach = (y - top) / effect.speed[1]
        life = effect.life
        self.scene.particles.play(effect.id, x, y, life=(min(life[0], reach), min(life[1], reach)))

    def update_breath(self, dt):
        b = self.definition.breath
        liquid = self.head_liquid()
        self.update_bubbles(dt, liquid)
        if liquid is None or not liquid.get('drown') or self.effects.grants('no_drown'):
            if self.holding_breath and self.breath < b['seconds'] * b['gasp_below']:
                self.sound('gasp')
            self.holding_breath = False
            self.breath = min(b['seconds'], self.breath + b['refill'] * dt)
            self.drown_timer = 0.0
            return
        self.holding_breath = True
        self.breath = max(0.0, self.breath - dt)
        self.drown_timer -= dt
        if self.breath <= 0 and self.drown_timer <= 0:
            self.drown_timer = b['interval']
            self.damage(b['damage'], ignore_invulnerability=True)

    def update_climb(self, dt):
        self.climb_ignore = max(0.0, self.climb_ignore - dt)
        climb = self.world.climb_at(*self.outer_rect) if self.climb_ignore <= 0 else None
        self.climbing = climb is not None
        inp = self.game.input
        vx, vy = self.velocity
        if climb is None:
            self.vine_top = max(0.0, self.vine_top - dt)
            top = self.vine_jump
            if self.vine_top > 0 and top and inp.key(C['jump']) and self.controls is not None:
                self.vine_top = 0.0
                self.climb_ignore = top['ignore']
                self.velocity = (vx, -self.jump_speed * top.get('boost', 1.0))
                self.on_jump()
            return
        top = climb.get('top_jump')
        self.vine_jump, self.vine_top = top, 0.0
        if top:
            x, y, w, h = self.outer_rect
            if self.world.climb_at(x, y - top['probe'], w, top['probe']) is None:
                self.vine_top = top['coyote']
        if inp.key(C['jump']):
            target = -climb['up_speed']
        elif inp.key(C['down']):
            target = climb['down_speed']
        else:
            target = min(vy, climb['slide_speed'])
        self.velocity = (vx, target - self.gravity * dt / 2)
        self.fall_start = None

    def update_slow(self, dt):
        self.slowed = False
        for block in self.world.overlap_blocks(*self.outer_rect):
            block.call('on_overlap', self, dt)

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        amount = enemy_hit(amount, attacker)
        taken = self.effects.factor('damage_taken')
        if taken != 1.0 and amount > 0 and not self.dead:
            scaled = amount * taken
            amount = math.floor(scaled) + (random.random() < scaled - math.floor(scaled))
            if amount <= 0:
                self.on_resisted()
                return False
        # melee parry (experimental, combat.melee_parry): an enemy's blow from close up waits `window` seconds
        # before it hurts; swinging back at that enemy in that time cancels both (Player.parry_blows)
        if self.holds_blow(attacker, ignore_invulnerability):
            if all(b[1] is not attacker for b in self.held_blows):
                self.held_blows.append([melee.MELEE_PARRY['window'], attacker, amount, source_x, knockback, crit])
            return True
        return super().damage(amount, source_x, knockback, ignore_invulnerability, crit, attacker)

    def on_resisted(self):
        # a hit that an effect's damage_taken turned into 0 (resistance): the color of that effect bursts out
        emitter = getattr(self.scene, 'particles', None)
        resist = next((e for e in self.effects.defs() if e.get('modifiers', {}).get('damage_taken', 1) < 1), None)
        if emitter is not None and resist is not None and resist.get('resist_particles'):
            emitter.play(resist.resist_particles, self.center_x, self.center_y, color=resist.color)
        self.invulnerable = max(self.invulnerable, self.definition.invulnerability * self.invulnerability_factor())

    def fall_immune(self):
        return self.effects.grants('no_fall_damage')

    def immune_to(self, tags):
        return self.effects.immune(tags)

    def holds_blow(self, attacker, ignore_invulnerability):
        p = melee.MELEE_PARRY
        if not p['enabled'] or attacker is None or ignore_invulnerability or self.tool is None:
            return False
        if self.dead or self.destroyed or self.invulnerable > 0 or 'enemy' not in getattr(attacker, 'tags', ()):
            return False
        reach = p['reach'] * config.TILE
        return math.hypot(attacker.center_x - self.center_x, attacker.center_y - self.center_y) <= reach

    def update_held_blows(self, dt):
        for blow in list(self.held_blows):
            blow[0] -= dt
            if blow[0] <= 0 and blow in self.held_blows:
                self.held_blows.remove(blow)
                _, attacker, amount, sx, kb, crit = blow
                super().damage(amount, sx, kb, False, crit, attacker)

    def parry_blows(self, angle, half):
        # the held blows whose enemy is in the swing's direction: both attacks cancel out
        parried = []
        for blow in list(self.held_blows):
            attacker = blow[1]
            if melee.faces(self, angle, half, attacker):
                self.held_blows.remove(blow)
                parried.append(attacker)
        for attacker in parried:
            x, y = (self.center_x + attacker.center_x) / 2, (self.center_y + attacker.center_y) / 2
            melee.melee_parry_fx(self.scene, x, y)
            if self.scene.is_net_client():
                self.scene.net_send({'t': 'melee_parry', 'x': round(x, 1), 'y': round(y, 1)})
            elif getattr(self.scene, 'net', None) is not None and self.scene.net.is_host:
                self.scene.net.server.broadcast({'t': 'fx', 'k': 'melee_parry', 'x': round(x, 1), 'y': round(y, 1)})
            self.game.emit('player_parried', attacker)
            hooks.emit('player_parry', self, attacker, self.scene)
        if parried:
            self.start_riposte()
        return parried

    def on_damaged(self, amount):
        self.reviving = None
        feedback, cam = self.definition.hurt_feedback, self.game.camera
        fx.shake(cam, **feedback['shake'])
        flash = dict(feedback['flash'])
        flash['color'] = tuple(flash['color'])
        cam.flash(**flash)
        for item in self._equipped_charms:
            item.call('on_charm_damaged', self, amount)
        self.effects.call('on_effect_damaged', self, amount)
        hooks.emit('player_hurt', self, amount)
        if config.INVENTORY['close_on_damage']:
            for ov in ('inventory', 'loot'):
                if self.game.is_overlay_open(ov):
                    self.game.hide_overlay(ov)
        if config.MAP['close_on_damage'] and self.game.is_overlay_open('map'):
            self.game.hide_overlay('map')

    def update_walk(self, dt):
        self.emit_steps(dt, self.update_bob(), self.run_speed)
        self.emit_sprint_dust(dt)

    def emit_sprint_dust(self, dt):
        """Dust kicked backwards while sprinting on the ground."""
        s = self.definition.sprint
        emitter = getattr(self.scene, 'particles', None)
        if not (self.sprinting and self.on_ground) or emitter is None or not s.get('particles'):
            self.sprint_dust_timer = 0.0
            return
        self.sprint_dust_timer -= dt
        if self.sprint_dust_timer > 0:
            return
        self.sprint_dust_timer = s['particle_interval']
        lo, hi = emitter.presets[s['particles']]['angle']
        angle = (lo, hi) if self.facing > 0 else (180 - hi, 180 - lo)
        x, y, w, h = self.outer_rect
        emitter.play(s['particles'], x + w / 2 - self.facing * w / 3, y + h - 1, angle=angle)

    @property
    def reach(self):
        return self.definition.reach * config.TILE * self._charm_mining_reach

    @property
    def interact_range(self):
        # right click on something that isn't mined: a waystone, a fallen teammate's body
        return self.definition.interact_reach * config.TILE

    def update_target(self):
        mx, my = self.game.input.mouse_world
        x0, y0 = self.center_x, self.center_y
        tile = self.world.to_tile(mx, my)
        if self.world.is_selectable(*tile) and self.can_reach(tile):
            self.target = tile
            return
        dist = math.hypot(mx - x0, my - y0)
        if dist > self.reach:
            mx, my = x0 + (mx - x0) * self.reach / dist, y0 + (my - y0) * self.reach / dist
        self.target = self.world.raycast(x0, y0, mx, my, hit=self.aim_hit())

    def aim_hit(self, tile=None):
        """Raycast test for aiming: skips the non-solid blocks the player is standing in (grass, vines...),
        unless that block is the one being aimed at."""
        world = self.world
        x, y, w, h = self.outer_rect
        tx0, ty0 = world.to_tile(x, y)
        tx1, ty1 = world.to_tile(x + w - 1, y + h - 1)
        inside = {(tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)
                  if not world.is_solid(tx, ty) and (tx, ty) != tile}
        return lambda tx, ty: (tx, ty) not in inside and world.is_selectable(tx, ty)

    def can_reach(self, tile, reach=None):
        world, x0, y0 = self.world, self.center_x, self.center_y
        x, y, w, h = world.tile_rect(*tile)
        nx, ny = min(max(x0, x), x + w), min(max(y0, y), y + h)
        if math.hypot(nx - x0, ny - y0) > (self.reach if reach is None else reach):
            return False
        inset, hit = self.definition.target_inset, self.aim_hit(tile)
        for fx in (inset, w / 2, w - inset):
            for fy in (inset, h / 2, h - inset):
                if world.raycast(x0, y0, x + fx, y + fy, hit=hit) == tile:
                    return True
        return False

    def mine_rate(self, block):
        tool = self.tool
        base = tool.call_first('mining_speed', block, default=tool.mining_speed)
        rate = block.call_first('mine_rate', tool, base, default=base / block.mine_time)
        return hooks.modify('player_stat', rate * self.effects.factor('mining_speed') * self._charm_mining_speed,
                            self, 'mining_speed')

    def stop_mining(self):
        # a block left half mined keeps its cracks (World.cracked) and picks up from there next time
        tile, progress = self.mining, self.mine_progress
        self.mining, self.mine_progress = None, 0.0
        if tile is None or progress <= 0 or getattr(self, 'world', None) is None:
            return
        if self.world.crack(*tile, progress):
            # in LAN everyone sees the cracks: the host keeps them (and saves them) and tells the rest
            msg = {'t': 'crack', 'tx': tile[0], 'ty': tile[1], 'p': round(progress, 3)}
            scene = self.scene
            if scene is None or not hasattr(scene, 'is_net_client'):
                return
            if scene.is_net_client():
                scene.net_send(msg)
            elif scene.is_net_host():
                scene.net.server.broadcast(msg)

    def co_miners(self, tile):
        # LAN teammates picking at this same block right now (their state says which tile and how far)
        net = getattr(self.scene, 'net', None)
        if net is None:
            return []
        return [rp for rp in net.remotes.values()
                if not rp.dead and getattr(rp, 'mining_tile', None) == tile]

    def co_allies(self, tile, block):
        # hired miners digging this same block: how far each is, as a fraction of the block
        if self.scene is None or not hasattr(self.scene, 'spatial'):
            return []
        cx, cy = self.world.tile_center(*tile)
        out = []
        for o in self.scene.spatial('ally').near(cx, cy, 3 * config.TILE):
            mine = o.definition.get('mine') if getattr(o, 'dig', None) == tile and not o.destroyed else None
            if mine:
                out.append(o.dig_time / max(1e-6, block.mine_time * mine['time_factor']))
        return out

    def can_mine(self, tile):
        return self.world.can_break(*tile) and not self.spared(tile)

    def spared(self, tile):
        # co-op: never the block a teammate stands on, nor the one holding a teammate's grappling hook (picking it by
        # mistake drops him, maybe to his death)
        scene = self.scene
        if not hasattr(scene, 'all_players'):
            return False
        tx, ty = tile
        mine = self.stands_on(self, tx, ty)     # digging down together on the same block is fine
        for p in scene.all_players(alive_only=True):
            if p is self:
                continue
            if not mine and self.stands_on(p, tx, ty):
                return True
            hook = getattr(p, 'grapple_info', None)
            if hook and hook.get('st') == 'stuck' and hook.get('tile') and tuple(hook['tile']) == (tx, ty):
                return True
        return False

    def stands_on(self, p, tx, ty):
        # whether the block (tx, ty) is right under p's feet
        x, y, w, h = p.outer_rect
        left, feet = self.world.to_tile(x, y + h + 1)
        return feet == ty and left <= tx <= self.world.to_tile(x + w - 1, y)[0]

    def crack_of(self, tile, block):
        # what is left of an earlier try at this block (none if it is a different block now)
        num, progress = self.world.cracked.pop(tile, (None, 0.0))
        return progress if num == block.num else 0.0

    def update_mining(self, dt):
        world, tile = self.world, self.target
        block = world.block_at(*tile) if tile else None
        if not (block and self.using_mouse() and self.can_mine(tile)):
            self.stop_mining()
            return
        if tile != self.mining:
            self.stop_mining()
            self.mining, self.mine_progress = tile, self.crack_of(tile, block)
        cx, _ = world.tile_center(*tile)
        self.face(1 if cx >= self.center_x else -1)
        others = [o.mine_progress for o in self.co_miners(tile)] + self.co_allies(tile, block)
        rate = self.mine_rate(block) * (1 + self.definition.coop_mining['per_player'] * len(others))
        self.mine_progress += dt * rate
        if others:
            # everyone on the same block (teammates and hired miners) shares one progress:
            # catch up with whoever is furthest along
            self.mine_progress = max(self.mine_progress, max(others))
        strikes = self.strikes()
        self.swing += dt
        if self.mine_progress >= 1:
            self.mining, self.mine_progress = None, 0.0
            if self.scene.is_net_client():
                self.scene.net_send({'t': 'mine_break', 'tx': tile[0], 'ty': tile[1]})
            else:
                world.break_block(*tile, player=self)
                self.scene.net_tile_changed(*tile)
            self.game.emit('player_mined', block)
        elif self.strikes() != strikes:
            audio.play_for(block, 'mine', *world.tile_center(*tile))
            jitter = config.VISUALS['mine_jitter']
            self.strike_time = jitter['duration']
            p = jitter['pixels']
            self.strike_offset = random.choice(((p, 0), (-p, 0), (0, p), (0, -p)))

    def strikes(self):
        """How many times the pickaxe has reached the end of its swing (see draw_tool)."""
        return math.floor((self.swing * self.definition.tool_swing['speed'] - math.pi / 2) / math.pi)

    def give(self, item_id, count=1):
        added = self.inventory.add(item_id, count)
        if added:
            audio.play_for(content.items[item_id], 'pickup')
            self.game.emit('item_picked', (item_id, added))
            hooks.emit('player_pickup', self, item_id, added)
        return added

    def draw_cracked(self, screen, ox, oy):
        world, t = self.world, config.TILE
        stages, alpha = config.VISUALS['cracks']['stages'], config.VISUALS['cracks']['idle_alpha']
        for tile, (num, progress) in list(world.cracked.items()):
            block = world.block_at(*tile)
            if block is None or block.num != num:
                del world.cracked[tile]     # broken or replaced since
                continue
            stage = min(stages, int(progress * (stages + 1)))
            if stage > 0:
                screen.blit(art.cracks_faded(stage, alpha), (round(tile[0] * t - ox), round(tile[1] * t - oy)))

    def draw(self):
        game, t = self.game, config.TILE
        screen, ox, oy = game.screen, game._ox, game._oy
        self.draw_cracked(screen, ox, oy)
        if self.target:
            tx, ty = self.target
            pos = (round(tx * t - ox), round(ty * t - oy))
            if self.mining == self.target:
                block = self.world.block_at(tx, ty)
                if self.strike_time > 0 and block is not None:
                    dx, dy = self.strike_offset
                    pos = (pos[0] + dx, pos[1] + dy)
                    screen.blit(self.world.tiles[block.num].variants(t)[0], pos)
                stages = config.VISUALS['cracks']['stages']
                stage = min(stages, int(self.mine_progress * (stages + 1)))
                if stage > 0:
                    screen.blit(art.cracks(stage), pos)
            screen.blit(art.block_selected(), pos)
        if self.death_time is None:
            self.draw_preview(screen, ox, oy)
            self.draw_tool(screen, ox, oy)

    def trajectory(self):
        launch = self.launched()
        if launch is None or self.dead or self.wheel_open() or not self.game.has_input(self.scene):
            return []
        spec = config.VISUALS['throw_preview']
        # whole world pixels for the start and the mouse, so sub-pixel jitter of the body or the camera doesn't
        # shift the dashes every frame while nothing moves
        mx, my = self.game.input.mouse_world
        x, y = round(self.center_x), round(self.center_y)
        vx, vy = self.launch_velocity(launch, (x, y), (math.floor(mx), math.floor(my)))
        d = content.entities[launch['entity']] if 'entity' in launch else None
        gravity, max_fall = self.launch_gravity(launch), d.get('max_fall', math.inf) if d else math.inf
        # the same step its flight uses, so the line and the flight match: the physics' fixed step, or one frame for
        # what moves on its own (`"own_flight": true`: thrown torch, arrow; the grappling hook, with no entity)
        own = d is None or d.get('own_flight')
        # the nominal frame, not this frame's dt: it changes a little every frame and the line flickered
        step = (1 / self.game.fps if self.game.fps else spec['step']) if own else getattr(self.scene, 'physics_step', spec['step'])
        points = [(x, y)]
        for _ in range(int(spec['max_time'] / step)):
            vy = min(max_fall, vy + gravity * step)
            x, y = x + vx * step, y + vy * step
            if self.world.is_solid(*self.world.to_tile(x, y)):
                break
            points.append((x, y))
        return points

    def draw_preview(self, screen, ox, oy):
        held = self.held
        item = content.items[held['item']] if held is not None else None
        if item is None or not item.get('places') or self.wheel_open() or not self.game.has_input(self.scene):
            return
        block = content.blocks[item.places]
        tile = self.world.to_tile(*self.game.input.mouse_world)
        if not self.can_place(block, tile):
            return
        t = config.TILE
        image = self.world.tiles[block.num].variants(t)[0].copy()
        image.set_alpha(config.VISUALS['place_preview_alpha'])
        screen.blit(image, (round(tile[0] * t - ox), round(tile[1] * t - oy)))

    def held_point(self, at):
        # a point of the held item's image (image pixels from its center), where draw_held left it this frame
        (surface, scale), x, y, angle, flip, *_ = self.held_draw
        dx, dy = art.spun(angle, -at[0] if flip else at[0], at[1])
        return x + dx * scale, y + dy * scale

    def can_toss(self, item_id):
        # the last mining tool stays: without it you can't dig out of anywhere. `item_id` is already out of the slots
        tool = self.definition.mining_tool
        if content.items[item_id].get('keep'):
            return False
        if content.items[item_id].get('tool') != tool:
            return True
        return any(s is not None and content.items[s['item']].get('tool') == tool for s in self.inventory.slots)

    def toss(self, item_id, count):
        # thrown out of the inventory: in front of the player, a little up; it can't be picked up again right away
        spec = self.definition.toss
        ox, oy = spec['offset']
        (vx, vy), (sx, sy) = spec['speed'], spec['spread']
        if self.scene.is_net_client():
            self.scene.net_send({'t': 'toss_item', 'item': item_id, 'count': count,
                                 'x': round(self.center_x + ox * self.facing, 1), 'y': round(self.center_y + oy, 1),
                                 'vx': round(self.facing * vx, 1), 'vy': round(vy, 1)})
            return
        if count > config.DROPS['merge']['threshold']:
            drop = self.scene.add_drop(item_id, self.center_x + ox * self.facing, self.center_y + oy,
                                       launch=False, pickup_delay=spec['pickup_delay'], count=count)
            if drop is not None:
                drop.velocity = (self.facing * vx, vy)
            return
        for _ in range(count):
            drop = self.scene.add_drop(item_id, self.center_x + ox * self.facing, self.center_y + oy,
                                       launch=False, pickup_delay=spec['pickup_delay'])
            if drop is not None:
                drop.velocity = (self.facing * (vx + random.uniform(-sx, sx)), vy + random.uniform(-sy, sy))

    def face_aim(self):
        # holding something you aim (the bow) or throw (dynamite, torch, the grappling hook), the player looks at
        # the mouse, not where it walks
        held = self.held
        if held is None or self.hang is not None or self.tool is not None or self.wheel_open() \
                or not self.game.has_input(self.scene):
            return
        item = content.items[held['item']]
        if item.get('held_aim') is not None or item.get('throws') or item.get('grapple') or item.get('boomerang'):
            self.face(1 if self.game.input.mouse_world[0] >= self.center_x else -1)

    def draw_aimed(self, item):
        # a bow points at the mouse: `held_aim` is the direction its image points to (degrees, 0 = right,
        # 90 = down), so it's turned by the difference; it's held on the side the mouse is on
        aim = math.degrees(self.aim_angle())
        hx, hy = self.definition.held_item['aim_offset']
        side = 1 if abs(aim) <= 90 else -1
        angle, flip = art.aim_rotation(item, aim, side)
        self.held_draw = (self.held_image(item), self.center_x + hx * side, self.center_y + hy, angle, flip, None)

    def update_held_fire(self, dt):
        # a lit item in the hand (torch, dynamite fuse) keeps throwing a few particles; not under water
        fire, self.held_fire = self.held_fire, None
        self.held_fire_t -= dt
        if fire is None or self.liquid is not None or self.held_fire_t > 0:
            return
        spec, at = fire
        self.held_fire_t = spec['interval']
        self.scene.particles.play(spec['particles'], *at)

    def draw_tool(self, screen, ox, oy):
        d = self.definition
        tool = self.tool
        self.held_fire = None
        if tool is None:
            held = self.held
            if held is not None:
                item = content.items[held['item']]
                if held.get('in_use'):
                    pass  # the grappling hook is out: the rope leaves from an empty hand
                elif item.get('held_aim') is not None:
                    self.draw_aimed(item)
                else:
                    draw_held(screen, self.held_image(item), self, d.held_item['hand_offset'], d.held_item['angle'],
                              ox, oy)
                if item.get('held_flame'):
                    self.held_fire = item.held_flame, self.held_point(item.held_flame['at'])
            return
        hang = self.hang
        if hang is not None:
            # stuck in the wall, the head hidden inside the block; tired, it slips out and shakes
            h, k = d.hang, hang['tired']
            offset = (h['hand_offset'][0] - h['slip'] * k, h['hand_offset'][1])
            angle = h['angle'] + h['slip_angle'] * k + (random.uniform(-1, 1) * h['tremble_angle'] * k)
            draw_held(screen, self.held_image(tool), self, offset, angle, ox, oy, hide=self.wall_rect(hang))
            return
        angle = d.tool_idle_angle
        swing = d.tool_swing
        if self.attack_anim > 0:
            progress = 1 - self.attack_anim / max(0.01, self.attack_swing_time)
            angle = swing['from'] + swing['range'] * math.sin(progress * math.pi)
        elif self.mining:
            angle = swing['from'] + swing['range'] * abs(math.sin(self.swing * swing['speed']))
        angle += tool.get('held_angle', 0)    # an image drawn in another pose (the axe) turned to match the pickaxe
        draw_held(screen, self.held_image(tool), self, d.tool_hand_offset, angle, ox, oy)

    def debug_draw(self, screen, ox, oy):
        active = self.attack_anim > 0
        if self.tool is not None:
            melee.draw_cone(screen, self.center_x, self.center_y, self.swing_angle if active else self.aim_angle(),
                            self.tool, ox, oy, active, reach_mult=self._charm_attack_reach)
        center = (round(self.center_x - ox), round(self.center_y - oy))
        gfx.circle(screen, config.VISUALS['debug_reach_color'], center, round(self.reach), 1)
        if self.target:
            tx, ty = self.world.tile_center(*self.target)
            gfx.line(screen, config.VISUALS['debug_reach_color'], center, (round(tx - ox), round(ty - oy)))
