import math
from src import audio, config, fx


def on_charm_damaged(item, player, amount):
    if amount <= 0 or player.scene is None:
        return
    th = item.charm['thorns']
    r = th['radius'] * config.TILE
    dmg, kb = th['damage'], th['knockback']
    cx, cy = player.center_x, player.center_y
    if getattr(player.scene, 'particles', None) is not None and th.get('particles'):
        player.scene.particles.play(th['particles'], cx, cy)
    hit = False
    for o in list(player.scene.game_objects.values()):
        if 'enemy' not in o.tags or o.destroyed or getattr(o, 'dead', False):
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
