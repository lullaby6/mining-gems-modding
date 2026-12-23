from src import config

# config.json > map.open_on: "select" opens the map as soon as its slot is chosen (and goes back to the slot before
# when it closes); "use" (mobile) only puts it in the hand, and the use button opens it


def open_map(player, slot):
    game = player.game
    if game.is_overlay_open('map') or game.scenes['map'].closed_at == game.time:
        return
    if player.map_return is None:
        player.map_return = player.selected
    player.selected = slot
    game.show_overlay('map')


def on_select(item, player, slot):
    if config.MAP['open_on'] != 'select':
        return None
    open_map(player, slot)
    return True


def on_use(item, player):
    if config.MAP['open_on'] == 'use':
        open_map(player, player.selected)
    return True
