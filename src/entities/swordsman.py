import math
from src import content
from src.entities import melee
from src.entities.player import draw_held, held_image
from src.entities.walker import Walker


class Swordsman(Walker):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        w = definition.weapon
        self.weapon = content.items[w['item']]
        self.weapon_image = held_image(self.weapon, w['scale'])
        self.swing_anim = 0.0
        self.swing_angle = 0.0

    def update(self):
        super().update()
        self.swing_anim = max(0.0, self.swing_anim - self.dt)

    def on_lunge(self):
        scene = self.scene
        targets = scene.all_combat_targets() if hasattr(scene, 'all_combat_targets') else (
            [scene.player] if getattr(scene, 'player', None) is not None else [])
        player = (scene.nearest_target(self.center_x, self.center_y) if hasattr(scene, 'nearest_target')
                  else getattr(scene, 'player', None))
        if player is None or player.dead or self.dying is not None:
            return
        self.face(1 if player.center_x >= self.center_x else -1)
        self.swing_angle = math.atan2(player.center_y - self.center_y, player.center_x - self.center_x)
        self.swing_anim = self.weapon.swing_time
        melee.swing(self, self.weapon, self.swing_angle, targets, damage=self.definition.damage)

    def draw(self):
        if self.dying is not None or self.destroyed:
            return
        w = self.definition.weapon
        angle = w['idle_angle']
        if self.swing_anim > 0:
            progress = 1 - self.swing_anim / self.weapon.swing_time
            angle = w['swing']['from'] + w['swing']['range'] * math.sin(progress * math.pi)
        game = self.game
        draw_held(game.screen, self.weapon_image, self, w['hand_offset'], angle, game._ox, game._oy)

    def debug_draw(self, screen, ox, oy):
        super().debug_draw(screen, ox, oy)
        active = self.swing_anim > 0
        angle = self.swing_angle if active else (0.0 if self.facing > 0 else math.pi)
        melee.draw_cone(screen, self.center_x, self.center_y, angle, self.weapon, ox, oy, active)
