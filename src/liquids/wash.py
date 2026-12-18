from src import audio


def on_wet_block(liquid, world, tx, ty, block):
    world.set(tx, ty, world.EMPTY)
    cx, cy = world.tile_center(tx, ty)
    audio.play_for(block, 'break', cx, cy)
    emitter = getattr(world.scene, 'particles', None)
    if emitter is not None:
        emitter.play(block.get('break_particles'), cx, cy, color=block.get('particle_color'))
    return True
