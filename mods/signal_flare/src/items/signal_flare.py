from src import art, content


def on_image(item, surface):
    # the base dynamite sprite, tinted red (item JSON: "tint", "tint_mix")
    return art.tint_surface(surface, tuple(item.tint), item.tint_mix)


def desc_values(item):
    # fills {time} in the description from the thrown entity's JSON, so the text never goes stale
    flare = content.entities[item.throws['entity']]
    return {'time': flare.burn_time}
