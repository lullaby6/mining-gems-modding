import random
from src import config, hooks


def _on_player_kill(player, victim, scene):
    if 'enemy' not in victim.tags or not hasattr(scene, 'add_drop'):
        return
    charm = player.get_charm('charm_greed') if hasattr(player, 'get_charm') else None
    if charm is None:
        return
    g = charm.charm['greed']
    if random.random() >= g['chance']:
        return
    delay = config.DROPS['loot_pickup_delay']
    for _ in range(g.get('count', 1)):
        scene.add_drop(g['item'], victim.center_x, victim.center_y, pickup_delay=delay)
    particles = getattr(scene, 'particles', None)
    if particles is not None and g.get('particles'):
        particles.play(g['particles'], victim.center_x, victim.center_y, color=g.get('color'))


def on_load(mod):
    hooks.on('player_kill', _on_player_kill)
