import math
from src import content
from src.entities import melee
from src.entities.walker import Walker


class Swordsman(Walker):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        w = definition.weapon
        self.weapon = content.items[w['item']]
        self.swing_anim = 0.0
        self.swing_angle = 0.0

    def update(self):
        super().update()
        self.swing_anim = max(0.0, self.swing_anim - self.dt)

    def on_lunge(self):
        scene = self.scene
        targets = scene.all_combat_targets() if hasattr(scene, 'all_combat_targets') else (
            [scene.player] if getattr(scene, 'player', None) is not None else [])
        player = self.foe()
        if player is None or player.dead or self.dying is not None:
            return
        self.face(1 if player.center_x >= self.center_x else -1)
        self.swing_angle = math.atan2(player.center_y - self.center_y, player.center_x - self.center_x)
        self.swing_anim = self.weapon.swing_time
        melee.swing(self, self.weapon, self.swing_angle, targets, damage=self.definition.damage)

    def held_pose(self):
        w = self.definition.weapon
        angle = w['idle_angle']
        if self.swing_anim > 0:
            progress = 1 - self.swing_anim / self.weapon.swing_time
            angle = w['swing']['from'] + w['swing']['range'] * math.sin(progress * math.pi)
        return w['item'], w['scale'], w['hand_offset'], angle

    def draw(self):
        if self.dying is None and not self.destroyed:
            self.queue_held()

    def debug_draw(self, screen, ox, oy):
        super().debug_draw(screen, ox, oy)
        active = self.swing_anim > 0
        angle = self.swing_angle if active else (0.0 if self.facing > 0 else math.pi)
        melee.draw_cone(screen, self.center_x, self.center_y, angle, self.weapon, ox, oy, active)
