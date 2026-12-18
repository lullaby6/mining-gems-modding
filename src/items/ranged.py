from src import audio, config, content


def on_use(item, player):
    spec = item.shoots
    if player.inventory.count(spec['ammo']) <= 0:
        audio.play(spec['empty_sound'], player.center_x, player.center_y)
        return
    player.inventory.remove(spec['ammo'], 1)
    velocity = player.launch_velocity(spec)
    if player.scene.is_net_client():
        player.scene.net_send({'t': 'use_item', 'kind': 'shoot', 'item': item.id,
                               'x': round(player.center_x, 1), 'y': round(player.center_y, 1),
                               'vx': round(velocity[0], 1), 'vy': round(velocity[1], 1)})
    else:
        proj = content.entities.create(spec['entity'], player.center_x, player.center_y, world=player.world,
                                       velocity=velocity, owner=player, damage=spec['damage'])
        proj.center_x, proj.center_y = player.center_x, player.center_y
        player.scene.add(proj)
    player.cooldowns[item.cooldown] = config.COOLDOWNS[item.cooldown]
    player.face(1 if velocity[0] >= 0 else -1)
    audio.play_for(item, 'use', player.center_x, player.center_y)


on_primary = on_use


def trajectory_spec(item, player):
    return item.shoots if player.inventory.count(item.shoots['ammo']) > 0 else None
