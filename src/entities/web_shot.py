import math, random
from engine import Sprite, gfx
from src import audio, config, effects, hooks
from src.entities import melee


def ball(d):
    r = d.radius
    surf = gfx.new((r * 2, r * 2))
    gfx.circle(surf, tuple(d.outline), (r, r), r)
    gfx.circle(surf, tuple(d.color), (r, r), r - 1)
    return surf


class WebShot(Sprite):
    # a ball someone spits: the giant spider's web ball (flies in an arc and leaves cobwebs where it hits, with a
    # boss fight) or the poison blossom's shot (straight, `gravity_scale` 0). On a hit: `hit.damage` and
    # `hit.effect` (a potion effect, effects.inflict). `hit_tags`: the creatures it can also hit besides the
    # players and their miners (not its owner). With the `deflectable` tag a swing knocks it back
    # (combat.projectile_parry): then it's the attacker's and only hits creatures, for `hit.parried_damage`
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), fight=None, owner=None):
        d = definition
        w, h = d.size
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=ball(d), tags=list(dict.fromkeys(['projectile', *d.tags])))
        self.definition, self.world, self.fight, self.owner = d, world, fight, owner
        self.parried = False
        self.vx, self.vy = velocity
        self.age, self.trail = 0.0, 0.0
        self.light = dict(d.light) if d.get('light') else None

    def update(self):
        d, dt = self.definition, self.dt
        self.age += dt
        if self.age >= d.life:
            self.destroy()
            return
        self.vy = min(d.max_fall, self.vy + self.scene.space.gravity[1] * d.gravity_scale * dt)
        self.trail -= dt
        if self.trail <= 0:
            self.trail = d.trail['interval']
            self.scene.particles.play(d.trail['particles'], self.center_x, self.center_y)
        targets = self.targets()
        steps = max(1, math.ceil(math.hypot(self.vx, self.vy) * dt / (config.TILE / 4)))
        for _ in range(steps):
            nx, ny = self.x + self.vx * dt / steps, self.y + self.vy * dt / steps
            if self.world.is_solid(*self.world.to_tile(nx + self.width / 2, ny + self.height / 2)):
                self.hit(None)
                return
            self.x, self.y = nx, ny
            for target in targets:
                if not target.dead and not target.destroyed and self.touches(target):
                    self.hit(target)
                    return

    def targets(self):
        scene = self.scene
        out = [] if self.parried else (scene.all_combat_targets() if hasattr(scene, 'all_combat_targets')
                                       else ([scene.player] if getattr(scene, 'player', None) is not None else []))
        tags = list(self.definition.get('hit_tags', ()))
        if self.parried:
            tags = [tag for tag in dict.fromkeys(tags + ['enemy', 'boss']) if tag not in ('player', 'ally')]
        reach = max(self.width, self.height) + config.TILE
        # the lush plants don't poison each other, but a parried shot hits them too (back at whoever spat it)
        ignore = set() if self.parried else set(self.definition.get('ignore_tags', ()))
        for tag in tags:
            for o in scene.spatial(tag).near(self.center_x, self.center_y, reach):
                if o is not self.owner and o not in out and hasattr(o, 'damage') and not getattr(o, 'burrowed', False) \
                        and not (ignore & set(o.tags)):
                    out.append(o)
        return out

    def deflect(self, attacker, angle):
        # parried: flies off where the swing pointed, a bit faster, and now it's the attacker's; with
        # `parry_breaks` (the giant spider's web ball) the swing just bursts it, harmless, where it was
        scene = self.scene
        melee.parry_fx(scene, self.center_x, self.center_y)
        if getattr(scene, 'is_net_host', lambda: False)():
            scene.net.server.broadcast({'t': 'fx', 'k': 'parry', 'x': round(self.center_x, 1), 'y': round(self.center_y, 1)})
        hooks.emit('projectile_parried', attacker, self, scene)
        if self.definition.get('parry_breaks'):
            scene.particles.play(self.definition.hit['particles'], self.center_x, self.center_y)
            self.destroy()
            return True
        p = config.COMBAT['projectile_parry']
        speed = max(p['min_speed'], math.hypot(self.vx, self.vy) * p['speed'])
        self.vx, self.vy = math.cos(angle) * speed, math.sin(angle) * speed
        self.owner, self.parried, self.age = attacker, True, 0.0
        return True

    def touches(self, other):
        x, y, w, h = other.outer_rect
        return x < self.x + self.width and self.x < x + w and y < self.y + self.height and self.y < y + h

    def hit(self, player):
        d, world = self.definition, self.world
        hit = d.hit
        cx, cy = (player.center_x, player.center_y) if player is not None else (self.center_x, self.center_y)
        self.scene.particles.play(hit['particles'], cx, cy)
        if hasattr(self.scene, 'play_sound'):
            self.scene.play_sound(hit['sound'], cx, cy)
        else:
            audio.play(hit['sound'], cx, cy)
        damage = hit.get('parried_damage', hit['damage']) if self.parried else hit['damage']
        if player is not None and damage > 0:
            player.damage(damage, cx, attacker=self.owner)
        if player is not None and hit.get('effect'):
            effects.inflict(player, hit['effect'], self.scene)
        if self.fight is not None and hit.get('cells'):
            tx, ty = world.to_tile(cx, cy)
            r = hit['radius']
            cells = [(tx + dx, ty + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)]
            random.shuffle(cells)
            cells.sort(key=lambda c: abs(c[0] - tx) + abs(c[1] - ty))
            want = random.randint(*hit['cells'])
            for cell in cells:
                if want <= 0:
                    break
                if self.fight.place_web(*cell):
                    want -= 1
        self.destroy()
