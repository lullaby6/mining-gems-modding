import math
from src import audio, config, fx


def on_effect_land(effect, player, height):
    # bounces back up from a fall of `bounce.min_height` blocks or more, keeping `restitution` of the height;
    # sneaking lands normally (the fall damage is off with grants: no_fall_damage)
    b = effect.bounce
    if height < b['min_height'] or player.sneaking or player.liquid is not None or player.controls is None:
        return
    rise = min(height * b['restitution'], b['max_height']) * config.TILE
    player.velocity = (player.velocity[0], -math.sqrt(2 * player.gravity * rise))
    player.squash = list(b['squash'])
    emitter = getattr(player.scene, 'particles', None)
    x, y, w, h = player.outer_rect
    if emitter is not None and b.get('particles'):
        emitter.play(b['particles'], x + w / 2, y + h - 1, color=effect.color)
    if b.get('sound'):
        audio.play(b['sound'], player.center_x, player.center_y)
    if b.get('shake'):
        fx.shake(player.game.camera, **b['shake'])
