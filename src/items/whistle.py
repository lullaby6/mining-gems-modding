from src import audio, config


def on_use(item, player):
    scene = player.scene
    if scene.is_net_client():
        scene.net_send({'t': 'call_seller'})
    elif not scene.call_seller():
        scene.show_notice('whistle_failed')
        return
    if item.get('cooldown'):
        player.cooldowns[item.cooldown] = config.COOLDOWNS[item.cooldown]
    audio.play_for(item, 'use', player.center_x, player.center_y)
