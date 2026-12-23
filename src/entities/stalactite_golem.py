import math, random
from src import art, config, content, fx
from src.entities.archer import Archer
from src.entities.chaser import Chaser
from src.entities.miner import Miner
from src.entities.walker import Walker


def orbit_point(cx, cy, angle, radius, squash):
    return cx + math.cos(angle) * radius, cy + math.sin(angle) * radius * squash


class StalactiteGolem(Archer, Miner):
    # the stalactite caves' mini boss (stalactite_golem.json > golem): `orbit.rocks` stones turn around it; when it sees
    # a player it throws them one by one (lifting one over its hand first, `throw.draw_time`), with the archer's aim
    # and its clear-shot check (`throw` is its `bow`); with none left it stops, shakes and pulls new ones up from the
    # ground one by one (`reload`), and only then throws again. With no way to walk to the player it digs one like
    # the zombie miner (`mine`, the same path search), but each block it wants out of the way gets one of its rocks
    def __init__(self, definition, x, y, world=None):
        Walker.__init__(self, definition, x, y, world=world)
        self.setup_dig()
        self.dig_draw = None                            # seconds left lifting a rock to throw at self.dig
        g = definition.golem
        self.rock_image = art.image(g['orbit']['image'])
        self.total = g['orbit']['rocks']
        self.rocks = self.total
        self.orbit_phase = random.uniform(0, math.tau)
        self.spin = 0.0
        self.shot_timer = random.uniform(*g['throw']['cooldown'])
        self.draw_timer = None
        self.warn_next = 0.0                            # seconds to the next dust puff of the warning
        self.aim = math.radians(g['throw']['idle_angle'])
        self.sight_left = 0.0
        self.clear, self.clear_left = True, 0.0
        self.reload, self.reload_next = None, 0.0       # reload: seconds into it; the next rock's time
        self.rising = []                                # rocks coming up from the ground: [age, start x, start y]
        self.base_ox = self.image_offset_x
        self.shake_left = 0.0
        self.scattered = False

    def spec(self):
        return self.definition.golem['throw']

    def sees(self, player):
        return Chaser.sees(self, player)     # it digs like a miner, but it has to see you first (a miner hears)

    def lift_progress(self):
        # how far into lifting a rock it is (0..1), at a player or at a block it digs; None when it isn't
        if self.draw_timer is not None:
            return 1 - max(0.0, self.draw_timer) / self.spec()['draw_time']
        if self.dig_draw is not None:
            return 1 - max(0.0, self.dig_draw) / self.definition.mine['throw_time']
        return None

    # --- the rocks around it ---
    def rock_points(self):
        # where each stone is now (world center, spin): the ones in orbit, the one lifted to throw, the ones rising
        g = self.definition.golem
        o, t = g['orbit'], g['throw']
        cx, cy = self.center_x, self.center_y + o['offset_y']
        out = []
        k = self.lift_progress()
        held = 1 if k is not None and self.rocks > 0 else 0
        n = self.rocks - held
        for i in range(n):
            x, y = orbit_point(cx, cy, self.orbit_phase + math.tau * i / max(1, n), o['radius'], o['squash'])
            out.append((round(x), round(y), self.spin))
        if held:
            # at a player it raises the rock over its head (the warning), at a block it just holds it out
            aiming = self.draw_timer is not None
            hx, hy = t['warn']['lift_offset'] if aiming else t['hand_offset']
            sx, sy = orbit_point(cx, cy, self.orbit_phase, o['radius'], o['squash'])
            x = sx + (self.center_x + hx * self.facing - sx) * min(1.0, k * 2)
            y = sy + (self.center_y + hy - sy) * min(1.0, k * 2)
            lo, hi = t['warn']['rock_shake']
            jitter = round(lo + (hi - lo) * k) if aiming else t['shake'] if k > 0.5 else 0
            out.append((round(x + random.uniform(-jitter, jitter)), round(y + random.uniform(-jitter, jitter)),
                        self.spin * 2))
        r = g['reload']
        for age, sx, sy in self.rising:
            k = min(1.0, age / r['rise_time'])
            x, y = orbit_point(cx, cy, self.orbit_phase, o['radius'], o['squash'])     # up into the ring
            out.append((round(sx + (x - sx) * k), round(sy + (y - sy) * k - math.sin(k * math.pi) * r['rise_arc']),
                        self.spin))
        return out

    def draw_hires(self):
        super().draw_hires()
        if self.dying is not None or self.destroyed or not self.visible:
            return
        # as big as the stone it throws (the size of a rock a player throws)
        scale = content.entities[self.spec()['arrow']].size[0] / self.rock_image.get_width()
        for x, y, a in self.rock_points():
            art.blit_rotated(self.scene, self.rock_image, scale, x, y, a)

    def orbit_state(self):
        # for the LAN proxies: each stone's offset from the golem's center and its spin
        return [[x - round(self.center_x), y - round(self.center_y), round(a)] for x, y, a in self.rock_points()]

    # --- throwing ---
    def update_shoot(self, dt):
        g = self.definition.golem
        o = g['orbit']
        self.orbit_phase = (self.orbit_phase + math.radians(o['speed']) * dt) % math.tau
        self.spin = (self.spin + o['spin'] * dt) % 360
        self.update_rising(dt)
        if self.reload is not None:
            self.draw_timer = None
            self.update_reload(dt)
            return
        if self.rocks <= 0:
            self.start_reload()
            return
        if self.windup is not None:
            self.draw_timer = None      # winding up a punch (or just woken up): no throwing meanwhile
            foe = self.foe()
            if foe is not None and not foe.dead:
                self.face(1 if foe.center_x >= self.center_x else -1)
            return
        before = self.draw_timer
        super().update_shoot(dt)
        if before is None and self.draw_timer is not None:
            self.loud('windup', self.center_x, self.center_y)
            self.warn_next = 0.0
        if self.draw_timer is not None:
            self.update_warn(dt)

    def update_warn(self, dt):
        # the warning before each throw at a player, long enough to get ready to dodge it or knock it back: it
        # shakes and flashes like the other enemies' telegraph, and the rock over its head shakes harder and drops dust
        tele, warn = self.telegraph, self.spec()['warn']
        self.image_offset_x = self.base_ox + random.choice((-1, 1)) * tele['shake']
        if self.tint is None and math.sin(self.draw_timer * tele['pulse']) > 0:
            self.tint = tuple(tele['color'])
        self.warn_next -= dt
        if self.warn_next <= 0:
            self.warn_next = warn['interval']
            hx, hy = warn['lift_offset']
            self.puff(warn['particles'], self.center_x + hx * self.facing, self.center_y + hy,
                      color=content.entities[self.spec()['arrow']].get('particle_color'))

    def arrow_gravity(self):
        return self.scene.space.gravity[1] * content.entities[self.spec()['arrow']].gravity_scale

    def shoot(self):
        t = self.spec()
        hx, hy = t['hand_offset']
        x, y = self.center_x + hx * self.facing, self.center_y + hy
        if self.world.is_solid(*self.world.to_tile(x, y)):
            x, y = self.center_x, self.center_y     # against a wall: from its body, not from inside the rock
        angle = self.aim + math.radians(random.uniform(-t['spread'], t['spread']))
        velocity = (math.cos(angle) * t['speed'] * self.facing, -math.sin(angle) * t['speed'])
        d = content.entities[t['arrow']]
        w, h = d.size
        self.scene.add(content.entities.create(t['arrow'], x - w / 2, y - h / 2, world=self.world, velocity=velocity,
                                               owner=self))
        self.rocks -= 1
        self.loud('throw', x, y)
        self.puff(t.get('particles'), x, y, count=t.get('particle_count', 1))
        if t.get('camera_shake'):
            fx.world_shake(self.scene, self.center_x, self.center_y, t['camera_shake'])

    # --- punching: up close it winds up (the combat telegraph, ai.telegraph) and hits hard (golem.punch) ---
    def can_lunge(self, player, distance):
        p = self.definition.golem['punch']
        return (distance <= p['range'] and abs(player.center_y - self.center_y) <= p['height'] * config.TILE
                and self.reload is None and self.draw_timer is None and self.dig_draw is None)

    def on_lunge(self):
        p, scene = self.definition.golem['punch'], self.scene
        reach = p.get('reach', p['range']) * config.TILE
        targets = scene.all_combat_targets() if hasattr(scene, 'all_combat_targets') else [scene.player]
        if not any(math.hypot(o.center_x - self.center_x, o.center_y - self.center_y) <= reach * 2
                   for o in targets if o is not None and not o.dead):
            return      # the delay after waking up ran out with nobody near: no punch at the air
        for o in targets:
            if o is None or o.dead or o.destroyed:
                continue
            dx, dy = o.center_x - self.center_x, o.center_y - self.center_y
            if math.hypot(dx, dy) > reach or abs(dy) > p['height'] * config.TILE:
                continue
            if abs(dx) > config.TILE / 2 and (dx > 0) != (self.facing > 0):
                continue        # behind it
            o.damage(p['damage'], self.center_x, p['knockback'], attacker=self)
        x = self.center_x + self.facing * self.width / 2
        self.puff(p.get('particles'), x, self.center_y, count=p.get('particle_count', 1))
        self.loud('punch', x, self.center_y)
        if p.get('camera_shake'):
            fx.world_shake(scene, self.center_x, self.center_y, p['camera_shake'])

    # --- reloading ---
    def start_reload(self):
        self.reload, self.reload_next = 0.0, self.definition.golem['reload']['delay']
        self.loud('reload_start', self.center_x, self.center_y)

    def ground_point(self):
        return self.center_x + random.uniform(-6, 6), self.y + self.height

    def update_reload(self, dt):
        r = self.definition.golem['reload']
        self.reload += dt
        # it shakes in place while it pulls the stones up
        self.shake_left -= dt
        if self.shake_left <= 0:
            self.shake_left = r['shake_interval']
            self.image_offset_x = self.base_ox + random.choice((-1, 1)) * r['shake']
            gx, gy = self.ground_point()
            self.puff(r['dust'], gx, gy, count=1, color=self.ground_color())
        if self.rocks + len(self.rising) < self.total and self.reload >= self.reload_next:
            self.reload_next = self.reload + r['per_rock']
            gx, gy = self.ground_point()
            self.rising.append([0.0, gx, gy])
            self.puff(r['burst'], gx, gy, count=r['burst_count'], color=self.ground_color())
            self.loud('reload', gx, gy)
        if self.rocks >= self.total and not self.rising:
            self.reload = None
            self.image_offset_x = self.base_ox
            self.shot_timer = random.uniform(*self.spec()['cooldown'])
            self.loud('reload_done', self.center_x, self.center_y)

    def update_rising(self, dt):
        r = self.definition.golem['reload']
        for rock in list(self.rising):
            rock[0] += dt
            if rock[0] >= r['rise_time']:
                self.rising.remove(rock)
                self.rocks = min(self.total, self.rocks + 1)

    def ground_color(self):
        world = self.world
        tx, ty = world.to_tile(self.center_x, self.y + self.height + 2)
        block = world.block_at(tx, ty)
        return block.get('particle_color') if block is not None else None

    # --- digging: a rock at each block in its way ---
    def update_dig(self, dt):
        mine = self.definition.mine
        player = self.foe()
        self.tunnel = player if self.digs and self.path is None else None
        if self.tunnel is None:
            self.stair_dir = None
        target = None
        if self.digs and self.on_ground and not getattr(self, 'avoiding', False):
            target = self.dig_target(player)
        if target is not None and self.spared(target):
            target = None
        if target != self.dig:
            self.dig, self.dig_draw = target, None
        # no rocks to spare while it reloads, or while it's about to throw one at a player
        if target is None or self.reload is not None or self.rocks <= 0 or self.draw_timer is not None:
            self.dig_draw = None
            return
        cx = self.cell()[0]
        self.face(1 if target[0] > cx else -1 if target[0] < cx else self.facing)
        if self.dig_draw is None:
            self.dig_draw = mine['throw_time']
            self.loud('windup', self.center_x, self.center_y)
            return
        self.dig_draw -= dt
        if self.dig_draw <= 0:
            self.dig_draw = None
            self.throw_at(target)

    def throw_at(self, tile):
        t = self.spec()
        hx, hy = t['hand_offset']
        x, y = self.center_x + hx * self.facing, self.center_y + hy
        tx, ty = self.world.tile_center(*tile)
        dx, dy = tx - x, ty - y
        length = math.hypot(dx, dy) or 1.0
        speed = self.definition.mine['throw_speed']
        d = content.entities[t['arrow']]
        w, h = d.size
        self.scene.add(content.entities.create(t['arrow'], x - w / 2, y - h / 2, world=self.world,
                                               velocity=(dx / length * speed, dy / length * speed), owner=self,
                                               breaker=self.rock_breaks))
        self.rocks -= 1
        self.loud('throw', x, y)

    def rock_breaks(self, tx, ty):
        # its rock breaks what it hits if it could dig it (never a player's floor or a block holding lava back)
        if not self.diggable(tx, ty) or self.spared((tx, ty)):
            return False
        if (tx, ty) == self.dig:
            self.dig, self.repath = None, 0
        return True

    # --- walking: it stands still while it pulls stones up, and jumps down at a player below it ---
    def update_walk(self, dt, player, distance):
        if self.reload is not None or self.windup is not None or self.lunge_time > 0:
            self.move(dt, 0)        # recharging, or winding up / throwing a punch
            return
        foe, drop = self.foe(), self.spec().get('drop_chase')
        if drop and foe is not None and not foe.dead and self.aware and \
                foe.y + foe.height - (self.y + self.height) > drop * config.TILE:
            # falls don't hurt it: instead of standing on the ledge throwing, it chases (and drops) like a walker
            Miner.update_walk(self, dt, player, distance)
            return
        super().update_walk(dt, player, distance)

    def update(self):
        super().update()
        if self.dying is not None and not self.scattered:
            # its stones fall apart with it
            self.scattered = True
            for x, y, _ in self.rock_points():
                self.puff(self.definition.golem['orbit']['break'], x, y, count=3)
            self.rocks, self.rising = 0, []

    def held_pose(self):
        return None        # no bow in its hand

    # --- helpers ---
    def puff(self, effect, x, y, count=1, color=None):
        # particles the LAN clients see too (only the host simulates the golem)
        if effect:
            for _ in range(count):
                fx.world_particles(self.scene, effect, x, y, color=color or self.definition.get('hit_color'))

    def loud(self, key, x, y):
        sid = (self.definition.get('sounds') or {}).get(key)
        if sid:
            fx.world_sound(self.scene, sid, x, y)
