from src import audio, content


def on_use(item, player):
    d = content.entities[item.throws['entity']]
    velocity = player.launch_velocity(item.throws)
    if player.scene.is_net_client():
        player.scene.net_send({'t': 'use_item', 'kind': 'throw', 'item': item.id,
                               'x': round(player.center_x, 1), 'y': round(player.center_y, 1),
                               'vx': round(velocity[0], 1), 'vy': round(velocity[1], 1)})
    else:
        w, h = d.size
        thrown = player.scene.add(content.entities.create(
            d.id, player.center_x - w / 2, player.center_y - h / 2,
            world=player.world, velocity=velocity, owner=player))
        player.world.track(thrown)
    player.consume(item)
    player.face(1 if velocity[0] >= 0 else -1)
    audio.play_for(item, 'use', player.center_x, player.center_y)


def trajectory_spec(item, player):
    return item.throws
