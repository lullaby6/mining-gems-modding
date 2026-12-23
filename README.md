# Modding Mining Gems

Mods live in the `mods/` folder next to the game executable (or in the project root when running from source). Each mod can be either:

- a **folder** containing a `mod.json` file (e.g. `mods/bloody_dagger/mod.json`), or
- a **`.zip` archive** containing `mod.json` (e.g. `mods/bloody_dagger.zip`).

Reference repository: https://github.com/lullaby6/mining-gems-modding — browse all vanilla `data/` configs, `src/` scripts, example mods, language files, and asset/sound paths to see how base game features work.

Engine reference: [ENGINE.md](ENGINE.md) documents the part of the game's engine that mod scripts use (`GameObject`, `Sprite`, scene, camera, input, world/tiles, lighting, particles, drawing, timers, the `engine.gfx` / `mixer` / `system` facades). The engine's source is not public, but it ships inside the game, so mods can `import engine`.

> Note: in LAN multiplayer everyone plays with the host world's gameplay mods. A player who lacks a mod (or has a different version) is asked to download it when joining; downloads go to `lan_mods/` and can be installed or deleted from the Mods browser. Language packs are not synced. Mods may contain Python scripts, so players only download them from hosts they trust.

## Folder or `.zip` layout

```text
mods/
  my_mod/                     # unzipped folder
    mod.json
    data/
      items/
      blocks/
      entities/
      liquids/
      biomes/
      structures/
      particles/
      loot/
      potion_effects/
      languages/
      sounds/
      patches/
        entities/
          seller.json
    src/
      mod.py
      items/
      blocks/
      entities/
      liquids/
      potion_effects/
    assets/
      images/
      sounds/
  bloody_dagger.zip           # or packaged directly as a .zip
    mod.json
    data/...
    src/...
    assets/...
```

Only `mod.json` is required. Create the rest of the folders as you need them.

### Packaging as a `.zip`

Players can drop a `.zip` file straight into `mods/` without extracting it — JSON definitions, patches, languages, Python scripts, PNG images, and sounds/music are all read directly from the archive:

- **Direct root**: `bloody_dagger.zip` containing `mod.json`, `data/`, `src/`, `assets/` at the top level.
- **Single wrapper folder**: `bloody_dagger.zip` containing `bloody_dagger/mod.json`, `bloody_dagger/data/`, etc. (what Windows/macOS produce when you right-click a mod folder and compress it).
- **Mod ID & save compatibility**: a `.zip` mod's ID is its filename without `.zip` (so `mods/bloody_dagger.zip` has ID `bloody_dagger`, matching `mods/bloody_dagger/`). Switching between a folder and a `.zip` with the same name keeps existing saves compatible.
- **Priority**: if both a folder (`mods/bloody_dagger/`) and a `.zip` (`mods/bloody_dagger.zip`) exist at the same time, the unzipped folder takes precedence.

## mod.json

```json
{
  "name": "Bloody Dagger",
  "author": "YourName",
  "version": "1.0.0",
  "game_version": "0.0.21",
  "description": "Adds a crimson dagger that can make enemies bleed."
}
```

- `name`, `author`, `version`, `description`: shown in the Mods menu.
- `game_version`: either a single string (`"0.0.10"`) or a list of supported versions (`["0.0.10", "0.0.11"]`).

If a mod's `game_version` does not match the current game version, it is forced off and cannot be enabled.

## Enabling mods

When at least one mod is installed in `mods/`:

- **Main Menu -> Mods** lets you browse installed mods, search/filter/sort them, and inspect their details and compatibility.
- **Saves -> Mods** (per slot) lets you enable or disable gameplay mods per world. Editing mods on an already-created world shows a warning since missing blocks, items, or entities can break an existing save.
- **Language packs** (mods that add a new `data/languages/<code>.json` with a `"language"` key) are automatically added to **Options -> Language** as long as their `game_version` matches.

## Adding new content

Any `.json` placed under `data/<kind>/` is loaded the same way as base game content. If you reuse an existing file name or `id`, your file replaces the base definition.

Example item (`mods/my_mod/data/items/ruby_blade.json`):

```json
{
  "id": "ruby_blade",
  "name": "items.ruby_blade",
  "description": "items.ruby_blade.description",
  "tags": ["weapon", "rare", "melee"],
  "image": "item/iron_sword.png",
  "category": "weapon",
  "rarity": "rare",
  "stack": 1,
  "held_scale": 1.6,
  "tool": "sword",
  "mining_speed": 0.4,
  "damage": 4,
  "knockback": [180, 120],
  "attack_cooldown": 0.35,
  "swing_time": 0.18,
  "attack": {
    "reach": 2.9,
    "cone": 45,
    "slash": "particle/slash.png",
    "slash_angle": 0,
    "slash_life": 0.16
  },
  "sounds": { "swing": "swing", "hit": "hit", "pickup": "pickup" }
}
```

Add its text under `data/languages/en.json` (and any other language code you want, like `es.json`):

```json
{
  "items": {
    "ruby_blade": "Ruby Blade",
    "ruby_blade.description": "A heavy blade cut from cave ruby."
  }
}
```

`en.json` is loaded first as a fallback, then the active language file overrides any matching keys.

## Patching existing JSON

If you want to add something to an existing definition without copying the whole file, put a partial JSON under `data/patches/<kind>/<id>.json`.

Merge rules:

- Objects are merged recursively.
- Lists are appended to the existing list.
- Strings, numbers, and booleans replace the existing value.

For example, adding a weapon to the cave merchant (`data/patches/entities/seller.json`):

```json
{
  "trade": {
    "stock": {
      "cave": {
        "random": [
          {
            "weight": 2,
            "offers": [
              {
                "item": "bloody_dagger",
                "count": 1,
                "price": [14, 20],
                "max": 1
              }
            ]
          }
        ]
      }
    }
  }
}
```

What the merchant buys from you, and for how much, is one table in the same file, `trade.buys`: `{item id: {"price": coins, "lot": how many for that price}}`. To make your mod's ore sellable, patch it in:

```json
{
  "trade": {
    "buys": {
      "my_ore": {"price": 1, "lot": 8}
    }
  }
}
```

## Scripts

Every content JSON can point to one or more Python scripts via `"script"`:

```json
"script": "bloody_dagger"
```

or a list to combine base scripts with your own:

```json
"script": ["throwable", "bloody_dagger"]
```

Script paths are relative to `src/<kind>/`. The loader checks your mod's `src/` first, then falls back to the base game's `src/`. So `["throwable", "bloody_dagger"]` on an item uses the base game's `throwable` script plus your `mods/bloody_dagger/src/items/bloody_dagger.py`.

If you want to see how any vanilla item, block, liquid, structure, or enemy works, check the base scripts under `src/items/`, `src/blocks/`, `src/liquids/`, `src/entities/`, and `src/world/` in the [modding reference repo](https://github.com/lullaby6/mining-gems-modding).

### Definition hooks (attached via `"script"` in JSON)

- **Items**:
  - `on_image(item, surface)` -> return a modified image (e.g. using `art.tint_surface(surface, (220, 34, 34), 0.8)`). Don't import pygame in mods: draw with the engine's `engine.gfx` facade (`gfx.new`, `gfx.rect`, `gfx.scale`, `gfx.flip`...), so mods keep working if the engine changes backend.
  - `on_hit(item, attacker, target, damage, crit)` -> runs when a melee hit lands.
  - `on_use(item, player)` / `on_primary(item, player)` / `on_select(item, player, slot)` / `trajectory_spec(item, player)`.
  - `on_hotkey(item, player, slot)`: called when the key of the item's `"hotkey"` action is pressed (the map uses `"hotkey": "map"`, M). `slot` is its hotbar slot, or `None` if it's in the main inventory. The action needs a key in `config.json > controls` (add it to `rebindable` to show it in Options).
  - `on_charm_update(item, player, dt)` / `on_charm_damaged(item, player, amount)` / `charm_overlay(item, player)`.
  - `on_charm_activate(item, player)`: the charm key (`charm_activate`, C by default) was pressed; every equipped charm gets it (the Dashmaster dashes).
  - `on_charm_event(item, player, event)`: something happened to the player that a charm may react to; today `'pogo'` (the Dashmaster gives the midair dash back).
  - `desc_values(item)` / `tooltip_stats(item)` -> dynamic tooltip placeholders or extra stat lines (or use declarative `"desc_vars"` and `"tooltip_stats"` directly in item JSON).
- **Entities & projectiles**:
  - `on_image(entity_def, surface)` -> modify the entity sprite in code.
  - `on_hit(entity_def, projectile, target, damage, crit)` -> runs when an `Arrow` projectile hits a target.
- **Blocks**:
  - `on_tick`, `on_mined`, `on_placed`, `on_overlap`, `on_ceiling_hit`, `on_land_hit`, `on_land_damage`, `mine_rate`.
  - `on_interact(block, player, tx, ty)` -> right click on the block within reach (return `True` to consume the click). In LAN a client's click is sent to the host (`block_interact`), which runs the hook with the remote player; change tiles with `world.set` so the change is broadcast. See `src/blocks/waystone.py`.
  - `on_travel(block, player, tx, ty)` -> used by the waystone travel map: teleport `player` next to this block (return `False` if there is no room).
- **Structures** (`data/structures/`, scripts in `src/world/`):
  - `place(d, ctx, rng, count)` -> carve the structure into the biome arrays and return the placed instances; `shift(d, item, offset)` and `spawn_tile(d, world, liquids, item)`.
  - `on_tick(d, scene, dt)` -> runs every frame during play, on the host only (a structure that keeps creatures or state, like the goblin settlements' hives). Keep that state in `scene.structure_runtime[d.id]`.
  - `on_save(d, scene)` -> return JSON data to store with the save; on load it comes back in `scene.structure_saves[d.id]`. See `src/world/goblin_settlement.py` and `src/entities/goblin.py`.
- **Liquids**:
  - `on_entity_touch(liquid, entity, dt)`, `on_item_touch(liquid, drop)`, `on_wet_block(liquid, world, tx, ty, block)`, `on_contact(liquid, liquids, tx, ty, ox, oy, other)`.
- **Potion effects** (`data/potion_effects/`, scripts in `src/potion_effects/`):
  - `on_effect_damaged(effect, player, amount)` -> the player who has the effect took damage (see `src/potion_effects/thorns.py`).
  - `on_effect_land(effect, player, height)` -> the player landed after falling `height` blocks (see `src/potion_effects/bounce.py`).
  - `on_effect_update(effect, player, dt)` -> every frame while the player has the effect (see `src/potion_effects/poison.py`).
  - `on_status_tick(effect, creature, dt)` -> a creature that isn't the player got the effect from `src.effects.inflict(target, effect_id, scene)` (a projectile's `hit.effect`): it runs as a status every `status.interval` seconds, tinted with the effect's `tint`.

### Global event hooks (`src/mod.py` + `src.hooks`)

If your mod needs to react to anything in the game — kills, damage, stats, loot rolls, shop trades, world generation, bosses, or custom UI tooltips — add `mods/<your_mod>/src/mod.py` with `on_load(mod)` (and optional `on_unload(mod)`) and subscribe to generic hooks via `src.hooks`:

```python
from src import hooks

def _on_player_kill(player, victim, scene):
    if 'enemy' in victim.tags and player.has_charm('charm_greed'):
        scene.add_drop('coin', victim.center_x, victim.center_y)

def _on_before_damage(ctx, victim):
    # ctx = {'amount', 'source_x', 'knockback', 'crit', 'attacker', 'cancel'}
    return ctx

def on_load(mod):
    hooks.on('player_kill', _on_player_kill)
    hooks.on('before_damage', _on_before_damage, priority=10)
```

All registered listeners are cleared automatically when switching worlds or returning to the menu.

Available global hooks:

- **World & scene**: `world_generated(world, seed)` (always on the main thread, even when the world was generated on a worker thread while the screen faded out; structure scripts, `place` / `shift`, can run on that thread, so they should only work on the arrays they're given; only the biomes near the players are generated at first, the rest later: see `biome_loaded`), `biome_loaded(scene, world, index, biome)` (a biome was generated and put in the world when a player got near it, or came back; `index` in `world.biomes`), `biome_unloaded(scene, world, index, biome)` (every player left it: its rows hold filler until it loads again), `game_start(scene)`, `game_update(scene, dt)`, `entity_spawned(scene, entity)`, `lan_chat(scene, pid, name, text)`, `lan_ping(scene, pid, x, y)` (a co-op pin, world point)
- **Blocks**: `block_mined(scene, block, tx, ty, player)`, `block_placed(scene, block, tx, ty, player)`
- **Combat & entities**: `before_damage(ctx, victim)` _(modify)_, `after_damage(victim, amount, source_x, crit)`, `entity_killed(victim, scene)`, `melee_hit(attacker, item, target, amount, crit)`, `projectile_hit(proj, target, amount, crit)`, `player_parry(player, attacker, scene)` (experimental melee parry: a swing toward an enemy cancelled its blow), `projectile_parried(attacker, projectile, scene)` (a player's swing knocked an enemy arrow away)
- **Player**: `player_update(player, dt)`, `player_jump(player)`, `player_land(player, height)`, `player_pogo(player)`, `player_hurt(player, amount)`, `player_kill(player, victim, scene)`, `player_death(player)`, `player_revived(player, reviver)`, `player_pickup(player, item_id, count)`, `player_stat(value, player, stat)` _(modify: `'damage'`, `'mining_speed'`, `'crit_chance'`, `'invulnerability'`, `'knockback_stun'`, `'recoil'`)_
- **Loot & economy**: `loot_rolled(items, table, depth)` _(modify)_, `shop_stock(offers, seller)` _(modify)_, `shop_buy(player, seller, offer)`, `shop_sell(player, seller, item_id, count, earned)`
- **Bosses & temples**: `boss_start(scene, boss, biome)`, `boss_defeated(scene, boss, biome)`, `temple_start(scene, raid)`, `temple_cleared(scene, raid)`
- **Tooltips**: `item_desc_values(vals, item)` _(modify)_, `item_tooltip(lines, item)` _(modify)_

### Declarative tooltips in item JSON

Items and charms do not need Python just to show numbers in their description or stat lines. Add `"desc_vars"` and `"tooltip_stats"` directly to the item JSON:

```json
"desc_vars": {
    "percent": ["chance_pct", "charm.greed.chance"]
},
"tooltip_stats": [
    ["held.charm_greed", {"percent": ["chance_pct", "charm.greed.chance"]}]
]
```

Supported value specs: a dot-path string (e.g. `"charm.max_health"`), `["pct", path]` (`round((v - 1) * 100)`), `["chance_pct", path]` (`v * 100`), or `["keys", action1, ...]`.

### Potion effects

A potion is an item with `"effect": "<id>"` and `"script": "potion"`; its bottle is tinted with the effect's `color` (`"image": [["item/potion_content.png", "effect"], "item/potion.png"]`). The effect itself is `data/potion_effects/<id>.json`:

```json
{
  "id": "bouncy",
  "name": "effects.bouncy",
  "tags": ["potion", "timed"],
  "description": "effects.bouncy.description",
  "color": [255, 150, 200],
  "duration": 90,
  "grants": ["no_fall_damage"],
  "script": "bounce",
  "bounce": {
    "min_height": 1.5,
    "restitution": 0.7,
    "max_height": 8,
    "squash": [1.25, 0.75]
  }
}
```

- `color`: the bottle, the HUD and the particles that rise from whoever has the effect (each effect on adds its color; teammates see them too).
- `duration` in seconds (0 = instant, like `heal`).
- `modifiers` multiply player stats: `mining_speed`, `damage`, `run_speed`, `light_radius`, `light_intensity`, `jump_height`, `max_fall`, `crit_chance`, `damage_taken` (0.5 = every 1-damage hit has a 50% chance to be ignored).
- `grants`: `no_fall_damage`, `no_drown`.
- `immune`: tags of what can't hurt (`["hot"]` = lava and any liquid tagged `hot`).
- Anything else goes in a script with the effect hooks above. `{percent}` in the description is the first modifier as a percentage.

### Status effects on creatures

Any `Living` creature supports timed statuses with `add_status`:

```python
def _tick(target, st, dt):
    prev_inv = target.invulnerable
    target.damage(1, ignore_invulnerability=True)
    target.invulnerable = prev_inv

def on_hit(item, attacker, target, damage, crit):
    if hasattr(target, 'add_status'):
        target.add_status('bleed', 4.0, speed_mult=0.72, interval=1.0, on_tick=_tick)
```

- `speed_mult` scales movement speed while the status is active (multiple statuses multiply together).
- `interval` and `on_tick(target, state, dt)` run periodic logic.
- `on_end(target, state)` runs when the timer expires.

## Assets and sounds

- Put PNGs in `assets/images/` using the same relative path you reference in JSON (for example `assets/images/item/my_sword.png` -> `"image": "item/my_sword.png"`). Matching a vanilla path overrides the vanilla sprite.
- Put audio files in `assets/sounds/` and register sound keys in `data/sounds/<name>.json`.

## Example mods

- `mods/bloody_dagger/`: adds the Bloody Dagger by reusing `item/dagger.png` with a red tint in Python, adds a chance to inflict bleeding (extra blood particles, slow, and damage over time) on melee and thrown hits, and patches the cave seller so you can buy it in a run.
- `mods/greed_charm/`: adds a custom-sprited charm (`assets/images/item/charms/greed.png`) using `src/mod.py` + the generic `player_kill` hook (`hooks.on('player_kill', ...)`) and declarative `desc_vars` / `tooltip_stats` in JSON so enemies defeated by a player wearing the charm have a small chance to drop an extra coin.
- `mods/signal_flare/`: adds the Signal Flare, a throwable that sticks where it lands and lights up the cave. Its entity (`src/entities/signal_flare.py`) is a `Sprite` built directly on the engine API (own flight, block collision, `light`, particles, `draw_hires`), reuses the base `throwable` script for aiming and multiplayer, and adds its own particle preset in `data/particles/`. See [ENGINE.md](ENGINE.md).
- `mods/polish_lang/`: a pure language-pack mod that adds full Polish (`Polski`) translations to **Options -> Language**.
