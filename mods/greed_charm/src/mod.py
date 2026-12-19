import random
from src import config, hooks


def _on_entity_killed(victim, scene):
    if 'enemy' not in victim.tags or not hasattr(scene, 'add_drop'):
        return
    players = (scene.all_players(alive_only=True) if hasattr(scene, 'all_players')
               else ([scene.player] if getattr(scene, 'player', None) is not None else []))
    for p in players:
        charm = p.get_charm('charm_greed') if hasattr(p, 'get_charm') else None
        if charm is None:
            continue
        g = charm.charm['greed']
        if random.random() >= g['chance']:
            continue
        delay = config.DROPS['loot_pickup_delay']
        for _ in range(g.get('count', 1)):
            scene.add_drop(g['item'], victim.center_x, victim.center_y, pickup_delay=delay)
        particles = getattr(scene, 'particles', None)
        if particles is not None and g.get('particles'):
            particles.play(g['particles'], victim.center_x, victim.center_y, color=g.get('color'))


def on_load(mod):
    hooks.on('entity_killed', _on_entity_killed)
