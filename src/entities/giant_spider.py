import math, random
from src import art, audio, config, content, fx
from src.entities.chaser import TELEGRAPH
from src.entities.wall_spider import WallSpider


class GiantSpider(WallSpider):
    # the stone biome boss: walks on the arena's back wall around the player and picks one of three attacks
    # (`boss.attacks`): a web ball, a charge like the hornet's or a couple of spiders out of its back.
    # Its body doesn't collide (`sensor`): it's on the back wall, so it goes behind the platforms; `keep_inside`
    # stops it at the hall's walls and dome instead
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        self.boss = definition.boss
        self.fight = None
        self.dormant = 0.0
        self.aware = True
        self.state, self.timer, self.attack = 'move', self.boss['first_attack'], None
        self.orbit = random.uniform(0, math.tau)
        self.volley, self.shot_timer = 0, 0.0
        self.phase = 1
        # recent hits, for the counter-attack and the retreat (`boss.counter` / `boss.retreat`)
        self.clock, self.counter_hits, self.retreat_hits = 0.0, [], []
        if definition.get('outline'):
            self.set_image(art.outlined(self.image, tuple(definition.outline)))
            self.image_offset_x -= 1
            self.image_offset_y -= 1
        self.base_offset = self.image_offset_x

    @property
    def enraged(self):
        return self.health <= self.max_health * self.boss['phase2']['below']

    def sound(self, key):
        self.play_sound(self.definition.get('sounds', {}).get(key))

    def play_sound(self, sound_id):
        # the boss only lives on the host: its sounds go to the LAN clients too
        if hasattr(self.scene, 'play_sound'):
            self.scene.play_sound(sound_id, self.center_x, self.center_y)
        else:
            audio.play(sound_id, self.center_x, self.center_y)

    def damage(self, amount, source_x=None, knockback=None, ignore_invulnerability=False, crit=False, attacker=None):
        if self.state == 'enrage':
            return False
        # phase gate: in phase 1 it never drops below the phase-2 line, so the fight always shows its second phase
        gate = self.max_health * self.boss['phase2']['below']
        if self.phase == 1 and self.health > gate:
            amount = min(amount, self.health - gate)
        if amount <= 0:
            return False
        hit = super().damage(amount, source_x, knockback, ignore_invulnerability, crit, attacker=attacker)
        if hit and not self.dead:
            self.on_boss_hit()
        return hit

    def on_boss_hit(self):
        b = self.boss
        for hits, spec in ((self.counter_hits, b['counter']), (self.retreat_hits, b['retreat'])):
            hits.append(self.clock)
            hits[:] = [t for t in hits if self.clock - t <= spec['window']]
        if self.state not in b['interruptible']:
            return
        if len(self.retreat_hits) >= b['retreat']['hits']:
            self.counter_hits.clear()
            self.retreat_hits.clear()
            self.state, self.timer, self.attack = 'retreat', b['retreat']['time'], None
            self.play_sound(b['retreat'].get('sound'))
        elif len(self.counter_hits) >= b['counter']['hits']:
            self.counter_hits.clear()
            c = b['counter']
            self.state, self.timer, self.attack = 'counter', c['windup'], None
            self.play_sound(c.get('windup_sound'))

    def players(self):
        if hasattr(self.scene, 'all_players'):
            return self.scene.all_players(alive_only=True)
        player = getattr(self.scene, 'player', None)
        return [player] if player is not None and not player.dead else []

    def hit(self, player, damage, knockback):
        # a RemotePlayer has no damage(): the host tells its client
        if hasattr(player, 'damage'):
            return player.damage(damage, self.center_x, knockback, attacker=self)
        if getattr(self.scene, 'net', None) is not None and self.scene.net.is_host:
            self.scene.net.server.send(player.pid, {'t': 'hit_player', 'dmg': damage, 'eid': self.scene.net.obj_to_id.get(self),
                                                    'sx': round(self.center_x, 1), 'kb': list(knockback)})
            return True
        return False

    def away(self, player):
        # the top of the hall on the side away from the player: out of melee reach
        x0, y0, x1, y1 = self.fight.arena['interior'] if self.fight is not None else (0, 0, 0, 0)
        t = config.TILE
        far = (x1 + 1) * t if player.center_x < (x0 + x1 + 1) * t / 2 else x0 * t
        return self.inside(far, y0 * t)

    def heading(self):
        r = math.radians(self.image_rotation)
        return -math.sin(r), -math.cos(r)

    def update(self):
        dt = self.dt
        if self.dying is not None:
            self.fall(dt)
        if self.update_death(dt):
            return
        self.update_hurt(dt)
        if self.dormant > 0:
            self.dormant -= dt
            self.invulnerable = max(self.invulnerable, dt * 2)
            self.velocity = (0.0, 0.0)
            return
        player = self.scene.nearest_player(self.center_x, self.center_y) if hasattr(self.scene, 'nearest_player') \
            else getattr(self.scene, 'player', None)
        self.clock += dt
        if player is None or player.dead:
            self.steer(dt, None)
            return
        if self.phase == 1 and self.enraged:
            self.phase = 2
            if self.fight is not None:
                self.fight.enrage()
            g = self.boss['phase2']['gate']
            self.state, self.timer, self.attack = 'enrage', g['time'], None
            self.counter_hits.clear()
            self.retreat_hits.clear()
        if self.state == 'enrage':
            self.invulnerable = max(self.invulnerable, dt * 2)
        self.update_contact(dt, player)
        getattr(self, f'state_{self.state}')(dt, player)
        self.step_sounds(dt, self.state in ('move', 'recover') and math.hypot(*self.velocity) > self.motion['turn_speed'])
        if self.state == 'move':
            self.update_voice(dt)
        self.keep_inside()
        self.update_tell()

    def keep_inside(self):
        x, y = self.inside(self.center_x, self.center_y)
        if (x, y) == (self.center_x, self.center_y):
            return
        vx, vy = self.velocity
        self.x += x - self.center_x
        self.y += y - self.center_y
        self.velocity = (0.0 if x != self.center_x else vx, 0.0 if y != self.center_y else vy)

    def update_contact(self, dt, player):
        self.attack_timer -= dt
        if self.attack_timer > 0 or not self.touching(player):
            return
        b, d = self.boss, self.definition
        charging = self.state == 'charge'
        damage = b['charge']['damage'] if charging else d.damage
        knockback = b['charge']['knockback'] if charging else d.contact_knockback
        if self.hit(player, damage, knockback):
            self.attack_timer = self.ai['attack_cooldown']

    def factor(self):
        return self.boss['phase2']['cooldown'] if self.phase == 2 else 1.0

    def to(self, player):
        dx, dy = player.center_x - self.center_x, player.center_y - self.center_y
        return dx, dy, math.hypot(dx, dy) or 1.0

    def inside(self, x, y):
        # the closest point to (x, y) where the body fits inside the arena hall, under its dome
        if self.fight is None:
            return x, y
        arena = self.fight.arena
        t, m = config.TILE, self.width / 2 + self.boss['wall_margin']
        x0, y0, x1, y1 = arena['interior']
        y = min(max(y, y0 * t + m), (y1 + 1) * t - m)
        rows = range(max(y0, int((y - m) // t)), min(y1, int((y + m) // t)) + 1)
        inset = max(arena['profile'][r - y0] for r in rows)
        return min(max(x, (x0 + inset) * t + m), (x1 + 1 - inset) * t - m), y

    def state_move(self, dt, player):
        b = self.boss
        self.orbit += b['orbit_speed'] * dt
        keep = b['keep'] * config.TILE
        target = self.inside(player.center_x + math.cos(self.orbit) * keep,
                             player.center_y - abs(math.sin(self.orbit)) * keep)
        self.face(*self.steer(dt, target))
        self.timer -= dt
        if self.timer <= 0:
            self.start(self.pick())

    def pick(self):
        attacks = dict(self.boss['attacks'])
        if self.fight is not None and len(self.fight.alive_minions()) >= self.boss['summon']['max_alive']:
            attacks.pop('summon', None)
        player = self.scene.nearest_player(self.center_x, self.center_y) if hasattr(self.scene, 'nearest_player') \
            else self.scene.player
        if player is not None and self.to(player)[2] > self.boss['charge']['range'] * config.TILE:
            attacks.pop('charge', None)
        names = list(attacks)
        return random.choices(names, weights=[attacks[n] for n in names])[0]

    def start(self, attack):
        self.attack, self.state = attack, 'windup'
        self.timer = self.boss[attack]['windup'] * self.factor()
        if 'windup_sound' in self.boss[attack]:
            self.play_sound(self.boss[attack]['windup_sound'])
        else:
            self.sound('attack')

    def state_windup(self, dt, player):
        dx, dy, dist = self.to(player)
        if self.attack == 'charge':
            back = self.boss['charge']['back_speed']
            target = self.inside(self.center_x - dx / dist * back, self.center_y - dy / dist * back)
            self.steer(dt, target)
        else:
            self.steer(dt, None)
        self.face(dx, dy)
        self.timer -= dt
        if self.timer <= 0:
            getattr(self, f'do_{self.attack}')(player)

    def do_web(self, player):
        self.volley = self.boss['web']['shots'][self.phase - 1]
        self.shot_timer = 0.0
        self.state = 'shoot'

    def do_charge(self, player):
        dx, dy, dist = self.to(player)
        c = self.boss['charge']
        speed = c['speed'] * (self.boss['phase2']['charge_speed'] if self.phase == 2 else 1.0)
        self.velocity = (dx / dist * speed, dy / dist * speed)
        self.play_sound(c.get('sound'))
        # it runs a bit past where you were standing
        self.state, self.timer = 'charge', min(max(dist / speed + c['overshoot'], c['time'][0]), c['time'][1])

    def do_summon(self, player):
        s = self.boss['summon']
        hx, hy = self.heading()
        x, y = self.inside(self.center_x - hx * s['offset'], self.center_y - hy * s['offset'])
        tile = self.world.to_tile(x, y)
        for entity_id in s['entities']:
            if self.fight is None or len(self.fight.alive_minions()) >= s['max_alive']:
                break
            minion = self.scene.spawn_entity(entity_id, tile, s['delay'], s['particles'])
            minion.safe_fall = True
            self.fight.minions.append(minion)
        self.recover(s['recover'])

    def state_shoot(self, dt, player):
        self.steer(dt, None)
        dx, dy, _ = self.to(player)
        self.face(dx, dy)
        self.shot_timer -= dt
        if self.shot_timer > 0:
            return
        if self.volley <= 0:
            self.recover(self.boss['web']['recover'])
            return
        self.volley -= 1
        self.shot_timer = self.boss['web']['interval']
        self.shoot(player)

    def shoot(self, player):
        w = self.boss['web']
        d = content.entities[w['entity']]
        hx, hy = self.heading()
        x, y = self.center_x + hx * w['mouth'], self.center_y + hy * w['mouth']
        spread = w['spread'][self.phase - 1] * config.TILE
        tx = player.center_x + random.uniform(-spread, spread)
        ty = player.center_y + random.uniform(-spread, spread) * 0.5
        dist = math.hypot(tx - x, ty - y) / config.TILE
        flight = min(max(dist * w['time_per_tile'], w['flight_time'][0]), w['flight_time'][1])
        g = self.scene.space.gravity[1] * d.gravity_scale
        velocity = ((tx - x) / flight, (ty - y) / flight - 0.5 * g * flight)
        size = d.size
        self.scene.add(content.entities.create(d.id, x - size[0] / 2, y - size[1] / 2, world=self.world,
                                               velocity=velocity, fight=self.fight))
        self.play_sound(w['sound'])

    def state_charge(self, dt, player):
        self.timer -= dt
        vx, vy = self.velocity
        if math.hypot(vx, vy) > self.motion['turn_speed']:
            self.face(vx, vy)
        if self.timer <= 0 or math.hypot(vx, vy) < self.boss['charge']['stop_speed']:
            self.recover(self.boss['charge']['recover'])

    def state_enrage(self, dt, player):
        # the phase change: it can't be hurt and runs off to the top of the hall before phase 2 starts
        g = self.boss['phase2']['gate']
        self.steer(dt, self.away(player), scale=g['speed'])
        self.timer -= dt
        if self.timer <= 0:
            self.start(g['then'])

    def state_retreat(self, dt, player):
        # hit too often in a row: it climbs out of reach and attacks from there
        r = self.boss['retreat']
        target = self.away(player)
        self.steer(dt, target, scale=r['speed'])
        if math.hypot(*self.velocity) > self.motion['turn_speed']:
            self.face(*self.velocity)
        self.timer -= dt
        if self.timer <= 0 or math.hypot(target[0] - self.center_x, target[1] - self.center_y) < config.TILE:
            self.start(r['then'])

    def state_counter(self, dt, player):
        # a quick swipe after a few hits in a row: hurts and throws back everyone close
        self.steer(dt, None)
        self.timer -= dt
        if self.timer > 0:
            return
        c = self.boss['counter']
        reach = c['radius'] * config.TILE
        for p in self.players():
            if math.hypot(p.center_x - self.center_x, p.center_y - self.center_y) <= reach:
                self.hit(p, c['damage'], c['knockback'])
        self.scene.particles.play(c.get('particles'), self.center_x, self.center_y)
        fx.world_shake(self.scene, self.center_x, self.center_y, c['shake'])
        self.play_sound(c.get('sound'))
        self.recover(c['recover'])

    def recover(self, seconds):
        self.state, self.timer, self.attack = 'recover', seconds, None

    def state_recover(self, dt, player):
        self.steer(dt, None)
        self.timer -= dt
        if self.timer <= 0:
            self.state = 'move'
            self.timer = random.uniform(*self.boss['cooldown']) * self.factor()

    def update_tell(self):
        # shakes and flashes while winding up an attack, like the other enemies' telegraph
        if self.state not in ('windup', 'counter', 'enrage'):
            self.image_offset_x = self.base_offset
            return
        tele = TELEGRAPH
        self.image_offset_x = self.base_offset + random.choice((-1, 1)) * tele['shake']
        if self.tint is None and math.sin(self.timer * tele['pulse']) > 0:
            self.tint = tuple(tele['color'])
