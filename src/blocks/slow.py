def on_overlap(block, entity, dt=0.0):
    slow = block.get('slow')
    if not slow or entity.definition.has_tag(*slow.get('ignore_tags', ())):
        return
    vx, vy = entity.velocity
    limit = slow['max_speed_x']
    vx = max(-limit, min(limit, vx))
    vy = max(-slow['max_rise'], min(slow['max_fall'], vy))
    if dt and hasattr(entity, 'gravity') and hasattr(entity, 'slowed'):
        entity.slowed = True
        vy -= entity.gravity * dt / 2
    entity.velocity = (vx, vy)
    entity.fall_start = None
