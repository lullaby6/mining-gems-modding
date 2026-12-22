from src import audio


def on_entity_touch(liquid, entity, dt):
    if liquid.get('damage') and not entity.immune_to(liquid.tags) and entity.damage(liquid.damage):
        audio.play_for(liquid, 'burn', entity.center_x, entity.center_y)


def on_item_touch(liquid, drop):
    if not liquid.get('burns_items'):
        return None
    audio.play_for(liquid, 'burn_item', drop.center_x, drop.center_y)
    emitter = getattr(drop.scene, 'particles', None)
    if emitter is not None:
        emitter.play(liquid.get('burn_particles'), drop.center_x, drop.center_y)
    drop.destroy()
    return True


def on_wet_block(liquid, world, tx, ty, block):
    world.set(tx, ty, world.EMPTY)
    cx, cy = world.tile_center(tx, ty)
    audio.play_for(liquid, 'burn_item', cx, cy)
    emitter = getattr(world.scene, 'particles', None)
    if emitter is not None:
        emitter.play(liquid.get('burn_particles'), cx, cy)
    return True
