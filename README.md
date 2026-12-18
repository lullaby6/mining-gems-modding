# Modding Mining Gems

Mods live in the `mods/` folder next to the game executable (or in the project root when running from source). Each mod is its own folder with a `mod.json` file at the top.

Reference repository: https://github.com/lullaby6/mining-gems-modding — browse all vanilla `data/` configs, `src/` scripts, example mods, language files, and asset/sound paths to see how base game features work.

> Note: LAN multiplayer does not support mods yet. Hosting or joining a LAN game always runs with mods disabled.

## Folder layout

```text
mods/
  my_mod/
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
      items/
      blocks/
      entities/
      liquids/
    assets/
      images/
      sounds/
```

Only `mod.json` is required. Create the rest of the folders as you need them.

## mod.json

```json
{
    "name": "Bloody Dagger",
    "author": "YourName",
    "version": "1.0.0",
    "game_version": "0.0.10",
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
    "sounds": {"swing": "swing", "hit": "hit", "pickup": "pickup"}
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
                            {"item": "bloody_dagger", "count": 1, "price": [14, 20], "max": 1}
                        ]
                    }
                ]
            }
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

### Useful hooks

- **Items**:
  - `on_image(item, surface)` -> return a modified `pygame.Surface` (e.g. using `art.tint_surface(surface, (220, 34, 34), 0.8)`).
  - `on_hit(item, attacker, target, damage, crit)` -> runs when a melee hit lands.
  - `on_use(item, player)` / `on_primary(item, player)` / `on_select(item, player, slot)` / `trajectory_spec(item, player)`.
  - `on_charm_update(item, player, dt)` / `on_charm_damaged(item, player, amount)` / `charm_overlay(item, player)` -> charm hooks.
- **Entities & projectiles**:
  - `on_image(entity_def, surface)` -> modify the entity sprite in code.
  - `on_hit(entity_def, projectile, target, damage, crit)` -> runs when an `Arrow` projectile hits a target.
- **Blocks**:
  - `on_tick`, `on_mined`, `on_placed`, `on_overlap`, `on_ceiling_hit`, `on_land_hit`, `on_land_damage`, `mine_rate`.
- **Liquids**:
  - `on_entity_touch(liquid, entity, dt)`, `on_item_touch(liquid, drop)`, `on_wet_block(liquid, world, tx, ty, block)`, `on_contact(liquid, liquids, tx, ty, ox, oy, other)`.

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
- `mods/polish_lang/`: a pure language-pack mod that adds full Polish (`Polski`) translations to **Options -> Language**.
