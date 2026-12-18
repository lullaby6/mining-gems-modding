import math, random
import pygame
from engine import Sprite
from src import audio, config


def ball(d):
    r = d.radius
    surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
    pygame.draw.circle(surf, tuple(d.outline), (r, r), r)
    pygame.draw.circle(surf, tuple(d.color), (r, r), r - 1)
    return surf


class WebShot(Sprite):
    # the giant spider's web ball: flies in an arc and leaves cobwebs where it hits (a wall, the floor or you)
    saveable = False

    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), fight=None):
        d = definition
        w, h = d.size
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=ball(d), tags=list(dict.fromkeys(['projectile', *d.tags])))
        self.definition, self.world, self.fight = d, world, fight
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
        targets = (self.scene.all_combat_targets() if hasattr(self.scene, 'all_combat_targets')
                   else ([self.scene.player] if getattr(self.scene, 'player', None) is not None else []))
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
        if player is not None and hit['damage'] > 0:
            player.damage(hit['damage'], cx)
        if self.fight is not None:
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
