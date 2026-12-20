# Example of a new entity built directly on the engine API (see ENGINE.md):
#   Sprite            the engine's image object (x, y, width, height, tags, image_alpha, destroy()...)
#   self.dt           this frame's seconds (0 while paused or during a hit-stop)
#   self.light        any object with a `light` dict gives off light in a scene with Lighting
#   draw_hires()      engine hook to draw at window resolution (rotating keeps its pixels)
#   world (TileMap)   rect_hits_solid / to_tile / is_solid to collide with blocks without a physics body
#   scene.particles   the game's ParticleEmitter: play(preset) or emit(raw params)
import math
from engine import Sprite, clamp
from src import art, audio, config, content


def on_image(entity_def, surface):
    # same red tint as the item (the item script owns the tint)
    item = content.items.get('signal_flare')
    return item.call_first('on_image', surface, default=surface) if item is not None else surface


class SignalFlare(Sprite):
    saveable = False    # thrown things are not part of the save

    # the throwable script creates it like this: create(def_id, x, y, world=, velocity=, owner=)
    def __init__(self, definition, x, y, world=None, velocity=(0.0, 0.0), owner=None):
        d = definition
        w, h = d.size
        self.surface = art.entity_custom_image(d, art.image(d.image))   # runs on_image above
        super().__init__(x=x, y=y, z=d.get('z', 6), width=w, height=h, image=self.surface,
                         image_width=w, image_height=h, tags=list(dict.fromkeys(['thrown', *d.tags])))
        self.definition, self.world, self.owner = d, world, owner
        self.vx, self.vy = velocity
        self.angle, self.age, self.spark_timer = 0.0, 0.0, 0.0
        self.landed, self.landed_age = False, 0.0
        self.image_alpha = 0                 # the normal draw is hidden: draw_hires draws it rotated
        self.light = dict(d.light)           # copy: we change its intensity while it fades out
        self.base_intensity = self.light['intensity']

    def draw_hires(self):
        art.blit_rotated(self.scene, self.surface, self.width / self.surface.get_width(),
                         self.center_x, self.center_y, self.angle)

    def update(self):
        dt = self.dt
        if self.landed:
            self.update_burning(dt)
        else:
            self.update_flight(dt)

    def update_flight(self, dt):
        d = self.definition
        self.age += dt
        if self.age >= d.flight_life:        # flew off somewhere: never leave it alive forever
            self.destroy()
            return
        self.vy = min(d.max_fall, self.vy + self.scene.space.gravity[1] * d.gravity_scale * dt)
        self.angle = (self.angle - d.spin * dt * (1 if self.vx >= 0 else -1)) % 360
        # small steps so a fast throw can't skip through a one-block wall
        steps = max(1, math.ceil(math.hypot(self.vx, self.vy) * dt / (config.TILE / 4)))
        for _ in range(steps):
            nx, ny = self.x + self.vx * dt / steps, self.y + self.vy * dt / steps
            if self.world.rect_hits_solid(nx, ny, self.width, self.height):
                self.land()
                return
            self.x, self.y = nx, ny
        self.sparks(dt)

    def land(self):
        d = self.definition
        self.landed, self.vx, self.vy = True, 0.0, 0.0
        self.landed_age = self.age
        audio.play_for(d, 'land', self.center_x, self.center_y)

    def update_burning(self, dt):
        d = self.definition
        self.age += dt
        # stays stuck while its block is there; if the block is mined it burns out early
        tx, ty = self.world.to_tile(self.center_x, self.center_y)
        if not any(self.world.is_solid(tx + ox, ty + oy) for ox in (-1, 0, 1) for oy in (-1, 0, 1)):
            self.burn_out()
            return
        self.sparks(dt)
        # the light dims over the last `fade_time` seconds (the engine reads self.light every frame)
        left = d.burn_time - (self.age - self.landed_age)
        if left <= 0:
            self.burn_out()
            return
        self.light['intensity'] = self.base_intensity * clamp(left / d.fade_time, 0.0, 1.0)

    def sparks(self, dt):
        d = self.definition
        self.spark_timer -= dt
        if self.spark_timer <= 0:
            self.spark_timer += d.spark_interval
            preset = d.burn_particles if self.landed else d.trail_particles
            self.scene.particles.play(preset, self.center_x, self.center_y)

    def burn_out(self):
        if self.destroyed:
            return
        d = self.definition
        # emit() takes raw particle parameters, no preset needed
        self.scene.particles.emit(x=self.center_x, y=self.center_y, angle=(0, 360), **d.burst)
        audio.play_for(d, 'burn_out', self.center_x, self.center_y)
        self.destroy()
