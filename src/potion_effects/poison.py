from src import config


def hurt(effect, who):
    # one tick of poison (`status`): `damage`, never below `min_health` (like Minecraft, poison alone doesn't kill)
    s = effect.status
    amount = min(s['damage'], who.health - s['min_health'])
    if amount <= 0 or who.dead:
        return
    who.damage(amount, None, None, ignore_invulnerability=True)
    particles = getattr(getattr(who, 'scene', None), 'particles', None)
    if particles is not None:
        particles.play(s['particles'], who.center_x, who.center_y)


def on_status_tick(effect, who, dt):
    # a creature that isn't the player (effects.inflict: a status)
    hurt(effect, who)


def on_effect_update(effect, player, dt):
    # the player (a potion effect): a tick every `interval` seconds while it lasts
    ticks = player.effect_ticks
    ticks[effect.id] = ticks.get(effect.id, effect.status['interval']) - dt
    if ticks[effect.id] <= 0:
        ticks[effect.id] += effect.status['interval']
        hurt(effect, player)
