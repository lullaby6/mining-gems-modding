from src.items.charms.thorns import retaliate


def on_effect_damaged(effect, player, amount):
    retaliate(player, amount, effect.thorns)
