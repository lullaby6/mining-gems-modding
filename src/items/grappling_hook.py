from src import audio
from src.entities.grapple import Grapple


def on_use(item, player):
    if player.grapple is None:
        if player.hang is None and player.can_grip():
            player.grapple = Grapple(player, item)
            player.set_in_use(item.id, True)
            audio.play_for(item, 'throw', player.center_x, player.center_y)
    elif player.grapple.state in ('fly', 'stuck'):
        player.grapple.retract()


on_primary = on_use


def trajectory_spec(item, player):
    return item.grapple if player.grapple is None else None
