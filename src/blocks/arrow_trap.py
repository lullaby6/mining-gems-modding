from src import audio, config, content


def fire(block, scene, tx, ty):
    trap = block.trap
    if scene.game.time < scene.trap_ready.get((tx, ty), 0.0):
        return
    scene.trap_ready[(tx, ty)] = scene.game.time + trap['cooldown']
    t, direction = config.TILE, trap['direction']
    x, y = scene.world.tile_center(tx, ty)
    x += direction * (t / 2 + content.entities[trap['arrow']].size[0] / 2)
    scene.add(content.entities.create(trap['arrow'], x, y, world=scene.world,
                                      velocity=(direction * trap['speed'], 0.0),
                                      gravity_scale=trap['gravity_scale']))
    audio.play(trap['sound'], x, y)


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
                    fire(block, scene, tx, ty)
                break
