def on_primary(item, player):
    player.place(item)
    return True


def on_use(item, player):
    if player.can_place_at_mouse(item):
        player.place(item)
        return True
    return None


def trajectory_spec(item, player):
    return False if player.can_place_at_mouse(item) else None
