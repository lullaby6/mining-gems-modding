import math, random
from engine import Sprite, gfx
from src import art, config, content, pixel_fx
from src.effects import Swirl, tint_of
from src.entities.entity import entity_image
from src.ui import fonts
from src.ui.widgets import pixel_bar
from src.world.liquids import dominant

NET = config.NET
REV = NET['revive']
BAR = config.load_data('ui/hud.json')['player_bar']
_revive_icons = {}


def _revive_icon(name, size, color):
    key = (name, size, tuple(color))
    if key not in _revive_icons:
        _revive_icons[key] = fonts.icon(name, size, tuple(color))
    return _revive_icons[key]


def apply_corpse_visuals(entity, dt, revive_progress=0.0):
    """Drives the tip-over death animation and persistent downed-corpse pose/glow/lift in LAN co-op."""
    anim = entity.definition.death_animation
    entity.death_time += dt
    k = min(1.0, entity.death_time / anim['duration'])
    prog = max(0.0, min(1.0, float(revive_progress)))
    entity.image_scale_x = entity.image_scale_y = 1.0
    base_oy = entity.definition.image_offset[1]
    if k < 1.0:
        entity.image_rotation = -entity.facing * anim['tip'] * k
        flash = anim['flash']
        entity.tint = (flash[0], flash[1], flash[2], round(flash[3] * (1 - k)))
        entity.image_offset_y = base_oy
        return
    entity.visible = True
    t_now = getattr(entity.game, 'time', 0.0)
    # Straighten and gently levitate the corpse as a teammate channels life into it
    entity.image_rotation = -entity.facing * anim['tip'] * (1.0 - prog * 0.85)
    bob = math.sin(t_now * 10.0) * 1.2 * prog if prog > 0 else 0.0
    entity.image_offset_y = base_oy - REV['corpse_lift'] * prog + bob
    c0, c1 = REV['corpse_tint'], REV['corpse_revive_tint']
    if prog > 0:
        pulse = 0.72 + 0.28 * math.sin(t_now * 12.0)
        entity.tint = (round(c0[0] + (c1[0] - c0[0]) * prog),
                       round(c0[1] + (c1[1] - c0[1]) * prog),
                       round(c0[2] + (c1[2] - c0[2]) * prog),
                       min(255, round((c0[3] + (c1[3] - c0[3]) * prog) * pulse)))
    else:
        entity.tint = tuple(c0)
    base_l = REV['corpse_light']
    entity.light = dict(base_l,
                        radius=base_l['radius'] * (1.0 + 0.65 * prog),
                        intensity=base_l['intensity'] * (1.0 + 1.1 * prog))


_PLUS = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))


def draw_revive_fx(game, src_pos, dst_pos, progress):
    """Life-transfer beam and progress ring over a corpse being revived, drawn in art pixels (pixel_fx)."""
    prog = max(0.0, min(1.0, float(progress)))
    if prog <= 0:
        return
    t_now = game.time
    x0, y0 = src_pos
    x1, y1 = dst_pos
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist > 2:
        nx, ny = -dy / dist, dx / dist
        steps = max(6, min(24, int(dist // 3)))
        amp = REV['beam_wave_amp'] * (0.6 + 0.4 * prog)
        freq, speed = REV['beam_wave_freq'], REV['beam_wave_speed']
        pts = []
        for i in range(steps + 1):
            u = i / steps
            wave = math.sin(u * math.tau * freq - t_now * speed) * amp * math.sin(u * math.pi)
            pts.append((x0 + dx * u + nx * wave, y0 + dy * u + ny * wave))
        g = REV['beam_glow'] + 2
        left, top = math.floor(min(p[0] for p in pts)) - g, math.floor(min(p[1] for p in pts)) - g
        right, bottom = math.ceil(max(p[0] for p in pts)) + g, math.ceil(max(p[1] for p in pts)) + g
        surf = pixel_fx.canvas(right - left + 1, bottom - top + 1)
        path = pixel_fx.polyline([(round(px - left), round(py - top)) for px, py in pts])
        outer, core = tuple(REV['beam_color']), tuple(REV['beam_core'])
        glow = _PLUS if REV['beam_glow'] else ((0, 0),)
        for x, y in path:
            for ax, ay in glow:
                surf.set_at((x + ax, y + ay), outer)
        # dashes of the light colour flow along the beam, from the reviver to the corpse
        dash, shift = max(1, REV['beam_dash']), int(t_now * REV['beam_dash_speed'])
        for i, (x, y) in enumerate(path):
            if ((i - shift) // dash) % 2 == 0:
                surf.set_at((x, y), core)
        n = REV['beam_orbs']
        for k in range(n):
            x, y = path[int(((t_now * 1.15 + k / n) % 1.0) * (len(path) - 1))]
            for ax, ay in ((1, 1), (-1, 1), (1, -1), (-1, -1), (2, 0), (-2, 0), (0, 2), (0, -2)):
                surf.set_at((x + ax, y + ay), outer)
            for ax, ay in _PLUS:
                surf.set_at((x + ax, y + ay), core)
        pixel_fx.blit(game, surf, left, top)
    # progress ring (clockwise from 12 o'clock) with a blinking heart, over the corpse
    cx, cy = x1, y1 - REV['ring_above']
    ring = pixel_fx.ring(REV['ring_radius'], REV['ring_width'], REV['ring_color'], prog, track=REV['ring_track'],
                         fill=REV['ring_bg'], tip=REV['ring_glow'], outline=REV['ring_outline'])
    pixel_fx.blit_centered(game, ring, cx, cy)
    lit = prog > 0.85 or math.sin(t_now * REV['heart_blink']) > 0.55
    heart = pixel_fx.pattern(REV['heart'], REV['ring_glow'] if lit else REV['ring_color'], REV['heart_outline'])
    pixel_fx.blit_centered(game, heart, cx, cy + (0 if lit else 1))


class RemotePlayer(Sprite):
    """Visual and logical proxy for a remote LAN teammate (interpolated, with name tag, held item, hang, grapple & light)."""
    saveable = False

    def __init__(self, pid, name, color, x, y, world=None):
        d = content.entities['player']
        w, h = d.size
        ox, oy = d.image_offset
        super().__init__(x=x, y=y, z=d.get('z', 5), width=w, height=h, image=entity_image(d),
                         image_offset_x=ox, image_offset_y=oy, tags=['player', 'remote_player'])
        self.definition = d
        self.world = world
        self.pid = pid
        self.player_name = name
        self.tag_color = tuple(color)
        self.tx, self.ty = float(x), float(y)
        self.vx, self.vy = 0.0, 0.0
        self.on_ground = False
        self.squash = [1.0, 1.0]
        self.facing = 1
        self.health = d.health
        self.max_health = d.health
        self.base_health = d.health
        self.dead = False
        self.state_seen = False         # the first state (someone who joins already dead) doesn't show the death notice
        self.death_time = None
        self._revive_grace = 0.0
        self.reviving_info = None
        self.revive_progress = 0.0
        self.revive_source = None
        self.chat_text = None
        self.chat_time = 0.0
        self.held_id = None
        self.aim_angle = 0.0
        self.swing = 0.0
        self.grapple_info = None
        self.hang_info = None
        self.mining_tile = None
        self.mine_progress = 0.0
        self.light = d.get('light')
        self.base_light = self.light
        self.inventory_save = None
        self.charms_save = None
        self.charms = []
        self.effect_ids = []
        self.swirl = Swirl()
        self._charm_gathering = None
        self._charm_max_hp = 0
        self.depth = 0
        self.ping_ms = 0
        self._tag_surf = None
        self._corpse_tag_surf = None
        self._build_tag()

    @property
    def outer_rect(self):
        c = self.definition.get('corner_radius', 0)
        return self.x - c, self.y - c, self.width + 2 * c, self.height + 2 * c

    def _liquid_here(self):
        # the liquid this teammate is in, read from this machine's liquids (the same everywhere in LAN), so the
        # AI can ask a RemotePlayer what it asks a Player (Living.liquid / liquid_depth)
        world = self.world
        if world is None or getattr(world, 'liquids', None) is None:
            return None, 0.0
        return dominant(world.liquids.touching(*self.outer_rect))

    @property
    def liquid(self):
        return self._liquid_here()[0]

    @property
    def liquid_depth(self):
        return self._liquid_here()[1]

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        if self.dead or self.destroyed:
            return False
        net = getattr(self.scene, 'net', None)
        if net is not None and net.is_host and net.server is not None:
            from src.entities.living import enemy_hit
            amount = enemy_hit(amount, attacker)
            sx = self.center_x if source_x is None else source_x
            kb = (list(knockback) if isinstance(knockback, (list, tuple))
                  else ([knockback, knockback] if knockback is not None else list(NET['remote_knockback'])))
            # eid: who hit (the client can parry that enemy's blow, Player.damage)
            net.server.send(self.pid, {'t': 'hit_player', 'dmg': int(amount), 'sx': round(sx, 1),
                                       'kb': kb, 'ign': bool(ignore_invulnerability),
                                       'eid': net.obj_to_id.get(attacker)})
            return True
        return False

    def notify_death(self):
        scene = self.scene
        if scene is None or not hasattr(scene, 'show_notice'):
            return
        alive, total = len(scene.all_players(alive_only=True)), len(scene.all_players(alive_only=False))
        scene.show_notice('lan_death', name=self.player_name, alive=alive, total=total)

    def emit_hit(self, effect=None):
        emitter = getattr(self.scene, 'particles', None)
        if emitter is not None and effect:
            emitter.play(effect, self.center_x, self.center_y, color=self.definition.get('hit_color'))

    def _build_tag(self):
        font = fonts.text_font(BAR['tag']['font_size'])
        txt = font.render(self.player_name, True, self.tag_color)
        sh = font.render(self.player_name, True, tuple(BAR['tag']['shadow']))
        surf = gfx.new((txt.get_width() + 2, txt.get_height() + 2))
        surf.blit(sh, (1, 2))
        surf.blit(txt, (0, 0))
        self._tag_surf = surf
        # Downed corpse tag: skull icon + crimson player name
        c_col = tuple(REV['corpse_tag_color'])
        sk = _revive_icon('skull', BAR['tag']['font_size'], c_col)
        ctxt = font.render(self.player_name, True, c_col)
        csh = font.render(self.player_name, True, tuple(BAR['tag']['shadow']))
        gap = 4
        cw = sk.get_width() + gap + ctxt.get_width() + 2
        ch = max(sk.get_height(), ctxt.get_height() + 2)
        csurf = gfx.new((cw, ch))
        csurf.blit(sk, (0, (ch - sk.get_height()) // 2))
        csurf.blit(csh, (sk.get_width() + gap + 1, (ch - ctxt.get_height()) // 2 + 1))
        csurf.blit(ctxt, (sk.get_width() + gap, (ch - ctxt.get_height()) // 2))
        self._corpse_tag_surf = csurf

    def can_revive_from(self, player):
        return self.corpse_reachable(player, REV['range'])

    def can_loot_from(self, player):
        # right click on the body opens its inventory (src/scenes/loot.py)
        return self.corpse_reachable(player, content.entities['player'].interact_reach)

    def corpse_reachable(self, player, tiles):
        if not self.dead or self.destroyed or player is None or player.dead:
            return False
        dist = math.hypot(player.center_x - self.center_x, player.center_y - self.center_y)
        if dist > tiles * config.TILE:
            return False
        if self.world is not None and self.world.raycast(player.center_x, player.center_y,
                                                         self.center_x, self.center_y) is not None:
            return False
        return True

    @property
    def hearts(self):
        # max health gained with hearth ore (excluding equipped charm bonus, kept when leaving and rejoining)
        return max(0, self.max_health - self.base_health - self._charm_max_hp)

    def apply_state(self, st):
        nx, ny = float(st.get('x', self.tx)), float(st.get('y', self.ty))
        if math.hypot(nx - self.x, ny - self.y) > NET['snap_distance']:
            self.x, self.y = nx, ny
        self.tx, self.ty = nx, ny
        self.vx, self.vy = float(st.get('vx', 0.0)), float(st.get('vy', 0.0))
        self.on_ground = bool(st.get('g', False))
        sq = st.get('sq')
        self.squash = [float(sq[0]), float(sq[1])] if sq and len(sq) == 2 else [1.0, 1.0]
        self.facing = 1 if st.get('f', 1) >= 0 else -1
        self.flip_x = self.facing < 0
        self.health = int(st.get('hp', self.health))
        self.max_health = max(1, int(st.get('mhp', self.max_health)))
        was_dead = self.dead
        incoming_dead = bool(st.get('dead', False))
        if incoming_dead and self._revive_grace > 0:
            incoming_dead = False
        elif not incoming_dead:
            self._revive_grace = 0.0
        self.dead = incoming_dead
        if self.dead and not was_dead:
            self.death_time = 0.0
            self.visible = True
            if self.state_seen:
                self.notify_death()
            self.grapple_info = None
            self.hang_info = None
            self.mining_tile = None
            self.mine_progress = 0.0
            self.reviving_info = None
        elif not self.dead and was_dead:
            self.death_time = None
            self.revive_progress = 0.0
            self.revive_source = None
            self.image_rotation = 0.0
            self.tint = None
            self.visible = True
            self.light = self.base_light
        elif not self.dead:
            self.visible = True
            self.light = self.base_light
        self.state_seen = True
        self.reviving_info = st.get('rev') if not self.dead else None
        self.held_id = st.get('held')
        self.aim_angle = float(st.get('aim', 0.0))
        self.swing = float(st.get('sw', 0.0))
        self.grapple_info = st.get('grp')
        self.hang_info = st.get('hang')
        mt = st.get('mt')
        self.mining_tile = tuple(mt) if mt else None
        self.mine_progress = float(st.get('mp', 0.0))
        self.effect_ids = list(st.get('fx') or ())
        if not self.dead:
            self.tint = tint_of(self.effect_ids)     # poisoned: green
        if 'ch' in st:
            self.charms = [cid for cid in (st.get('ch') or ()) if cid]
            self._charm_gathering = None
            self._charm_max_hp = 0
            for cid in self.charms:
                item = content.items.get(cid)
                charm = item.get('charm') if item is not None else None
                if not charm:
                    continue
                if 'gathering' in charm:
                    self._charm_gathering = charm['gathering']
                self._charm_max_hp += charm.get('max_health', 0)
        if 'ping' in st:
            self.ping_ms = max(0, int(st['ping']))
        if self.world is not None:
            tx, ty = self.world.to_tile(self.center_x, self.center_y)
            self.depth = max(0, self.world.depth_at(tx, ty))

    def has_charm(self, item_id):
        return item_id in self.charms

    def get_charm(self, item_id):
        return content.items.get(item_id) if item_id in self.charms else None

    def snap_to(self, x, y):
        self.x = self.tx = float(x)
        self.y = self.ty = float(y)
        self.vx = self.vy = 0.0
        self.grapple_info = None
        self.hang_info = None
        self.mining_tile = None
        self.mine_progress = 0.0

    def update(self):
        dt = self.dt
        self.swirl.update(self, [] if self.dead else self.effect_ids, dt)
        if self._revive_grace > 0:
            self._revive_grace = max(0.0, self._revive_grace - dt)
        k = min(1.0, dt / max(0.001, NET['interp_delay']))
        self.x += (self.tx - self.x) * k
        self.y += (self.ty - self.y) * k
        if self.dead and self.death_time is not None:
            net = getattr(self.scene, 'net', None)
            wiped = net is not None and net.team_wiped
            if wiped:
                anim = self.definition.death_animation
                self.death_time += dt
                p = min(1.0, self.death_time / anim['duration'])
                self.image_rotation = -self.facing * anim['tip'] * p
                flash = anim['flash']
                self.tint = (flash[0], flash[1], flash[2], round(flash[3] * (1 - p))) if p < 1 else None
                self.light = None
                self.image_scale_x = self.image_scale_y = 1.0
                self.image_offset_y = self.definition.image_offset[1]
            else:
                apply_corpse_visuals(self, dt, self.revive_progress)
        else:
            tremble = 0
            if self.hang_info and self.hang_info.get('t', 0):
                tremble = random.choice((-1, 0, 1)) * self.definition.hang['tremble']
            elif self.grapple_info and self.grapple_info.get('t', 0):
                item = content.items.get(self.grapple_info.get('item'))
                if item is not None and item.get('grapple'):
                    tremble = random.choice((-1, 0, 1)) * item.grapple['grip']['tremble']
            self.image_offset_x = self.definition.image_offset[0] + tremble
            self.update_pose()

    def update_pose(self):
        # the walking bob and the jump / landing squash, like Living.update_bob and Player.update_squash
        d = self.definition
        walking = self.on_ground and abs(self.vx) > d.walk_min_speed
        bob = d.walk_bob['pixels'] if walking and math.sin(self.game.time * d.walk_bob['speed']) > 0 else 0
        sx, sy = self.squash
        self.image_scale_x, self.image_scale_y = sx, sy
        self.image_offset_y = d.image_offset[1] - bob + self.image_height * (1 - sy) / 2

    def draw_hires(self):
        if not self.visible:
            return
        game, scene = self.game, self.scene
        if self.dead:
            net = getattr(scene, 'net', None)
            if net is not None and net.team_wiped:
                return
            sx, sy = game.to_display(self.center_x, self.y - BAR['tag']['above'], snap=True)
            bob = round(math.sin(game.time * 3.0) * 2)
            tag = self._corpse_tag_surf
            game.screen.blit(tag, (round(sx - tag.get_width() / 2), round(sy - tag.get_height()) + bob))
            if self.revive_progress > 0 and self.revive_source is not None:
                draw_revive_fx(game, self.revive_source, (self.center_x, self.center_y), self.revive_progress)
            return
        if self.grapple_info:
            self._draw_grapple(game, scene)
        if self.held_id and self.held_id in content.items:
            self._draw_held(scene, content.items[self.held_id])
        # name tag and small HP bar above head at crisp window resolution
        sx, sy = game.to_display(self.center_x, self.y - BAR['tag']['above'], snap=True)
        tag = self._tag_surf
        game.screen.blit(tag, (round(sx - tag.get_width() / 2), round(sy - tag.get_height())))
        if self.health < self.max_health:
            # pixel art in world pixels (scaled by the zoom), like the sprite under it
            k = max(1, round(game.display_zoom))
            bar = pixel_bar(BAR['width'], BAR['height'], max(0, self.health) / self.max_health, BAR['style'], scale=k)
            game.screen.blit(bar, (round(sx - bar.get_width() / 2),
                                   round(sy - tag.get_height() - bar.get_height() - BAR['gap'] * k)))

    def _draw_held(self, scene, item):
        d = self.definition
        img = art.item_image(item)
        scale = item.get('held_scale', 1) * config.ITEMS['pixels'] / img.get_width()
        if self.hang_info and item.get('tool'):
            # exact same pose and wall-clipping as Player.draw_tool when hanging from a wall
            h, k = d.hang, float(self.hang_info.get('t', 0.0))
            side = int(self.hang_info.get('dir', self.facing))
            ox = h['hand_offset'][0] - h['slip'] * k
            oy = h['hand_offset'][1]
            angle = -(h['angle'] + h['slip_angle'] * k + random.uniform(-1, 1) * h['tremble_angle'] * k) * side
            tile = self.hang_info.get('tile')
            hide = self._wall_rect(tile) if (tile and self.world is not None) else None
            art.blit_rotated(scene, img, scale, self.center_x + ox * side, self.center_y + oy,
                             angle, flip=side < 0, hide=hide)
            return
        if item.get('held_aim') is not None:
            hx, hy = d.held_item['aim_offset']
            aim = math.degrees(self.aim_angle)
            side = 1 if abs(aim) <= 90 else -1
            angle, flip = art.aim_rotation(item, aim, side)
            art.blit_rotated(scene, img, scale, self.center_x + hx * side, self.center_y + hy, angle, flip=flip)
        elif item.get('tool'):
            hx, hy = d.tool_hand_offset
            angle = -(d.tool_idle_angle + self.swing + item.get('held_angle', 0)) * self.facing
            art.blit_rotated(scene, img, scale, self.center_x + hx * self.facing, self.center_y + hy,
                             angle, flip=self.facing < 0)
        else:
            hx, hy = d.held_item['hand_offset']
            angle = -(d.held_item['angle'] + item.get('held_angle', 0)) * self.facing
            art.blit_rotated(scene, img, scale, self.center_x + hx * self.facing, self.center_y + hy,
                             angle, flip=self.facing < 0)

    def _wall_rect(self, tile):
        world, (tx, ty) = self.world, tile
        top = ty - 1 if world.is_solid(tx, ty - 1) else ty
        bottom = ty + 1 if world.is_solid(tx, ty + 1) else ty
        x, y, w, h = world.tile_rect(tx, top)
        return x, y, w, (bottom - top + 1) * h

    def _draw_grapple(self, game, scene):
        # matches Grapple.draw() pixel-for-pixel in world coordinates with lighting
        info = self.grapple_info
        item = content.items.get(info.get('item'))
        if item is None or not item.get('grapple'):
            return
        s, g = item.grapple, item.grapple['grip']
        scale = s['scale']
        hx, hy = s['hand']
        x0, y0 = self.center_x + hx * self.facing, self.center_y + hy
        x1, y1 = float(info['x']), float(info['y'])
        state = info.get('st', 'stuck')
        tired = float(info.get('t', 0.0))
        if state == 'fly' and 'h' in info:
            heading = float(info['h'])
        elif math.hypot(x1 - x0, y1 - y0) > 1:
            heading = math.degrees(math.atan2(-(y1 - y0), x1 - x0))
        else:
            heading = float(info.get('h', 0.0))
        angle = heading - s['hook_angle'] + random.uniform(-1, 1) * g['tremble_angle'] * tired
        back = s['hook_back'] * scale + g['slip'] * tired
        rad = math.radians(heading)
        cx, cy = x1 - math.cos(rad) * back, y1 + math.sin(rad) * back
        tx, ty = art.spun(angle, *s['hook_tail'])
        self._draw_rope(game, scene, s, x0, y0, cx + tx * scale, cy + ty * scale)
        art.blit_rotated(scene, art.image(s['hook_image']), scale, cx, cy, angle)

    def _draw_rope(self, game, scene, s, x0, y0, x1, y1):
        n = max(1, int(max(abs(x1 - x0), abs(y1 - y0))))
        if n > 400:
            return
        pixels = []
        for k in range(n + 1):
            px, py = math.floor(x0 + (x1 - x0) * k / n), math.floor(y0 + (y1 - y0) * k / n)
            if not pixels or pixels[-1] != (px, py):
                pixels.append((px, py))
        lighting = getattr(scene, 'lighting', None)
        size, screen = math.ceil(game.display_zoom), game.screen
        shade = lambda color, light: tuple(c * l // 255 for c, l in zip(color, light))
        every = s['light_every']
        for color, grow in ((s['rope_outline'], 1), (s['rope_color'], 0)):
            light = (255, 255, 255)
            for i, (px, py) in enumerate(pixels):
                if i % every == 0 and lighting is not None:
                    light = lighting.color_at(px, py)
                dx, dy = game.to_display(px - grow, py - grow, snap=True)
                screen.fill(shade(color, light), gfx.Rect(dx, dy, size * (1 + 2 * grow), size * (1 + 2 * grow)))
