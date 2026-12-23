# Mining Gems engine API for modders

Mining Gems runs on its own 2D engine (the `engine` package). The engine's source is not public, but it ships inside the game, so **a mod can `import engine` and use it**. This page documents the part of the engine a mod is expected to use: the objects your scripts receive, the classes you subclass, and the helpers you call.

Start with [MODDING.md](README.md) (mod layout, JSON content, patches, script hooks, global hooks). Come here when your script needs to draw, move, light, collide or spawn something itself.

A complete working example that uses most of this page: `mods/signal_flare/` (a thrown flare that sticks where it lands and lights up the cave). Its entity script, `src/entities/signal_flare.py`, is commented line by line.

## Contents

1. [Rules](#1-rules)
2. [Where your code meets the engine](#2-where-your-code-meets-the-engine)
3. [Coordinates, tiles and time](#3-coordinates-tiles-and-time)
4. [GameObject](#4-gameobject)
5. [Sprite](#5-sprite)
6. [PlatformerBody](#6-platformerbody)
7. [Scene](#7-scene)
8. [Game](#8-game)
9. [Camera](#9-camera)
10. [Input](#10-input)
11. [The world: TileMap and World](#11-the-world-tilemap-and-world)
12. [Lighting](#12-lighting)
13. [Particles](#13-particles)
14. [Drawing: draw() and draw_hires()](#14-drawing-draw-and-draw_hires)
15. [Timers and tweens](#15-timers-and-tweens)
16. [Backend facades: gfx, mixer, system](#16-backend-facades-gfx-mixer-system)
17. [Utilities](#17-utilities)
18. [Game helper modules](#18-game-helper-modules)
19. [Multiplayer (LAN) rules for mod code](#19-multiplayer-lan-rules-for-mod-code)
20. [Making a new entity, step by step](#20-making-a-new-entity-step-by-step)

---

## 1. Rules

- **Never `import pygame`.** The engine may move to another backend. Images, drawing, sound and the clipboard go through the facades `engine.gfx`, `engine.mixer` and `engine.system` ([section 16](#16-backend-facades-gfx-mixer-system)).
- **Stable vs internal.** Everything listed on this page is the stable API: it keeps working between game versions, or the change is announced in the changelog. Names starting with `_`, and anything not listed here, are internal and can change without notice.
- **Everything is configurable from JSON.** Put numbers, ids and colors in your definition JSON and read them with `definition.get('key', default)` or `definition.key`, as the base game does.
- **Effects are pixel art.** Build shapes on the world's pixel grid ([section 14](#14-drawing-draw-and-draw_hires)). Smooth circles and lines at window resolution don't match the game.

```python
from engine import Sprite, GameObject, PlatformerBody, gfx, clamp, lerp, move_towards, find_path
```

## 2. Where your code meets the engine

Your scripts receive game objects in their hooks (see MODDING.md). From any of them you can reach the rest:

| You have | You can reach |
|---|---|
| any object (`player`, an entity, a drop) | `obj.scene`, `obj.game` (= `obj.scene.game`), `obj.dt` |
| the scene (`obj.scene`) | `scene.game`, `scene.world`, `scene.particles`, `scene.lighting`, `scene.player` ([section 7](#7-scene)) |
| the game (`scene.game`) | `game.camera`, `game.input`, `game.delta_time`, `game.hit_stop()` ([section 8](#8-game)) |
| the world (`scene.world`) | blocks, collision and raycasts ([section 11](#11-the-world-tilemap-and-world)) |

Global hooks (`src/mod.py` + `src.hooks`) pass the scene or the player as arguments.

## 3. Coordinates, tiles and time

- **World coordinates** are pixels of the game's art. `x` and `y` are an object's top-left corner; `y` grows downwards. Angles are in degrees, with 0 = right and 90 = down.
- **Tiles** are `config.TILE` = 16 world pixels. Use `world.to_tile(x, y)` to go from pixels to tiles, and `world.tile_rect(tx, ty)` / `world.tile_center(tx, ty)` to go back.
- **Window pixels** are only used in `draw_hires()` and in GUI objects. The camera zoom scales the world, so convert with `game.to_display(x, y)` ([section 14](#14-drawing-draw-and-draw_hires)).
- **Time** is in seconds. `self.dt` (on any object) and `game.delta_time` are this frame's seconds. They are **0 while the game is paused or during a hit-stop**, so multiplying speeds by `dt` freezes your object correctly.

## 4. GameObject

The base of everything in a scene. Subclass it for invisible logic, or for objects you draw yourself; use `Sprite` for objects with an image.

```python
GameObject(x=0, y=0, z=0, width=10, height=10, color=(255, 255, 255), alpha=255, rotation=0, tags=None,
           gui=False, ignore_pause=False, active=True, visible=True, collides=True, cull=True,
           physics=None, persistent=False, update_offscreen=True, collide_offscreen=True,
           simulate_offscreen=True, offscreen_margin=100)
```

### Attributes

| Name | Meaning |
|---|---|
| `x`, `y`, `width`, `height` | position (top-left) and size, in world pixels |
| `z` | draw order: higher is drawn on top |
| `tags` | list of strings; use `has_tag`, `add_tag`, `remove_tag` |
| `visible` / `active` | hidden objects are not drawn; inactive objects are not updated |
| `gui` | `True` = window coordinates, not affected by the camera (UI) |
| `destroyed` | `True` once `destroy()` ran; check it in callbacks and timers |
| `light` | a dict that makes the object give off light ([section 12](#12-lighting)) |
| `saveable` | class attribute; set `saveable = False` for things that must not be saved (projectiles) |
| `scene`, `game`, `dt` | read-only links ([section 2](#2-where-your-code-meets-the-engine)) |
| `center_x`, `center_y` | read and write: setting them moves the object |
| `rect` | `(x, y, width, height)` |

### Methods

| Method | Does |
|---|---|
| `destroy()` | removes the object from its scene (at the end of the frame) |
| `has_tag(tag)`, `add_tag(tag)`, `remove_tag(tag)` | tags |
| `set_position(x, y)`, `move(dx, dy)`, `move_towards(x, y, speed)` | movement (also moves its physics body) |
| `is_on_screen(margin=0)` | `True` if any part is inside the camera view |
| `is_awake(margin=None)` | `True` if it's inside the area that keeps objects updating. In the game, that's a screen-sized area around every living player, plus `update_culling.margin` tiles (`CaveScene.update_views`) |
| `distance_to(other)`, `angle_to(other)` | between centers |
| `after(delay, fn, *args)`, `every(delay, fn, *args)`, `tween(...)` | timers ([section 15](#15-timers-and-tweens)) |

### Hooks (define them in your subclass; the engine calls them)

| Hook | When |
|---|---|
| `load()` | when the object is added to a scene |
| `update()` | every frame (read `self.dt`) |
| `draw()` | draw it yourself at world resolution ([section 14](#14-drawing-draw-and-draw_hires)) |
| `draw_hires()` | draw at window resolution after the world is scaled ([section 14](#14-drawing-draw-and-draw_hires)) |
| `on_destroy()` | right before it is removed |
| `on_collide_enter(other)`, `on_collide(other)`, `on_collide_exit(other)` | physics contacts (only with a physics body) |

Always call `super().__init__(...)` first in your `__init__`.

### Physics (optional)

Most game entities move with physics bodies (pymunk). Give one with `physics='dynamic'` in the constructor, or with `add_physics(...)`:

```python
add_physics(body='dynamic', shape='box', mass=1.0, radius=None, corner_radius=0, friction=0.7, elasticity=0.0,
            sensor=False, fixed_rotation=False, damping=None, gravity_scale=1.0, max_speed=None)
```

- `body` is `'dynamic'` (moved by physics), `'static'` or `'kinematic'` (you move it).
- `sensor=True` detects contacts without colliding.
- With a body you get `velocity` (read and write, a `(vx, vy)` tuple), `apply_impulse(ix, iy)`, `apply_force(fx, fy)`, `is_grounded()` and `mass`.
- **Bodies only collide with the blocks near tracked objects.** The world only builds collision around them, so call `scene.world.track(obj)` after adding a physics object. `spawn_entity` and `add_drop` do it for you.

Small fast things (projectiles) are simpler without a body: move them yourself and test blocks with `world.rect_hits_solid(...)`, as `mods/signal_flare` does.

## 5. Sprite

`Sprite(GameObject)` adds an image.

```python
Sprite(x=0, y=0, z=0, image_path=None, image=None, image_width=None, image_height=None, image_alpha=255,
       image_offset_x=0, image_offset_y=0, flip_x=False, flip_y=False, width=None, height=None, **gameobject_args)
```

- Load images with the game's `art.image('item/rock.png')` (paths are relative to `assets/images/`; your mod's `assets/` is searched first) and pass them as `image=`. `image_width` / `image_height` resize it.
- `width` / `height` are the hitbox; they default to the image size.
- Attributes:
  - `image_alpha` (0–255; 0 hides the normal draw, handy if you draw it in `draw_hires`);
  - `flip_x`, `flip_y`;
  - `image_offset_x`, `image_offset_y` (image position relative to the hitbox);
  - `tint` (an RGBA color painted over the silhouette, e.g. `(255, 40, 40, 170)` for hit flashes; `None` = off).
- `set_image(surface, w=None, h=None)` changes the image.
- Animations:
  - `add_animation(name, frames, fps=10, loop=True)` (frames are images);
  - `play(name, restart=False)` and `stop()`;
  - read `animation`, `frame_index`, `anim_finished`.

## 6. PlatformerBody

`PlatformerBody(Sprite)` is a dynamic body with platformer movement: acceleration, an exact jump height, coyote time and jump buffer. The player and walking enemies are built on it.

```python
PlatformerBody(x=0, y=0, width=8, height=12, run_speed=120, ground_accel=1400, air_accel=800, jump_height=32,
               jump_cut=0.45, max_fall=720, coyote_time=0.08, jump_buffer=0.1, **sprite_args)
```

- `move(dt, direction=0, jump_pressed=False, jump_held=False, jump_released=False, down=False)` applies one frame of movement. `direction` is -1, 0 or 1. It returns `True` if it jumped.
- It also has:
  - `on_ground`, `facing`, `face(direction)`;
  - `touching_wall(direction)`;
  - `stun(seconds)` (no control for a while);
  - `outer_rect` (the hitbox including its rounded corners).

For enemies, prefer subclassing the game's own classes (`src/entities/walker.py`, `chaser.py`, `free_mover.py`; their source is in the modding repo). They already bring health, damage, AI and pathfinding.

## 7. Scene

`obj.scene` is the scene the object lives in. During a run it is the game's `GameScene`.

### Engine methods

| Method | Does |
|---|---|
| `add(obj, name=None)` | adds an object and returns it. **This is how you spawn things.** |
| `get_game_objects_by_tag(tag)`, `get_first_by_tag(tag)`, `count_by_tag(tag)` | find objects by tag |
| `objects_at(x, y, tag=None)`, `query_rect(x, y, w, h, tag=None)` | find objects by area |
| `objects_on_screen(tag=None, margin=0)` | objects inside the camera view |
| `spatial(tag=None)` | a spatial hash of the objects with that tag, built once per frame: `.near(x, y, radius)`, `.query(x, y, w, h)`, `.pairs()`. Use it instead of looping over every object when you search "what's near here?"; re-check live positions (the game grows each rect by `config.json > spatial.slack`) |
| `after(delay, fn, *args)`, `every(delay, fn, *args)`, `tween(target, duration, ...)` | timers ([section 15](#15-timers-and-tweens)) |
| `game` | the `Game` |
| `space.gravity` | `(gx, gy)` gravity in px/s² (the game uses `(0, config.GRAVITY)`) |

### What the game adds to its scene (stable for mods)

| Name | Is |
|---|---|
| `world` | the block map ([section 11](#11-the-world-tilemap-and-world)) |
| `liquids` | the liquid simulation |
| `particles` | the particle emitter ([section 13](#13-particles)) |
| `lighting` | the lighting ([section 12](#12-lighting)) |
| `player` | the local player (in LAN, other players are `RemotePlayer`s: use `all_players()`) |
| `enemies()` | living creatures tagged `enemy` |
| `all_players(alive_only=True)`, `nearest_player(x, y)` | players, multiplayer-safe |
| `spawn_entity(def_id, tile, delay=0.0)` | spawns a creature from `data/entities/` on a tile (already alert) |
| `add_drop(item_id, x, y, **kw)` | drops an item (always use it for drops: it is multiplayer-safe) |
| `play_sound(sound_id, x=None, y=None, gain=1.0)` | plays a sound that LAN clients hear too |
| `is_net()`, `is_net_client()`, `net_send(msg)` | multiplayer ([section 19](#19-multiplayer-lan-rules-for-mod-code)) |

## 8. Game

`scene.game` is the running `Game`.

| Name | Is |
|---|---|
| `delta_time` | this frame's seconds (0 while paused or during a hit-stop) |
| `fps` | the target frame rate |
| `width`, `height` | window size in window pixels |
| `screen` | the window image: draw on it only in `draw_hires()` |
| `display_zoom` | window pixels per world pixel in the last frame |
| `to_display(x, y, snap=False)` | world point → window pixel (for `draw_hires`) |
| `camera`, `input` | [section 9](#9-camera), [section 10](#10-input) |
| `scene` | the active scene |
| `hit_stop(seconds)` | freezes the action for a moment, for impact (prefer the game's `fx.hit_stop`, [section 18](#18-game-helper-modules)) |
| `has_input(scene)` | `False` while a modal menu (inventory, shop, pause) has the input |
| `show_overlay(name)`, `hide_overlay(name)`, `is_overlay_open(name)` | the game's menus by scene name (`inventory`, `map`, `pause`...) |

## 9. Camera

`game.camera`:

| Method / attribute | Does |
|---|---|
| `shake(intensity=8, duration=0.3, decay=True, axis='both', frequency=None)` | shakes the view (use `fx.shake(camera, ...)` instead: it respects the player's "screen shake" option) |
| `flash(color='white', duration=0.25, intensity=1.0)` | flashes the screen |
| `zoom` | current zoom (window pixels per world pixel) |
| `screen_to_world(sx, sy)`, `world_to_screen(wx, wy)` | conversions |
| `view_rect()` | `(x, y, w, h)` of the world area on screen |
| `is_point_visible(x, y, margin=0)`, `is_rect_visible(x, y, w, h, margin=0)` | visibility tests |

## 10. Input

`game.input`. Key names are the backend's names: `'a'`, `'space'`, `'left shift'`, `'left ctrl'`, `'escape'`... Mouse buttons: 1 = left, 2 = middle, 3 = right.

| Method / attribute | True when |
|---|---|
| `key(*names)` | any of the keys is held |
| `key_pressed(*names)` / `key_released(*names)` | it went down / up this frame |
| `axis(negative, positive)` | -1, 0 or 1 (e.g. `axis('a', 'd')`) |
| `mouse(button=1)`, `mouse_pressed(button)`, `mouse_released(button)` | mouse buttons |
| `mouse_x`, `mouse_y` | mouse position in window pixels |
| `mouse_world` | mouse position in world pixels |

- **Use the player's key bindings** instead of fixed keys: `config.CONTROLS['jump']` is the list of keys bound to jumping. For example, `game.input.key(*config.CONTROLS['jump'])`.
- Check `game.has_input(scene)` so you don't react while a menu is open.

## 11. The world: TileMap and World

`scene.world` is the game's `World`, built on the engine's `TileMap`. A tile holds a **block number** (`content.blocks['stone'].num`); `world.EMPTY` (0) is air. Walls (the background layer) are a separate grid.

### Engine methods (TileMap)

| Method | Does |
|---|---|
| `get(tx, ty)` | block number at a tile (`EMPTY` outside the map) |
| `set(tx, ty, num)` | changes a tile. **Always change tiles with `set`**: it updates the drawing, collision, light and liquids, and records the change in the save. |
| `get_wall(tx, ty)`, `set_wall(tx, ty, num)` | the background wall |
| `in_bounds(tx, ty)` | inside the map |
| `is_solid(tx, ty)` | collides |
| `to_tile(x, y)` | world pixels → `(tx, ty)` |
| `tile_rect(tx, ty)`, `tile_center(tx, ty)` | tile → world pixels |
| `rect_hits_solid(x, y, w, h)` | a world rect overlaps a solid block |
| `raycast(x0, y0, x1, y1, hit=None)` | first tile on the line where `hit(tx, ty)` is true (default: solid), or `None` |
| `track(obj, radius=None)` | builds collision around a physics object ([section 4](#4-gameobject)) |
| `cols`, `rows` | map size in tiles |

### Game methods (World)

| Method | Does |
|---|---|
| `block_at(tx, ty)` | the block's definition (with its JSON fields and tags), or `None` for air |
| `can_break(tx, ty)` | the block can be broken now (respects unbreakable blocks, boss locks and protected arena decor) |
| `break_block(tx, ty, player=None, drops=True)` | breaks a block with its drops, particles and sound |
| `depth_at(tx, ty)`, `biome_at(ty)`, `zone_at(tx, ty)` | depth below the surface, biome definition, zone (`'cave'`, `'dungeon'`, `'mineshaft'`...) |

In multiplayer only the host changes the world ([section 19](#19-multiplayer-lan-rules-for-mod-code)).

## 12. Lighting

The cave is dark; light comes from:

- **An object's `light` attribute.** Give any object a dict and the engine reads it every frame, so you can change it live (fade it, change its color):

  ```python
  self.light = dict(radius=120, color=(255, 200, 140), intensity=1.0, flicker=0.1, falloff=2, offset=(0, 0))
  ```

  - `radius` is in world pixels.
  - `intensity`: 1 = full color at the center.
  - `flicker`: 0..1, how much the radius wobbles.
  - `falloff`: 1 = fades evenly; higher = bright only near the center.
  - `offset`: from the object's center.
  - Set `self.light = None` to turn it off.

- **Fixed lights:**
  - `light = scene.lighting.add(x, y, radius=64, color=(255, 255, 255), intensity=1.0, flicker=0.0)` returns the dict, so you can move or change it.
  - `scene.lighting.remove(light)` takes it away.

- **Blocks** with `"light"` in their JSON, like torches and glowing ores.

`scene.lighting.color_at(x, y)` gives the `(r, g, b)` light at a world point in the last frame. Use it to darken what you draw in `draw_hires()`, which is drawn after the lighting.

**Fog.** Caves also have `scene.fog`, an engine `Fog`: layers of drifting noise drawn over the world after the lighting, cleared wherever the light shines (it follows the light map, so your lights clear it with no extra work). The game sets its color per biome (`data/biomes/<id>.json > fog.color`; the density and the rest are the same everywhere, in `config.json > fog`), and the player can turn it off in Options. Don't draw it yourself; if you need to, read or change `scene.fog.color` / `scene.fog.density` (they can change every frame).

## 13. Particles

`scene.particles` is the game's emitter. It respects the player's particle options.

- **`play(name, x, y, count=None, color=None, **overrides)`** emits a named effect from `data/particles/<name>.json`. Your mod can add its own particle JSON files. With `color` and a preset that has `shades`, the particles take shades of that color.
- **`emit(count=12, x=None, y=None, **params)`** emits with raw parameters, no preset needed. The parameters are the same ones a particle JSON uses:
  - ranges (`(min, max)`): `speed` (px/s), `angle` (degrees), `life` (s), `size` (half-width in world pixels), `rotation`, `spin`;
  - `colors` (list of colors), `gravity` (px/s²), `drag`;
  - `shrink`, `fade` (true/false);
  - `shape` (`'square'` matches the pixel-art style);
  - `spread` (random offset of the spawn point, in pixels).

## 14. Drawing: draw() and draw_hires()

A `Sprite` draws itself. Write a drawing hook only for custom visuals.

- **`draw()`** runs at world resolution, before the camera zoom and the lighting. Your pixels line up with the world's and are darkened by the lighting automatically. Draw images on the world surface with the game's `pixel_fx.blit(game, surf, wx, wy)` ([section 18](#18-game-helper-modules)), or prefer making it a `Sprite`.
- **`draw_hires()`** runs after the world is scaled up by the zoom, on `game.screen` in window pixels.
  - Use it for sprites that rotate: rotating a tiny image at world resolution breaks its pixels.
  - Place things with `game.to_display(x, y, snap=True)` and size them with `game.display_zoom`.
  - The lighting is **not** applied: multiply by `scene.lighting.color_at(x, y)`.
  - The game's `art.blit_rotated(scene, surface, scale, x, y, angle)` does all of that for you. `scale` is world pixels per image pixel, so `self.width / surface.get_width()` keeps the hitbox size. Set `self.image_alpha = 0` so the normal draw doesn't show too.
- **Shapes for effects** (rings, discs, lines, small sprites from text patterns) come from `src/pixel_fx.py`. They are built in art pixels and blitted on the world grid, so they look like the rest of the game.

## 15. Timers and tweens

- `obj.after(delay, fn, *args)` runs `fn` once after `delay` seconds. `obj.every(delay, fn, *args)` runs it repeatedly. Both return a timer with `cancel()`.
  - Timers belong to the scene: **they still fire after the object is destroyed.** Check `self.destroyed` in the callback, or cancel the timer in `on_destroy()`.
  - Timers count game time, so they stop while paused.
- `obj.tween(duration, ease='linear', on_complete=None, delay=0.0, **props)` animates numeric attributes. For example, `obj.tween(0.5, ease='ease_out', image_alpha=0)`.
  - Easings: `linear`, `ease_in`, `ease_out`, `ease_in_out`, `cubic_in`, `cubic_out`, `sine_in_out`, `back_out`, `elastic_out`, `bounce_out`.
  - `scene.cancel_tweens(obj)` stops them.

## 16. Backend facades: gfx, mixer, system

Use these instead of pygame.

**`engine.gfx`** (images):

- `new((w, h), alpha=True)` creates an empty image.
- `load(path)` loads a file. Prefer the game's `art.image`: it caches images and searches your mod's assets.
- `scale(img, (w, h))` (sharp pixels), `scale_by(img, k)`, `flip(img, flip_x, flip_y)`, `rotate(img, degrees)`.
- `rect(img, color, (x, y, w, h), width=0)`, `polygon`, `line`, `lines`, `circle`: draw **inside an image you build in art pixels**, never smooth shapes on the window.
- `silhouette(img, color)` makes a one-color copy.
- `pixels_rgb(img)` and `pixels_alpha(img)` are numpy views to edit pixels: delete them when done.
- `prepare(img)` converts an image for fast drawing.
- Constants: `Rect`, `BLEND_ADD`, `BLEND_MULT`.
- Images have `get_width()`, `get_height()`, `get_size()`, `copy()`, `fill(color)`, `blit(src, (x, y))`, `set_alpha(a)`.

**`engine.mixer`** (low-level sound): `ready()`, `load_sound(source)`, `channel(i)`. Prefer the game's `audio.play` ([section 18](#18-game-helper-modules)): it handles volume options, positional panning and the cave echo.

**`engine.system`**: `ticks()` (ms since start), `get_clipboard()` / `set_clipboard(text)` (Unicode on every OS).

**`engine.jobs`** (work on threads): `jobs.run(func, *args, on_done=callback)` runs something slow without freezing the game (`callback(result)` is called later, on the main thread); `jobs.map(func, items)` spreads a list over the threads and waits. Python runs one thread's Python code at a time, so this only goes faster for work done in C (numpy, zlib, reading files). The function must not draw, play sounds nor change game objects: give it its own data (a copy, a seed).

**Events** that hooks such as `key_down(event, key)` or `mouse_down(event, key)` receive are `engine.Event`, the same on every backend: `event.key` is the key's name (`'a'`, `'left shift'`, the same as `key`), plus `event.pos`, `event.button`, `event.unicode` and `event.y` (mouse wheel). The window itself (`engine.window`) is the engine's business: mods don't need it.

## 17. Utilities

From `engine`:

- **Numbers:** `clamp(v, lo, hi)`, `lerp(a, b, t)`, `sign(v)`, `move_towards(current, target, max_delta)`.
- **Objects:** `get_distance(a, b)` and `get_center_distance(a, b)` (between objects), `angle_to(a, b)` (degrees, center to center), `is_collide(a, b)`, `point_in(px, py, obj)`.
- **Colors:** `to_color(c)` turns a name, a list or a tuple into an RGBA tuple.
- **Pathfinding:** `find_path(start, goal, neighbors, heuristic=None, max_nodes=2000)` is an A* search over any hashable nodes, usually `(tx, ty)` tiles.
  - `neighbors(node)` yields `(next_node, cost)` pairs, so you decide how things move.
  - It returns the list of nodes from start to goal, or `None`.
  - The game's enemy classes already plan paths with it; subclass them when you can.

## 18. Game helper modules

These are game modules, not engine ones. Scripts use them all the time, and they are stable for mods:

| Module | Useful functions |
|---|---|
| `src.config` | `TILE`, `GRAVITY`, `CONTROLS` (key bindings), and the values of `data/config.json` |
| `src.content` | `content.items[id]`, `content.blocks[id]` (`.num` for the tile number), `content.entities[id]`, `content.entities.create(def_id, x, y, world=..., **kw)`, `registry.tagged(tag)`, `definition.has_tag(tag)` |
| `src.art` | `image(path)` (cached; mod assets first), `tint_surface(img, color, mix)`, `outlined(img, color)`, `entity_custom_image(definition, img)` (runs the `on_image` hook), `blit_rotated(...)` ([section 14](#14-drawing-draw-and-draw_hires)) |
| `src.audio` | `play(sound_id, x=None, y=None, gain=1.0)` (positional when given x, y), `play_for(definition, event, x, y)` (the sound the definition's `"sounds"` maps to that event) |
| `src.fx` | `shake(camera, intensity=..., duration=...)` and `hit_stop(game, seconds)`, which respect the player's options |
| `src.pixel_fx` | `ring`, `disc`, `pattern`, `line`, `canvas`, `blit`, `blit_centered`: pixel-art effect shapes |
| `src.lang` | `t('key', **values)`: every visible text, with the key in your mod's `data/languages/<code>.json` |
| `src.hooks` | the global event bus (MODDING.md) |

## 19. Multiplayer (LAN) rules for mod code

In LAN, the **host** simulates the world, the creatures, the projectiles and the drops. Each client simulates only its own player.

- **Anything that changes the world** must check `scene.is_net_client()`. The host does it directly; a client asks the host. Changing the world includes breaking or placing blocks, spawning entities, throwing things and dropping items. The base game's item scripts (`src/items/throwable.py`, `placeable.py`) show the pattern. Your item can reuse them (`"script": ["throwable", "your_item"]`) so you get this for free.
- **Use `scene.all_players()` / `scene.nearest_player(x, y)`**, never just `scene.player`, for AI, triggers and area effects.
- **Drops:** always `scene.add_drop(...)`.
- **Sounds:** `scene.play_sound(...)` for sounds of things only the host simulates.
- **Entities seen by other players** need a tag from `config.json > net.sync_tags`: `thrown` (projectiles), `enemy`, `projectile`... Clients draw a copy that shows the entity's image, position and rotation. Custom attributes such as a `light` are not copied.
- **Mods are per world:** the clients download the host's mods when they join, so everyone runs the same scripts.

## 20. Making a new entity, step by step

This follows `mods/signal_flare/`:

1. **Entity JSON** `data/entities/thrown_signal_flare.json`. Give it:
   - `"class": "SignalFlare"` and `"script": "signal_flare"`;
   - `"tags": ["thrown", ...]`;
   - an `"image"`, a `"size"`;
   - every tunable value (speeds, times, light, particles, sounds).
2. **Entity script** `src/entities/signal_flare.py` with `class SignalFlare(Sprite)`.
   - The game creates it as `SignalFlare(definition, x, y, **kwargs)`, where the throwable script passes `world=`, `velocity=` and `owner=`.
   - Read your values from `definition`.
   - Move it in `update()` with `self.dt`; collide with `world.rect_hits_solid`.
   - Light it with `self.light`, emit with `scene.particles`, draw it rotated in `draw_hires()`, and finish with `destroy()`.
3. **Item JSON** `data/items/signal_flare.json`:
   - `"throws": {"entity": "thrown_signal_flare", ...}`;
   - `"script": ["throwable", "signal_flare"]`, which reuses the base throwing logic (aim, trajectory preview, multiplayer, consuming the item);
   - an optional item script for `on_image` / `desc_values`.
4. **Texts** in `data/languages/en.json` (and other languages).
5. **Make it obtainable:** a patch in `data/patches/entities/seller.json` puts it in the cave merchant's stock.

To try it, enable the mod for a world in **Saves → Mods**.
