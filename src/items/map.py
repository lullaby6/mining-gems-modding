def on_select(item, player, slot):
    if not player.game.is_overlay_open('map') and player.game.scenes['map'].closed_at != player.game.time:
        if player.map_return is None:
            player.map_return = player.selected
        player.selected = slot
        player.game.show_overlay('map')
    return True
