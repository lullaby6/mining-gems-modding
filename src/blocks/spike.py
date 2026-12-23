import math
from src import config


def immune(entity, block):
    # a creature with one of the block's tags in its `immune` (the stone golem: stalactites, stalagmites)
    check = getattr(entity, 'immune_to', None)
    return check is not None and check(block.tags)


def on_ceiling_hit(block, entity, tx, ty):
    spike = block.get('spike')
    if not spike or spike.get('side') != 'bottom' or immune(entity, block):
        return
    vy = entity.velocity[1]
    ms = spike['min_speed']
    _, y, _, _ = entity.outer_rect
    bonked = ((entity._prev_vy <= -ms and vy > entity._prev_vy * 0.5)
              or (vy <= -ms and y <= (ty + 1) * config.TILE + 2))
    if not bonked:
        return
    sx, _ = entity.world.tile_center(tx, ty)
    if entity.damage(spike['damage'], source_x=sx, knockback=spike.get('knockback')):
        emitter = getattr(entity.scene, 'particles', None)
        if emitter is not None:
            emitter.play(block.get('break_particles'), sx, (ty + 1) * config.TILE,
                         color=block.get('particle_color'))


def on_land_hit(block, entity, tx, ty, height):
    spike = block.get('spike')
    if not spike or spike.get('side') != 'top' or height < spike['min_height'] or immune(entity, block):
        return 0
    extra = math.floor((height - spike['min_height']) * spike.get('per_block', 0))
    return min(spike.get('max_damage', spike['damage']), spike['damage'] + extra)


def on_land_damage(block, entity, tx, ty, amount):
    spike = block.get('spike') or {}
    sx, _ = entity.world.tile_center(tx, ty)
    if entity.damage(amount, source_x=sx, knockback=spike.get('knockback'), ignore_invulnerability=True):
        entity.on_fall_damage(amount)
        emitter = getattr(entity.scene, 'particles', None)
        if emitter is not None:
            emitter.play(block.get('break_particles'), sx, ty * config.TILE,
                         color=block.get('particle_color'))
        return True
    return False
