from src import audio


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
                    if p is not scene.player or scene.game.camera.is_rect_visible(
                            *world.tile_rect(tx, top - k), -trigger['on_screen_margin']):
                        scene.warnings[(tx, top - k)] = {'time': trigger['delay'], 'emit': 0.0}
                        audio.play(trigger['warn_sound'], *world.tile_center(tx, top - k))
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
            audio.play(trigger['sound'], *world.tile_center(tx, ty))
            continue
        w['emit'] -= dt
        if w['emit'] <= 0:
            w['emit'] = trigger['warn_interval']
            top_cell = world.column_at(tx, ty)[0]
            cx, cy, size, _ = world.tile_rect(*top_cell)
            scene.particles.play(trigger['warn_particles'], cx + size / 2, cy + 1)
