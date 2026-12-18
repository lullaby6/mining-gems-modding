from src import content


def on_image(entity_def, surface):
    item = content.items.get('bloody_dagger')
    if item is None:
        return surface
    return item.call_first('on_image', surface, default=surface)


def on_hit(entity_def, proj, target, damage, crit):
    item = content.items.get('bloody_dagger')
    if item is not None:
        item.call('on_hit', proj.owner, target, damage, crit)
