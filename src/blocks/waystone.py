from src import audio, config, content, fx

# A waystone (data/blocks/waystone.json): right click (Player.interact_block) on an inactive one turns it into its
# `waystone.becomes` block (the active one, which glows); on an active one it opens the map in travel mode
# (MapScene.open_travel), where clicking another active waystone calls on_travel on it.


def burst(scene, block, spec, tx, ty):
    # particles, sound and a small shake for whoever did it
    x, y = scene.world.tile_center(tx, ty)
    particles = getattr(scene, 'particles', None)
    if particles is not None:
        particles.play(spec['particles'], x, y)
    audio.play(spec['sound'], x, y)
    fx.shake(scene.game.camera, **spec['shake'])


def on_interact(block, player, tx, ty):
    scene, spec = player.scene, block.waystone
    local = player is getattr(scene, 'player', None)
    if spec.get('active'):
        if local:
            scene.game.scenes['map'].open_travel((tx, ty))
        return True
    if scene.is_net_client():
        scene.net_send({'t': 'block_interact', 'tx': tx, 'ty': ty})  # the host changes the world
    else:
        scene.world.set(tx, ty, content.blocks[spec['becomes']].num)
    if local:
        burst(scene, block, block.waystone['activate'], tx, ty)
    return True


def landing(world, player, tx, ty):
    # where the player stands after traveling to the waystone at (tx, ty): beside its base (the brick under it),
    # on the floor, or else on top of it
    t = config.TILE
    w, h = player.width, player.height
    for cx, cy in ((tx + 1, ty + 1), (tx - 1, ty + 1), (tx, ty - 1)):
        x, y = cx * t + (t - w) / 2, (cy + 1) * t - h - 0.5
        if not world.rect_hits_solid(x, y, w, h) and world.is_solid(cx, cy + 1):
            return x, y
    return None


def on_travel(block, player, tx, ty):
    # teleports the player to this active waystone (the map's travel mode); False if there's no room next to it
    scene, world = player.scene, player.world
    streamer = getattr(scene, 'biome_streamer', None)
    if streamer is not None:
        streamer.ensure(world.index_at(ty))     # a waystone in a biome left behind: its biome comes back first
    spot = landing(world, player, tx, ty)
    if spot is None:
        return False
    spec = block.waystone['travel']
    particles = getattr(scene, 'particles', None)
    if particles is not None:
        particles.play(spec['particles'], player.center_x, player.center_y)
    player.teleport(*spot)
    burst(scene, block, spec, tx, ty)
    return True
