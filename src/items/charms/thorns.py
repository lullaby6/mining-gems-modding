import math
from src import audio, config, fx


def on_charm_damaged(item, player, amount):
    retaliate(player, amount, item.charm['thorns'])


def retaliate(player, amount, th):
    # hurts the enemies around `player` after it took damage (the thorns charm and the thorns potion):
    # th = {radius, damage, knockback, particles, sound, shake}
    if amount <= 0 or player.scene is None:
        return
    r = th['radius'] * config.TILE
    dmg, kb = th['damage'], th['knockback']
    cx, cy = player.center_x, player.center_y
    if getattr(player.scene, 'particles', None) is not None and th.get('particles'):
        player.scene.particles.play(th['particles'], cx, cy)
    hit = False
    for o in player.scene.spatial('enemy').near(cx, cy, r):
        if o.destroyed or getattr(o, 'dead', False):
            continue
        rx, ry, rw, rh = o.outer_rect
        nx, ny = min(max(cx, rx), rx + rw), min(max(cy, ry), ry + rh)
        if math.hypot(nx - cx, ny - cy) > r:
            continue
        if player.scene.is_net_client():
            if hasattr(o, 'net_id'):
                player.scene.net_send({'t': 'attack', 'eid': o.net_id, 'dmg': dmg, 'crit': False,
                                       'sx': round(cx, 1), 'kb': kb})
                hit = True
        elif o.damage(dmg, cx, kb, attacker=player):
            hit = True
    if hit:
        if th.get('sound'):
            audio.play(th['sound'], cx, cy)
        if th.get('shake'):
            fx.shake(player.game.camera, **th['shake'])
