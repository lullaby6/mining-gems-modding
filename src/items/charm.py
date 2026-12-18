from src import audio


def on_use(item, player):
    slot = player.inventory.size + player.selected
    if not player.inventory.equip_from_slot(slot):
        audio.play('ui_failure')
        return
    player.sync_charms()
    player.auto_tool()
    audio.play('inventory_slot')
