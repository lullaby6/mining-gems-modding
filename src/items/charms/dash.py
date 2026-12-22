from src import audio, config

C = config.CONTROLS


def charm_overlay(item, player):
    if player.dash_cd > 0:
        return min(1.0, player.dash_cd / max(0.01, item.charm['dash']['cooldown'])), 'cooldown'
    return None


def on_charm_update(item, player, dt):
    spec = item.charm['dash']
    if player.on_ground or player.climbing or player.hang is not None or player.liquid is not None:
        player.dash_air = spec['air_uses']
    if player.dash_time > 0:
        dx, _ = player.dash_dir
        player.dash_time -= dt
        player.fall_start = None
        hit = dx != 0 and player.touching_wall(dx)
        if player.dash_time <= 0 or hit:
            player.dash_time = 0.0
            player.stunned = 0.0
            ef = spec['end_factor']
            player.velocity = (0.0 if hit else dx * spec['speed'] * ef, 0.0)
            return
        player.stunned = max(getattr(player, 'stunned', 0.0), dt * 2)
        player.velocity = (dx * spec['speed'], -player.gravity * dt / 2)
        player.dash_trail -= dt
        if player.dash_trail <= 0:
            player.dash_trail = spec['trail_interval']
            if getattr(player.scene, 'particles', None) is not None and spec.get('particles'):
                player.scene.particles.play(spec['particles'], player.center_x, player.center_y, count=3)
        return
    inp = player.game.input
    if player.controls is None or not player.game.has_input(player.scene) or player.wheel_open():
        player.dash_tap_dir, player.dash_tap_timer = 0, 0.0
        return
    for d_dir, key in ((-1, C['left']), (1, C['right'])):
        if inp.key_pressed(key):
            if player.dash_tap_dir == d_dir and player.dash_tap_timer > 0:
                player.dash_tap_dir, player.dash_tap_timer = 0, 0.0
                start(item, player, d_dir)
                return
            player.dash_tap_dir, player.dash_tap_timer = d_dir, spec['double_tap']


def on_charm_activate(item, player):
    # the charm key (charm_activate) dashes towards the held direction, or where the player faces
    move = player.game.input.axis(C['left'], C['right'])
    player.dash_tap_dir, player.dash_tap_timer = 0, 0.0
    start(item, player, (1 if move > 0 else -1) if move else (player.facing or 1))


def on_charm_event(item, player, event):
    # a pogo gives the midair dash back, like in Hollow Knight
    if event == 'pogo':
        player.dash_air = item.charm['dash']['air_uses']


def start(item, player, dx):
    spec, dt = item.charm['dash'], player.dt
    if player.dash_time > 0 or player.dash_cd > 0 or (not player.on_ground and player.dash_air <= 0):
        return
    if player.hang is not None:
        player.release_hang(jump=False, tired=False)
    if player.grapple is not None:
        player.grapple.retract()
    if player.climbing:
        player.climbing, player.climb_ignore = False, 0.2
    player.face(dx)
    player.squash = list(spec['squash'])
    if not player.on_ground:
        player.dash_air = max(0, player.dash_air - 1)
    player.dash_dir = (dx, 0)
    player.dash_time = spec['duration']
    player.dash_cd = spec['cooldown']
    player.dash_trail = 0.0
    player.fall_start = None
    player.stunned = max(getattr(player, 'stunned', 0.0), dt * 2)
    player.velocity = (dx * spec['speed'], -player.gravity * dt / 2)
    if getattr(player.scene, 'particles', None) is not None and spec.get('particles'):
        player.scene.particles.play(spec['particles'], player.center_x, player.center_y)
    if spec.get('sound'):
        audio.play(spec['sound'], player.center_x, player.center_y)
