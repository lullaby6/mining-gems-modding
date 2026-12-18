from src import audio, content


def on_use(item, player):
    effect = content.effects[item.effect]
    if effect.get('heal') and not effect.get('duration') and player.health >= player.max_health:
        return
    player.consume(item)
    if effect.get('heal'):
        player.health = min(player.max_health, player.health + effect.heal)
    player.effects.add(effect)
    audio.play_for(item, 'use', player.center_x, player.center_y)
    player.squash = list(player.definition.squash['drink'])
