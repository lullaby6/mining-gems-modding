from engine import move_towards
from src.entities.walker import Walker


class Crab(Walker):
    """Backs off a little while it winds up, then hops forward to pinch."""

    def toward(self, player):
        return 1 if player.center_x >= self.center_x else -1

    def on_lunge(self):
        player = getattr(self.scene, 'player', None)
        if player is None:
            return
        c, direction = self.ai['charge'], self.toward(player)
        self.face(direction)
        self.velocity = (direction * c['speed'], -c['hop'])
        self.stun(c['time'])  # no steering in the air: the leap keeps its momentum

    def update_walk(self, dt, player, distance):
        if self.windup is None or player is None or getattr(self, 'stunned', 0.0) > 0:
            super().update_walk(dt, player, distance)
            return
        direction = self.toward(player)
        self.move(dt, 0)
        self.face(direction)
        vx, vy = self.velocity
        back = 0 if self.touching_wall(-direction) or self.over_gap(-direction) else -direction
        self.velocity = (move_towards(vx, back * self.ai['charge']['back_speed'], self.ground_accel * dt), vy)
