def sees(scene, p, rect, margin):
    # the tile is on that player's screen: the local camera, or for a LAN teammate a view of the same size
    # centered on them (the host doesn't know their camera; they never get a stalactite they couldn't see)
    cam = scene.game.camera
    if p is scene.player:
        return cam.is_rect_visible(*rect, margin)
    x, y, w, h = rect
    hw, hh = cam.view_width / 2 + margin, cam.view_height / 2 + margin
    return (p.center_x - hw <= x and x + w <= p.center_x + hw and p.center_y - hh <= y and y + h <= p.center_y + hh)


def on_tick(block, scene, dt):
    trigger = block.get('trigger')
    if not trigger:
        return
    world = scene.world
    reach = trigger['range']
    for p in scene.all_players(alive_only=True):
        x, y, w, h = p.outer_rect
        top = world.to_tile(x, y)[1]
        for tx in range(world.to_tile(x, y)[0], world.to_tile(x + w - 1, y)[0] + 1):
            for k in range(1, reach + 1):
                hit = world.block_at(tx, top - k)
                if hit is None:
                    continue
                if hit.id == block.id and (tx, top - k) not in scene.warnings:
                    if sees(scene, p, world.tile_rect(tx, top - k), -trigger['on_screen_margin']):
                        scene.warnings[(tx, top - k)] = {'time': trigger['delay'], 'emit': 0.0}
                        scene.play_sound(trigger['warn_sound'], *world.tile_center(tx, top - k))
                break
    for (tx, ty), w in list(scene.warnings.items()):
        cur = world.block_at(tx, ty)
        if cur is None or not cur.get('trigger'):
            del scene.warnings[(tx, ty)]
            continue
        if cur.id != block.id:
            continue
        w['time'] -= dt
        if w['time'] <= 0:
            del scene.warnings[(tx, ty)]
            world.drop_column(tx, ty)
            scene.play_sound(trigger['sound'], *world.tile_center(tx, ty))
            continue
        w['emit'] -= dt
        if w['emit'] <= 0:
            w['emit'] = trigger['warn_interval']
            top_cell = world.column_at(tx, ty)[0]
            cx, cy, size, _ = world.tile_rect(*top_cell)
            scene.play_particles(trigger['warn_particles'], cx + size / 2, cy + 1)
