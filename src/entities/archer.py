import math, random
from src import audio, config, content
from src.entities.player import draw_held, held_image
from src.entities.walker import Walker


def launch_angle(dx, dy, speed, gravity):
    rise = -dy
    v2 = speed * speed
    disc = v2 * v2 - gravity * (gravity * dx * dx + 2 * rise * v2)
    if disc < 0 or dx == 0:
        return math.radians(45)
    return math.atan2(v2 - math.sqrt(disc), gravity * abs(dx))


class Archer(Walker):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        bow = definition.bow
        self.bow_image = held_image(content.items[bow['item']], bow['scale'])
        self.shot_timer = random.uniform(*bow['cooldown'])
        self.draw_timer = None
        self.aim = math.radians(bow['idle_angle'])

    def can_lunge(self, player, distance):
        return False

    def update(self):
        super().update()
        if self.dying is None and not self.destroyed:
            self.update_shoot(self.dt)

    def in_range(self, player):
        bow = self.definition.bow
        distance = math.hypot(player.center_x - self.center_x, player.center_y - self.center_y) / config.TILE
        return distance <= bow['range'] and self.sees(player), distance

    def arrow_gravity(self):
        arrow = content.entities[self.definition.bow['arrow']]
        return self.scene.space.gravity[1] * arrow.gravity_scale

    def update_shoot(self, dt):
        bow = self.definition.bow
        scene = self.scene
        player = (scene.nearest_target(self.center_x, self.center_y) if hasattr(scene, 'nearest_target')
                  else getattr(scene, 'player', None))
        self.shot_timer -= dt
        if player is None or player.dead or not self.aware or getattr(self, 'stunned', 0.0) > 0:
            self.draw_timer = None
            return
        visible, _ = self.in_range(player)
        dx, dy = player.center_x - self.center_x, player.center_y - self.center_y
        if visible:
            self.face(1 if dx >= 0 else -1)
            self.aim = launch_angle(dx, dy, bow['speed'], self.arrow_gravity())
        if self.draw_timer is not None:
            self.draw_timer -= dt
            if not visible:
                self.draw_timer = None
            elif self.draw_timer <= 0:
                self.draw_timer = None
                self.shot_timer = random.uniform(*bow['cooldown'])
                self.shoot()
        elif visible and self.shot_timer <= 0:
            self.draw_timer = bow['draw_time']
            self.sound('attack')

    def shoot(self):
        bow = self.definition.bow
        angle = self.aim + math.radians(random.uniform(-bow['spread'], bow['spread']))
        hx, hy = bow['hand_offset']
        x, y = self.center_x + hx * self.facing, self.center_y + hy
        velocity = (math.cos(angle) * bow['speed'] * self.facing, -math.sin(angle) * bow['speed'])
        arrow = content.entities.create(bow['arrow'], x, y, world=self.world, velocity=velocity, owner=self)
        self.scene.add(arrow)
        audio.play(bow['sound'], x, y)

    def update_walk(self, dt, player, distance):
        bow = self.definition.bow
        scene = self.scene
        target = (scene.nearest_target(self.center_x, self.center_y) if hasattr(scene, 'nearest_target')
                  else getattr(scene, 'player', None))
        if target is not None and not target.dead and self.aware and getattr(self, 'stunned', 0.0) <= 0:
            visible, dist = self.in_range(target)
            if visible:
                away = -1 if target.center_x >= self.center_x else 1
                retreat = dist < bow['keep_distance'] and self.draw_timer is None and self.on_ground
                self.move(dt, away if retreat and not self.touching_wall(away) else 0)
                return
        super().update_walk(dt, player, distance)

    def draw(self):
        if self.dying is not None or self.destroyed:
            return
        bow = self.definition.bow
        angle = bow['image_angle'] - math.degrees(self.aim)
        game = self.game
        draw_held(game.screen, self.bow_image, self, bow['hand_offset'], angle, game._ox, game._oy)
