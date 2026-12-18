from src import audio, fx
from src.entities.dynamite import Flash


def on_use(item, player):
    gain = item.max_health
    if 'max' in gain and player.hearts + gain['amount'] > gain['max']:
        if hasattr(player.scene, 'show_notice'):
            player.scene.show_notice('max_hearts', max=gain['max'], health=player.max_health)
        return
    player.consume(item)
    player.hearts += gain['amount']
    player.sync_charms(heal=False)
    player.health = min(player.max_health, player.health + gain.get('heal', 0))
    audio.play_for(item, 'use', player.center_x, player.center_y)
    u, scene = item.use_fx, player.scene
    for particles in u['particles']:
        scene.particles.play(particles, player.center_x, player.center_y)
    scene.add(fx.DamageNumber(player.center_x, player.y, f"+{gain['amount']}", u['number_color']))
    scene.add(Flash(player.center_x, player.center_y, u['flash']))
    fx.shake(player.game.camera, **u['shake'])
    fx.hit_stop(player.game, u['hit_stop'])
    player.squash = list(u['squash'])
    player.game.emit('max_health_gained', gain['amount'])
