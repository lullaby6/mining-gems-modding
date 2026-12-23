from src import fx

# a block that breaks by itself when a player comes near or a block breaks near it (block key `wake`: `radius` in
# tiles, `shake`, `particles`), with whatever its breaking does: the sleeping stalactite golem's block lets out the
# golem (`spawns`). Only the LAN host runs it (block scripts' on_tick); mining it breaks it the same way


def on_tick(block, scene, dt):
    wake = block.get('wake')
    if not wake or scene.is_net_client():
        return
    world = scene.world
    spots = [world.to_tile(p.center_x, p.center_y) for p in scene.all_players(alive_only=True)]
    spots += list(world.broken)     # the blocks broken since the last frame (a pick, a dynamite, a golem's rock)
    for cx, cy in spots:
        wake_around(block, scene, cx, cy)


def wake_around(block, scene, cx, cy):
    world, num, wake = scene.world, block.num, block.wake
    r = wake['radius']
    for ty in range(cy - r, cy + r + 1):
        for tx in range(cx - r, cx + r + 1):
            if world.get(tx, ty) == num and (tx - cx) ** 2 + (ty - cy) ** 2 <= r * r:
                x, y = world.tile_center(tx, ty)
                for _ in range(wake.get('particle_count', 1)):
                    fx.world_particles(scene, wake.get('particles'), x, y, color=block.get('particle_color'))
                if wake.get('shake'):
                    fx.world_shake(scene, x, y, wake['shake'])
                world.break_block(tx, ty, drops=False)
