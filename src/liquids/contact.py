from src import audio, content


def on_contact(liquid, liquids, tx, ty, ox, oy, other):
    rule = liquid.get('contact', {}).get(other.id)
    if not rule:
        return
    block = content.blocks.get(rule['block'])
    if block is not None and liquids.get(ox, oy)[1] >= rule['min_amount']:
        liquids.map.set(ox, oy, block.num)
    else:
        liquids.set(ox, oy, 0, 0)
    cx, cy = liquids.map.tile_center(ox, oy)
    audio.play(rule.get('sound'), cx, cy)
    emitter = getattr(liquids.scene, 'particles', None)
    if emitter is not None:
        emitter.play(rule.get('particles'), cx, cy)
