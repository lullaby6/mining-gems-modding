# Modding Mining Gems

A mod adds or changes blocks, items, creatures, biomes, sounds, images and languages, using only JSON files, PNG images and sound files. There's no programming: you combine the behaviours that the game already has, and write your own [scripts](SCRIPTING.md) in JSON: when something happens, do this.

- [Quick start](#quick-start)
- [Folders](#folders)
- [mod.json](#modjson)
- [Turning mods on](#turning-mods-on)
- [Adding content](#adding-content)
- [Patching the game](#patching-the-game)
- [Images](#images)
- [Sounds](#sounds)
- [Languages](#languages)
- [Behaviours](#behaviours)
- [Scripts](#scripts)
- [Testing and fixing mistakes](#testing-and-fixing-mistakes)
- [Multiplayer](#multiplayer)
- [What a mod can't do](#what-a-mod-cant-do)
- [Sharing your mods](#sharing-your-mods)

Every file of the game is written the same way as yours, so the best reference is [data/](data): find something similar to what you want, copy it, and change it.

## Quick start

1. Open the `mods` folder, next to the game's executable. Create it if it isn't there.
2. Inside, create a folder for your mod, for example `my_mod`.
3. Create `mods/my_mod/mod.json`:

```json
{
  "name": "My Mod",
  "author": "Your name",
  "version": "1.0.0",
  "game_version": "0.0.*",
  "description": "Sharper daggers."
}
```

4. Create `mods/my_mod/data/patches/items/dagger.json`:

```json
{
  "damage": 5
}
```

5. Start the game and create a new world. The dagger does 5 of damage there.

## Folders

```text
mods/
  my_mod/
    mod.json                 required
    data/
      items/  blocks/  entities/  liquids/  biomes/  structures/
      loot/  particles/  potion_effects/  rigs/
      sounds/                sound definitions
      languages/             texts
      patches/<kind>/        changes to things that already exist
    scripts/                 when, if and do: see SCRIPTING.md
    assets/
      images/
      sounds/
  another_mod.zip            the same, packed
```

- The name of the folder is the **id** of the mod. Worlds remember it, so don't rename it after publishing. It can have letters, digits, spaces, `.`, `-` and `_`.
- A mod can also be a **`.zip`** with those files at its root, or inside a single folder. Its id is the name of the `.zip`. A folder and a `.zip` with the same name are the same mod for a world; if both are there, the game uses the folder.
- Only `.json`, `.png`, `.ogg`, `.wav` and `.mp3` files are used. A mod can take up to 256 MB unpacked, and up to 64 MB packed to be shared in multiplayer.

## mod.json

| Key | What it is |
|---|---|
| `name`, `author`, `version`, `description` | What the Mods screen shows |
| `game_version` | The versions of the game it works with |

`game_version` is a version (`"0.0.28"`), a list of them (`["0.0.28", "0.0.29"]`), or a start followed by `*`: `"0.0.*"` is any version that starts with `0.0.`, and `"*"` is all of them. The version of the game is in the corner of the main menu.

A mod for another version can't be turned on. Use `*` for languages and small changes. For big mods, list the versions you tried.

## Turning mods on

- **Mods**, in the main menu, shows what's installed. **Reload** looks at the folder again.
- **Each world has its own mods.** In **Saves**, the mods button of a slot turns them on and off. A new world starts with all of them on.
- Changing the mods of a world that already exists can break it: blocks and items of a mod that's off are lost.
- Mods that only have languages are always on, in every world.

## Adding content

A file in `data/<kind>/` adds one thing. Its **id** is the name of the file, and it must not be one that the game or another mod uses, unless you want to replace it. A good habit is to start your ids with the name of your mod.

These are the keys that every file of a kind needs. The game checks them when the mod is turned on:

| Kind | Required keys |
|---|---|
| `items` | `name`, `category`, `image`, `tags` |
| `blocks` | `name`, `image`, `solid`, `breakable`, `particle_color`, `sounds`, `tags` |
| `entities` | `class`, `script`, `size`, `tags` |
| `potion_effects` | `name`, `description`, `color`, `duration`, `tags` |
| `loot` | `rolls`, `entries`, `tags` |
| `particles` | `count`, `life`, `speed`, `angle` |
| `structures` | `script`, `stage`, `tags` |
| `biomes`, `liquids`, `rigs` | Many: start from a copy of one of the game |

**Tags** matter: the game asks for them instead of asking for ids. An item with the `charm` tag can come out of any chest that gives charms, and a creature with `enemy` is hunted by the miners you hire.

The next examples are parts of one mod. You can copy them as they are.

### A weapon

`mods/my_mod/data/items/jade_blade.json`:

```json
{
  "id": "jade_blade",
  "name": "items.jade_blade",
  "description": "items.jade_blade.description",
  "tags": ["weapon", "rare", "usable", "melee"],
  "image": "item/iron_sword.png",
  "category": "weapon",
  "rarity": "rare",
  "stack": 1,
  "held_scale": 1.5,
  "tool": "sword",
  "mining_speed": 0.4,
  "damage": 4,
  "knockback": [180, 120],
  "attack_cooldown": 0.35,
  "swing_time": 0.18,
  "attack": {
    "reach": 3.2,
    "cone": 50,
    "slash": "particle/long_slash.png",
    "slash_angle": 0,
    "slash_life": 0.16
  },
  "sounds": {"swing": "swing", "hit": "hit", "pickup": "pickup"}
}
```

Its texts go in the languages. `mods/my_mod/data/languages/en.json`:

```json
{
  "items.jade_blade": "Jade Blade",
  "items.jade_blade.description": "Cut from a single stone.",
  "items.jade": "Jade",
  "blocks.jade_ore": "Jade ore",
  "items.charm_jade": "Jade Charm",
  "items.charm_jade.description": "You mine {percent}% faster."
}
```

### An ore

The block says where it appears, with `veins`. `mods/my_mod/data/blocks/jade_ore.json`:

```json
{
  "id": "jade_ore",
  "name": "blocks.jade_ore",
  "tags": ["ore", "gem"],
  "image": "block/stone.png",
  "overlay": "block/emerald.png",
  "flip": "none",
  "solid": true,
  "breakable": true,
  "mine_time": 0.6,
  "drops": {"item": "jade", "count": [1, 2], "bonus_chance": 0, "bonus_count": 1},
  "particle_color": [90, 200, 140],
  "break_particles": ["gem_shards", "debris"],
  "mine_particles": "mining_chips",
  "mine_particle_interval": 0.07,
  "veins": {
    "per_1000_exposed": 6,
    "size": [2, 5],
    "depth": [0, 1000],
    "max_depth": 2,
    "replace": ["stone"]
  },
  "sounds": {"step": "step_stone", "mine": "mine_ore", "break": "break_gem"}
}
```

`depth` is in blocks from the surface, and `replace` says which blocks the ore takes the place of: each biome has its own stone.

What it drops is an item. `mods/my_mod/data/items/jade.json`:

```json
{
  "id": "jade",
  "name": "items.jade",
  "tags": ["ore", "sellable", "gem"],
  "category": "ore",
  "image": ["block/stone.png", "block/emerald.png", "block/block_outline.png"],
  "stack": 999,
  "particle_color": [90, 200, 140],
  "sounds": {"pickup": "pickup_gem"}
}
```

### A charm, with numbers in its description

`mods/my_mod/data/items/charm_jade.json`:

```json
{
  "id": "charm_jade",
  "name": "items.charm_jade",
  "description": "items.charm_jade.description",
  "tags": ["charm", "rare", "mining"],
  "category": "charm",
  "rarity": "rare",
  "image": "item/charm/pick.png",
  "stack": 1,
  "held_scale": 1.15,
  "particle_color": [90, 200, 140],
  "charm": {"mining_speed": 1.25},
  "script": "charm",
  "sounds": {"pickup": "pickup_gem"},
  "desc_vars": {"percent": ["pct", "charm.mining_speed"]},
  "tooltip_stats": [
    ["held.mod.mining_speed", {"percent": ["pct", "charm.mining_speed"]}]
  ]
}
```

`desc_vars` fills the `{names}` of the description, and `tooltip_stats` adds lines to the tooltip: the key of a text and its values. A value is one of these:

| Value | Result |
|---|---|
| `"charm.mining_speed"` | The number at that path of the same file |
| `["pct", path]` | How much more than 1 it is, as a percentage: 1.25 → 25 |
| `["chance_pct", path]` | A chance as a percentage: 0.1 → 10 |
| `["keys", "charm_activate"]` | The keys of an action |

### Creatures

Copy a creature from [data/entities/](data/entities) and change it: `health`, `damage`, `size`, `image`, `light`, its `sounds`, and its `ai`. `class` and `script` choose how it moves, and have to go together as in the file you copied. `spawn` says how many there are, how far and how deep they appear. A creature that only appears in some biomes names them in `spawn.biomes`, like [red_mushroom.json](data/entities/red_mushroom.json).

### Potions

A potion is two files: an item with `"script": "potion"` and `"effect": "<id>"`, and the effect in `data/potion_effects/`. See [potion_rage.json](data/items/potion_rage.json) and [rage.json](data/potion_effects/rage.json).

- `color` tints the bottle and the particles of whoever drinks it.
- `duration` is in seconds; 0 is for effects that happen at once.
- `modifiers` multiply what the player has, such as `mining_speed`, `run_speed`, `jump_height`, `crit_chance`, `light_radius` or `damage_taken`. In the description, `{percent}` is the biggest one.

## Patching the game

To change something without copying its whole file, put only what changes in `data/patches/<kind>/<id>.json`:

- An object changes only the keys that you write.
- A **list is added** after the one that's there.
- Any other value takes the place of the old one.

A patch can't remove things or shorten a list. For that, replace the whole file with one of yours in `data/<kind>/`. Prefer patches when you can: several mods can patch the same file, but only one can replace it.

The merchant buys what `trade.buys` says and sells what `trade.stock` says. `mods/my_mod/data/patches/entities/seller.json`:

```json
{
  "trade": {
    "buys": {
      "jade": {"price": 1, "lot": 8}
    },
    "stock": {
      "cave": {
        "random": [
          {
            "weight": 2,
            "offers": [
              {"item": "jade_blade", "count": 1, "price": [14, 18], "max": 1}
            ]
          }
        ]
      }
    }
  }
}
```

`lot` is how many of them he wants for that price. A pair of numbers, such as `[14, 18]`, is a value between the two, chosen every time. Wherever the game takes a pair, a single number also works: `"count": 1` is the same as `"count": [1, 1]`.

Chests work the same way. `mods/my_mod/data/patches/loot/chest.json`:

```json
{
  "entries": [
    {"item": "jade", "weight": 8, "count": [1, 3]}
  ]
}
```

**Order:** mods change the game in alphabetical order of their ids. If two of them change the same value, the last one wins.

## Images

Put them in `assets/images/`, and name them in the JSON by their path from there: `assets/images/item/jade_blade.png` is `"image": "item/jade_blade.png"`. An image with the same path as one of the game takes its place, so a texture pack only needs images.

- Blocks are 16 × 16 pixels, and items 8 × 8. Creatures can be any size.
- A list of images draws one over another, as in the jade above.

## Sounds

Put the files in `assets/sounds/`, and describe them in `data/sounds/<any name>.json`:

```json
{
  "jade_swing": {
    "files": ["my_mod/swing_1.ogg", "my_mod/swing_2.ogg"],
    "volume": 0.4,
    "pitch": 1.1,
    "cooldown": 0.05,
    "max_instances": 2
  }
}
```

Then use the name in any `sounds`: `"sounds": {"swing": "jade_swing"}`. With several files, one is chosen every time. Using the name of a sound of the game replaces it. The sounds of the game are in [data/sounds/](data/sounds).

## Languages

Texts go in `data/languages/<code>.json`. English is used for whatever a language doesn't have, so always write `en.json`.

To add a **new language**, the file needs a `"language"` key with its own name:

```json
{
  "language": "Polski",
  "menu.continue": "Kontynuuj",
  "menu.options": "Opcje"
}
```

It shows up in Options → Language after restarting the game, or after **Reload** in the Mods screen. [mods/polish_lang/](mods/polish_lang) is a complete example, with every text of the game. To make your own:

1. Copy that folder, change its name, and edit `mod.json`.
2. Copy [data/languages/en.json](data/languages/en.json) over the texts, with the code of your language as its name (`cs.json`, `tr.json`...).
3. Add `"language"` and translate. Leave the `{names}` between braces as they are: the game puts a value there.

The pixel font has the letters of western Europe and Cyrillic. The game builds other Latin letters with accents, such as `ł`, `ğ` or `ő`. Languages with another alphabet may show `?`.

## Behaviours

`script` names what something does, and it can be a list to combine several: `"script": ["placeable", "throwable"]`. Each one reads its own keys, so look at a file of the game that uses it.

| Kind | Scripts |
|---|---|
| `items` | `placeable`, `throwable`, `ranged`, `boomerang`, `potion`, `charm`, `grappling_hook`, `map`, `whistle`, `waystone`, `hearth` |
| `blocks` | `bouncy`, `slow`, `spike`, `prick`, `fast_break`, `unstable_drop`, `arrow_trap`, `wake`, `waystone`, `temple_chest` |
| `liquids` | `burn`, `contact`, `cure`, `wash` |
| `potion_effects` | `bounce`, `poison`, `burning`, `thorns` |

Weapons don't need one: `attack` and `damage` are enough. Creatures and structures use the script of the one you copied.

## Scripts

`scripts`, with an *s*, is for what you make yourself. A script says when something happens, if some things are true, and what to do then. This one, in the key `scripts` of a weapon, poisons one of every four times:

```json
"scripts": [
  {
    "on": "hit",
    "chance": 0.25,
    "do": [
      {"effect": "apply", "to": "target", "id": "poison", "time": 4},
      {"effect": "particles", "at": "target", "id": "poison_burst"}
    ]
  }
]
```

There are more than 60 triggers, 50 conditions and 70 effects, and a script can be a file of `scripts/` to use it in many things. [SCRIPTING.md](SCRIPTING.md) explains them all, and [examples/script_examples/](examples/script_examples) is a mod that you can copy to `mods/` to try them.

## Mods to learn from

They are in [mods/](mods), each one with its own images, sounds and texts. Copy one and change it.

| Mod | What it adds | What it teaches |
|---|---|---|
| [katana](mods/katana) | A slow, strong sword that dashes with right click | A weapon with an ability and a cooldown |
| [geysers](mods/geysers) | Blocks in the ground of the caves that throw everything up | A block that appears in the world and does something by itself |
| [fire_arrows](mods/fire_arrows) | Arrows that set enemies on fire | Ammunition for the weapons of the game |
| [wisp_charm](mods/wisp_charm) | A charm that leaves orbs of light in the dark | A charm that places blocks |
| [bounty_charm](mods/bounty_charm) | A charm that sometimes pays a coin for a kill | The shortest script |
| [lodestones](mods/lodestones) | A living magnet that pulls you and gives a shock | A new enemy, with its animations |
| [polish_lang](mods/polish_lang) | Polish | A language |

**Ammunition:** a weapon that shoots has `ammos` in its `shoots`, a list of `{"item": ..., "entity": ...}`. The first one that the player carries is shot, before the usual arrows. [mods/fire_arrows/data/patches/](mods/fire_arrows/data/patches) adds one to the bow and the crossbow.

## Testing and fixing mistakes

- When a world opens, the game checks its mods: missing keys, values of the wrong type, and names of things that don't exist. If something is wrong it goes back to the menu and says where, for example `items/jade_blade: "damage" is a text, not a number`.
- A mod whose files can't be read shows up as incompatible, with the reason, in the Mods screen.
- After changing your files, go back to the main menu and open the world again. There's no need to restart. **Reload**, in the Mods screen, looks at the folder again: it says what's new, updated or removed, and new languages are ready at once.
- An image that isn't found is drawn as a flat color.
- To try something quickly, use `/spawn` and `/structure` in the chat of a multiplayer game that you host.

## Multiplayer

Everyone plays with the mods of the host. Whoever joins without them is asked to download them; the copies stay in `lan_mods/`, and the Mods screen can install or delete them. Mods have no code: their scripts can only do what [SCRIPTING.md](SCRIPTING.md) lists, inside of the game. Languages aren't shared: each player has their own.

A dedicated server uses the mods of its world. To choose others, start it with `-mods my_mod,another_mod`, or with `-mods none`.

## What a mod can't do

- Run code: scripts are only JSON, and can't reach your files or the internet.
- Change the settings of the game (`data/config.json`) or its interface (`data/ui/`).
- Add a trigger, a condition or an effect that doesn't exist, or a new way for a creature to move.

## Sharing your mods

You can create mods and share them for free, and they can include modified copies of the game's data, texts and images. You can't sell them or present them as official. The sounds, fonts and icons made by other people have their own licenses: they're listed in [CREDITS.md](CREDITS.md). The full terms are in section 3 of the [LICENSE](LICENSE).
