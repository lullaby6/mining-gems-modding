import pygame
from engine import Sprite
from src import art


def entity_image(d):
    image = art.entity_custom_image(d, art.image(d.image))
    flip_x, flip_y = d.get('image_flip', [False, False])
    return pygame.transform.flip(image, flip_x, flip_y) if flip_x or flip_y else image


class Entity(Sprite):
    def __init__(self, definition, x, y, world=None):
        d = definition
        w, h = d.get('size', [16, 16])
        ox, oy = d.get('image_offset', [0, 0])
        physics = dict(body='dynamic', shape='box', corner_radius=d.get('corner_radius', 0), mass=d.get('mass', 1),
                       friction=d.get('friction', 0), fixed_rotation=d.get('fixed_rotation', True),
                       gravity_scale=d.get('gravity_scale', 1.0), sensor=d.get('sensor', False))
        super().__init__(x=x, y=y, z=d.get('z', 5), width=w, height=h, image=entity_image(d),
                         image_offset_x=ox, image_offset_y=oy, tags=[d.id] + list(d.get('tags', [])),
                         physics=physics)
        self.definition = d
        self.world = world
        self.glow = d.get('glow')

    def draw_glow(self, light_map, ox, oy, view):
        art.draw_radial_glow(self, light_map, ox, oy, view)

    @property
    def corner(self):
        return self.definition.get('corner_radius', 0)

    @property
    def outer_rect(self):
        c = self.corner
        return self.x - c, self.y - c, self.width + 2 * c, self.height + 2 * c
