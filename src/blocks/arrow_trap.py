from src import config, content


def mouth(block, scene, tx, ty):
    # where the arrow comes out: the trap's face, on the side it shoots to
    x, y = scene.world.tile_center(tx, ty)
    return x + block.trap['direction'] * config.TILE / 2, y


def fire(block, scene, tx, ty):
    trap = block.trap
    scene.trap_ready[(tx, ty)] = scene.game.time + trap['cooldown']
    direction = trap['direction']
    x, y = mouth(block, scene, tx, ty)
    x += direction * content.entities[trap['arrow']].size[0] / 2
    scene.add(content.entities.create(trap['arrow'], x, y, world=scene.world,
                                      velocity=(direction * trap['speed'], 0.0),
                                      gravity_scale=trap['gravity_scale']))
    scene.play_sound(trap['sound'], x, y)


def arm(block, scene, tx, ty):
    # a player in its line: with `trap.warn` it clicks and sparks for `delay` seconds before it fires (like an
    # unstable stalactite), so there's time to get out of the way
    if scene.game.time < scene.trap_ready.get((tx, ty), 0.0) or (tx, ty) in scene.trap_warnings:
        return
    warn = block.trap.get('warn')
    if not warn:
        fire(block, scene, tx, ty)
        return
    scene.trap_warnings[(tx, ty)] = {'time': warn['delay'], 'emit': 0.0}
    scene.play_sound(warn['sound'], *mouth(block, scene, tx, ty))


def update_warnings(block, scene, dt):
    warn = block.trap.get('warn')
    world = scene.world
    for (tx, ty), w in list(scene.trap_warnings.items()):
        cur = world.block_at(tx, ty)
        if cur is None or not cur.get('trap'):
            del scene.trap_warnings[(tx, ty)]    # broken while it was warning
            continue
        if cur.id != block.id or not warn:
            continue
        w['time'] -= dt
        if w['time'] <= 0:
            del scene.trap_warnings[(tx, ty)]
            fire(block, scene, tx, ty)
            continue
        w['emit'] -= dt
        if w['emit'] <= 0:
            w['emit'] = warn['interval']
            scene.play_particles(warn['particles'], *mouth(block, scene, tx, ty))


def on_tick(block, scene, dt):
    trap = block.get('trap')
    if not trap:
        return
    world = scene.world
    reach = trap['range']
    scan_dir = -trap['direction']
    for p in scene.all_players(alive_only=True):
        x, y, w, h = p.outer_rect
        top, bottom = world.to_tile(x, y)[1], world.to_tile(x, y + h - 1)[1]
        cx = world.to_tile(p.center_x, p.center_y)[0]
        for ty in range(top, bottom + 1):
            for k in range(1, reach + 1):
                tx = cx + scan_dir * k
                hit = world.block_at(tx, ty)
                if hit is None or not hit.get('solid', True):
                    continue
                if hit.id == block.id:
                    arm(block, scene, tx, ty)
                break
    update_warnings(block, scene, dt)
