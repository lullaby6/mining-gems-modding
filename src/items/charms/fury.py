def on_charm_update(item, player, dt):
    if player.fury_active():
        f = item.charm['fury']
        player.fury_timer -= dt
        if player.fury_timer <= 0:
            player.fury_timer = f['interval']
            if getattr(player.scene, 'particles', None) is not None and f.get('particles'):
                player.scene.particles.play(f['particles'], player.center_x, player.center_y)
    else:
        player.fury_timer = 0.0
