from src import audio, fx


def charm_overlay(item, player):
    if player.hive_pending > 0 and player.hive_timer > 0:
        return min(1.0, player.hive_timer / max(0.01, item.charm['hiveblood']['delay'])), 'hive'
    return None


def on_charm_damaged(item, player, amount):
    if not player.dead:
        h = item.charm['hiveblood']
        player.hive_pending = h['amount']
        player.hive_timer = h['delay']


def on_charm_update(item, player, dt):
    if player.hive_pending <= 0 or player.dead:
        return
    if player.health >= player.max_health:
        player.hive_pending, player.hive_timer = 0, 0.0
        return
    player.hive_timer -= dt
    if player.hive_timer <= 0:
        h = item.charm['hiveblood']
        healed = min(player.hive_pending, player.max_health - player.health)
        player.health += healed
        player.hive_pending, player.hive_timer = 0, 0.0
        scene = player.scene
        if scene is not None:
            if getattr(scene, 'particles', None) is not None and h.get('particles'):
                scene.particles.play(h['particles'], player.center_x, player.center_y)
            scene.add(fx.DamageNumber(player.center_x, player.y, f'+{healed}', h['number_color']))
        if h.get('sound'):
            audio.play(h['sound'], player.center_x, player.center_y)
