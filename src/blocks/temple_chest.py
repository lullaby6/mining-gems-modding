def on_mined(block, world, tx, ty, player):
    if hasattr(world.scene, 'on_temple_chest_opened'):
        world.scene.on_temple_chest_opened((tx, ty))
