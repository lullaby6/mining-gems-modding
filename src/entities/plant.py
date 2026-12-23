import math, random
from src import audio, config, content, fx
from src.entities.entity import Entity
from src.entities.living import Living

# image rotation for each mount (where the block it grows on is): the image is drawn upright, base at the bottom
ROTATION = {(0, 1): 0, (0, -1): 180, (1, 0): 90, (-1, 0): -90}


class Plant(Living, Entity):
    # a creature rooted to a block (lush caves: carnivorous plant, poison blossom). It never moves: it grows from
    # the first solid side of `plant.mounts`, base toward that block, and its animation is a pose (squash and
    # stretch from the base, a lean, a shake): image scale, offset and rotation, sent to the LAN clients (`pose`)
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        d = definition
        self.setup_health(d)
        self.plant = d.plant
        self.facing, self.spin = 1, 0
        self.light = d.get('light')
        self.mount, self.home = None, (x, y)
        self.clock = random.uniform(0, 10)
        self.state, self.state_time = 'idle', 0.0
        self.cooldown = random.uniform(*self.plant['first_cooldown'])
        self.target, self.windup = None, None
        self.stretch, self.widen, self.lean, self.shake = 1.0, 1.0, 0.0, 0.0
        self.pose = None

    def on_knockback(self, seconds):
        pass

    def attach(self):
        # the first solid side of `mounts`, and flush against it (centered on the tile along it)
        world, t = self.world, config.TILE
        tx, ty = world.to_tile(self.center_x, self.center_y)
        mount = next(((mx, my) for mx, my in self.plant['mounts'] if world.is_solid(tx + mx, ty + my)), None)
        if mount is None:
            return False
        self.mount = mx, my = mount
        w, h = self.width, self.height
        x, y = tx * t + (t - w) / 2, ty * t + (t - h) / 2
        if mx:
            x = (tx + 1) * t - w if mx > 0 else tx * t
        if my:
            y = (ty + 1) * t - h if my > 0 else ty * t
        self.home = (x, y)
        return True

    def update(self):
        dt = self.dt
        if self.mount is None and not self.attach():
            self.destroy()      # nothing to grow on
            return
        self.x, self.y = self.home
        self.velocity = (0.0, 0.0)
        if self.dying is not None:
            self.update_death(dt)
            if not self.destroyed:
                self.wilt()
            return
        mx, my = self.mount
        if not self.world.is_solid(*self.world.to_tile(self.center_x + mx * self.width, self.center_y + my * self.height)):
            self.damage(self.health, ignore_invulnerability=True)       # the block it grew on is gone
            return
        self.update_hurt(dt)
        self.clock += dt
        self.cooldown -= dt
        self.state_time += dt
        self.act(dt)
        self.update_pose()

    def act(self, dt):
        pass

    def wilt(self):
        # dying: it droops toward its block while it fades (`plant.wilt`), keeping the mount rotation that
        # Living.update_death would reset (a ceiling or wall plant flipped upright for a frame)
        w = self.plant.get('wilt', {'stretch': 0.5, 'widen': 0.15})
        k = min(1.0, self.dying / self.definition.death_animation['duration'])
        self.stretch, self.widen, self.shake = 1 - w['stretch'] * k, 1 + w['widen'] * k, 0.0
        self.update_pose()

    def look(self):
        # `plant.look` (tiles): it turns to whoever is closest within that distance, even before it attacks
        reach = self.plant.get('look')
        near = self.targets(reach) if reach else None
        if near:
            self.face(near[0])

    def set_state(self, state):
        self.state, self.state_time = state, 0.0

    def targets(self, reach):
        # who it can go for: players and hired miners in reach (tiles) with nothing solid in between
        scene, t = self.scene, config.TILE
        found = (scene.all_combat_targets() if hasattr(scene, 'all_combat_targets')
                 else [scene.player] if getattr(scene, 'player', None) is not None else [])
        out = []
        for o in found:
            if o.dead or o.destroyed:
                continue
            dist = math.hypot(o.center_x - self.center_x, o.center_y - self.center_y)
            if dist <= reach * t and self.world.raycast(self.center_x, self.center_y, o.center_x, o.center_y) is None \
                    and self.may_target(o, 'shoot'):     # never from off the player's screen
                out.append((dist, o))
        return [o for _, o in sorted(out, key=lambda e: e[0])]

    def face(self, target):
        # the side it leans to: along the surface it grew on
        mx, my = self.mount
        along = (target.center_x - self.center_x) if my else (target.center_y - self.center_y)
        if abs(along) > 1:
            self.facing = 1 if along > 0 else -1

    def tip(self, out=0.5):
        # the point `out` of its height away from the base (where a shot leaves)
        mx, my = self.mount
        return (self.center_x - mx * self.width * out, self.center_y - my * self.height * out)

    def idle_pose(self):
        idle = self.plant['idle']
        s = math.sin(self.clock * idle['speed'] * math.tau)
        return 1 + idle['stretch'] * s, 1 - idle['stretch'] * s * 0.5, idle['lean'] * math.sin(self.clock * idle['speed'] * math.pi)

    def update_pose(self):
        mx, my = self.mount
        iw, ih = self.image_width, self.image_height
        sy, sx = max(0.2, self.stretch), max(0.2, self.widen)
        shake = random.uniform(-self.shake, self.shake) if self.shake else 0.0
        # the image's base stays on the block: its center sits half its (stretched) height away from that side
        cx = self.center_x + mx * (self.width / 2 - ih * sy / 2) + (shake if my else 0)
        cy = self.center_y + my * (self.height / 2 - ih * sy / 2) + (shake if mx else 0)
        self.image_scale_x, self.image_scale_y = sx, sy
        self.image_offset_x, self.image_offset_y = cx - self.x - iw / 2, cy - self.y - ih / 2
        # leaning toward `facing` along the surface: clockwise on the floor, the other way on the ceiling and walls
        turn = 1 if my > 0 else -1 if my < 0 else -mx
        self.image_rotation = ROTATION[self.mount] - self.lean * self.facing * turn
        # `plant.flip`: the image (drawn facing right) is mirrored to face `facing`
        self.flip_x = bool(self.plant.get('flip')) and self.facing < 0
        self.pose = [round(sx, 3), round(sy, 3), round(self.image_offset_x, 1), round(self.image_offset_y, 1),
                     round(self.image_rotation, 1), self.flip_x]

    def ease(self, value, goal, rate, dt):
        return goal + (value - goal) * math.exp(-rate * dt)


class CarnivorousPlant(Plant):
    # rooted in the floor: when someone comes close it rears back (windup, shaking) and snaps forward, biting
    # whoever is still in reach; then it chews for a moment (`plant.bite`)
    def act(self, dt):
        b, rate = self.plant['bite'], self.plant['pose_rate']
        if self.state == 'idle':
            stretch, widen, lean = self.idle_pose()
            self.shake = 0.0
            self.look()
            near = self.targets(b['notice'])
            if near:
                self.face(near[0])
                lean += b['notice_lean']
            if near and self.cooldown <= 0 and self.targets(b['range']):
                self.target = near[0]
                self.windup = b['windup']
                self.set_state('windup')
                self.sound('attack')
        elif self.state == 'windup':
            if self.target is not None and not self.target.destroyed:
                self.face(self.target)
            k = min(1.0, self.state_time / b['windup'])
            stretch, widen, lean = 1 + b['rear'][0] * k, 1 - b['rear'][1] * k, -b['rear_lean'] * k
            self.shake = b['shake'] * k
            self.windup = max(0.0, b['windup'] - self.state_time)
            if self.state_time >= b['windup']:
                self.windup = None
                self.bite()
                self.set_state('bite')
        elif self.state == 'bite':
            stretch, widen, lean = b['snap'][0], b['snap'][1], b['snap_lean']
            self.shake = 0.0
            if self.state_time >= b['time']:
                self.set_state('chew')
        else:
            chew = b['chew']
            s = math.sin(self.state_time * chew['speed'] * math.tau)
            stretch, widen, lean = 1 - chew['squash'] * abs(s), 1 + chew['squash'] * abs(s), b['snap_lean'] * 0.4
            if self.state_time >= chew['time']:
                self.cooldown = b['cooldown']
                self.set_state('idle')
        if self.state in ('bite', 'chew'):
            self.stretch, self.widen, self.lean = stretch, widen, lean
        else:
            self.stretch = self.ease(self.stretch, stretch, rate, dt)
            self.widen = self.ease(self.widen, widen, rate, dt)
            self.lean = self.ease(self.lean, lean, rate, dt)

    def bite(self):
        b, d = self.plant['bite'], self.definition
        x, y = self.tip(0.3)
        fx.world_particles(self.scene, b['particles'], x, y)
        fx.world_sound(self.scene, b['sound'], x, y)
        for o in self.targets(b['range']):
            o.damage(d.damage, self.center_x, tuple(b['knockback']), attacker=self)


class PoisonBlossom(Plant):
    # on a cave wall or ceiling: when it sees someone it shrinks (windup), stretches out and spits a poison shot
    # straight at them, with a green burst (`plant.shoot`)
    def act(self, dt):
        s, rate = self.plant['shoot'], self.plant['pose_rate']
        if self.state == 'idle':
            stretch, widen, lean = self.idle_pose()
            self.shake = 0.0
            near = self.targets(s['range'])
            if near:
                self.face(near[0])
            if near and self.cooldown <= 0:
                self.target = near[0]
                self.windup = s['windup']
                self.set_state('windup')
                self.sound('attack')
        elif self.state == 'windup':
            k = min(1.0, self.state_time / s['windup'])
            stretch, widen, lean = 1 - s['shrink'][0] * k, 1 - s['shrink'][1] * k, 0.0
            self.shake = s['shake'] * k
            self.windup = max(0.0, s['windup'] - self.state_time)
            if self.state_time >= s['windup']:
                self.windup = None
                self.set_state('stretch')
        elif self.state == 'stretch':
            stretch, widen, lean = s['stretch'][0], s['stretch'][1], 0.0
            self.shake = 0.0
            if self.state_time >= s['stretch_time']:
                self.fire()
                self.set_state('recover')
        else:
            stretch, widen, lean = self.idle_pose()
            if self.state_time >= s['recover']:
                self.cooldown = random.uniform(*s['cooldown'])
                self.set_state('idle')
        fast = self.state in ('stretch',)
        self.stretch = self.ease(self.stretch, stretch, rate * (3 if fast else 1), dt)
        self.widen = self.ease(self.widen, widen, rate * (3 if fast else 1), dt)
        self.lean = self.ease(self.lean, lean, rate, dt)

    def fire(self):
        s = self.plant['shoot']
        x, y = self.tip(0.5)
        target = self.target
        self.target = None
        if target is None or target.destroyed or target.dead:
            near = self.targets(s['range'])
            if not near:
                return
            target = near[0]
        dx, dy = target.center_x - x, target.center_y - y
        dist = math.hypot(dx, dy) or 1.0
        d = content.entities[s['entity']]
        w, h = d.size
        shot = content.entities.create(s['entity'], x - w / 2, y - h / 2, world=self.world,
                                       velocity=(dx / dist * s['speed'], dy / dist * s['speed']), owner=self)
        self.scene.add(shot)
        fx.world_particles(self.scene, s['particles'], x, y)
        fx.world_sound(self.scene, s['sound'], x, y)
