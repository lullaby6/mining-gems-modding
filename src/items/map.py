from src import config

# config.json > map.open_on: "use" (the default) only puts it in the hand, and right click (the use button on mobile)
# opens it; "select" opens it as soon as its slot is chosen (and goes back to the slot before when it closes).
# Its own key (the `map` action, M; `"hotkey": "map"` in the item) always takes it and opens it.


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


def on_hotkey(item, player, slot):
    # in the hotbar: take it in the hand, and back to the slot before when it closes; elsewhere in the
    # inventory: just open it
    if slot is not None:
        open_map(player, slot)
        return True
    game = player.game
    if not game.is_overlay_open('map') and game.scenes['map'].closed_at != game.time:
        game.show_overlay('map')
    return True
