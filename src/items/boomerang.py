from src import audio, config, content


def on_use(item, player):
    held = player.held
    if held is None or held.get('in_use'):
        return
    mx, my = player.game.input.mouse_world
    dx, dy = mx - player.center_x, my - player.center_y
    if not (dx or dy):
        dx = player.facing
    d = content.entities[item.boomerang['entity']]
    if player.scene.is_net_client():
        player.scene.net_send({'t': 'use_item', 'kind': 'boomerang', 'item': item.id,
                               'x': round(player.center_x, 1), 'y': round(player.center_y, 1),
                               'vx': round(dx, 1), 'vy': round(dy, 1)})
    else:
        w, h = d.size
        player.boomerang = player.scene.add(content.entities.create(
            d.id, player.center_x - w / 2, player.center_y - h / 2,
            world=player.world, velocity=(dx, dy), owner=player))
        player.world.track(player.boomerang)
    player.set_in_use(item.id, True)
    if item.get('cooldown'):
        player.cooldowns[item.cooldown] = config.COOLDOWNS[item.cooldown]
    player.face(1 if dx >= 0 else -1)
    audio.play_for(item, 'use', player.center_x, player.center_y)


on_primary = on_use
