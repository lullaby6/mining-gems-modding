# Scripts for Mining Gems

A script says: **when** something happens, **if** some things are true, **do** others. It's JSON, there's nothing to program. Read [MODDING.md](README.md) first: scripts are a part of a mod.

- [Your first script](#your-first-script)
- [Rules](#rules)
- [Where scripts go](#where-scripts-go)
- [Names, and "arrow"](#names-and-arrow)
- [Scripts with parameters](#scripts-with-parameters)
- [Numbers](#numbers)
- [Choosing who and where](#choosing-who-and-where)
- [Changing what's about to happen](#changing-whats-about-to-happen)
- [Multiplayer](#multiplayer)
- [Limits and mistakes](#limits-and-mistakes)
- [Triggers](#triggers) · [Conditions](#conditions) · [Effects](#effects) · [Values](#values) · [Who](#who) · [Where](#where)

The example mods of [mods/](mods) use scripts, except the language. [bounty_charm](mods/bounty_charm) has the shortest one: start there.

## Your first script

`mods/my_mod/scripts/lucky_blows.json` makes some blows of every weapon throw the enemy up and light the place:

```json
{
  "attach": {"items": "weapon"},
  "on": "hit",
  "if": [
    {"condition": "alive", "who": "target"},
    "self.health < self.max_health"
  ],
  "chance": 0.3,
  "do": [
    {"effect": "jump", "to": "target", "height": 2},
    {"effect": "flash", "at": "target", "color": [255, 220, 120]},
    {"effect": "sound", "id": "crit_hit"}
  ]
}
```

## Rules

| Key | What it is |
|---|---|
| `on` | One trigger, or a list: any of them starts it |
| `if` | One condition, or a list: **all** of them have to be true |
| `do` | One effect, or a list: they happen in order |
| `else` | The effects for when the conditions aren't true |
| `chance` | 0.3 is 30% of the times |
| `cooldown` | Seconds before it can happen again, for each one that has it |
| `once` | `true`: only once for each one that has it, until the world is opened again |
| `description` | For you: the game doesn't read it |

A trigger, a condition or an effect is its name alone (`"jump"`), or an object with its parameters (`{"trigger": "tick", "every": 5}`).

Conditions can also be:

- A comparison: `"self.health < 3"`, `"self.coins >= 10 and target.depth > 50"`.
- The opposite: `"!sneaking"`, or `{"not": ...}`.
- Groups: `{"any": [...]}` is true with one of them, and `{"all": [...]}` with all.

A file with several rules puts them in `"rules": [...]`.

## Where scripts go

1. **In a definition**, in its key `scripts`: an item, a block, a creature, a liquid, a potion effect, a biome or a structure. It's a rule, the name of a script, or a list of both. In a patch, they're added to the ones that were there.
2. **In a file** of `scripts/`, that any definition can name: `"scripts": ["venom"]`. Folders work too: `scripts/weapons/venom.json` is `"weapons/venom"`.
3. **In a file with `attach`**, that says who has it, by ids or tags: `{"items": ["weapon", "!bow"], "entities": "enemy"}`. Kinds: `items`, `blocks`, `entities`, `liquids`, `potion_effects`, `biomes`, `structures`. For something that always works, attach it to `{"entities": "player"}`.

Who the script is for is `self`:

| It's in | It works for |
|---|---|
| A creature | That creature. The player is `player` |
| An item | The player that has it in the hand, or wears it if it's a charm |
| A block | Who steps on it, touches it, uses it, mines it or puts it; `random_tick` has no `self` |
| A liquid, a potion effect, a biome | Everyone that's in it, or under it |
| A structure | Who goes in or out of it |
| Something that flies, like an arrow | Who threw it |

## Names, and "arrow"

`script` and `scripts` are different keys, so their names never mix:

- `"script": "arrow"` is a **behaviour of the game**. It's always the one of the game, whatever your files are called.
- `"scripts": ["arrow"]` is a **file**: first `scripts/arrow.json` of your own mod, and then the one of the game, if it has one.

Each file's whole name has the id of its mod: `my_mod:arrow`. Two mods can have an `arrow`, and each one uses its own. To use the one of another mod, write its whole name: `"scripts": ["other_mod:arrow"]`.

## Scripts with parameters

`params` are values that who uses the script can change. `null` means that they have to give it. Write `$name` where the value goes:

```json
{
  "params": {"id": null, "time": 4},
  "on": "hit",
  "do": {"effect": "apply", "id": "$id", "time": "$time"}
}
```

```json
"scripts": [
  {"script": "infect", "id": "poison"},
  {"script": "infect", "id": "burning", "time": 2}
]
```

The effect `run` does the same from inside of another script, without waiting for its triggers: `{"effect": "run", "script": "infect", "id": "poison"}`.

## Numbers

Wherever there's a number, it can be:

- A number: `3`.
- Two, for one between them: `[1, 5]`.
- A text to work out: `"2 + self.depth / 50"`. It can have `+ - * / %`, comparisons, `and`, `or`, `not`, parentheses, the [values](#values) and functions.

`set_var` keeps a number in someone (`self.var.marks`) and `set_world_var` in the world (`world.doors`). The ones of the players and of the world are saved.

## Choosing who and where

**Who** is a name, or an object to choose better:

```json
{"who": "enemies", "radius": 6, "is": ["slime", "!boss"], "in_sight": true, "most": 3}
```

`is` are ids or tags, and `"dead": true` looks for the dead ones.

**Where** is a name, someone, or an object:

| Example | Where it is |
|---|---|
| `"self"`, `"target"`, `"nearest_player"` | Where they are |
| `"event"`, `"block"`, `"mouse"`, `"spawn"` | See [Where](#where) |
| `{"tile": [100, 40]}` | A block of the world: column and row |
| `{"from": "self", "x": 5, "y": -2}` | 5 blocks to the right and 2 up |
| `{"from": "self", "forward": 3}` | 3 blocks to where it looks |
| `{"from": "enemies", "radius": 8, "random": 2}` | Up to 2 blocks from each enemy |

`x` and `y` are in blocks, and `y` goes **down**. Someone can be moved to any of these places:

```json
[
  {"effect": "teleport", "where": {"tile": [100, 40]}},
  {"effect": "teleport", "where": {"from": "self", "x": 5}},
  {"effect": "teleport", "where": "nearest_player"},
  {"effect": "teleport", "to": "target", "where": "mouse"},
  {"effect": "set_block", "at": {"from": "self", "y": 2}, "block": "torch"},
  {"effect": "damage", "to": "enemies", "amount": 2}
]
```

## Changing what's about to happen

`before_hit`, `before_hurt`, `before_death`, `use` and `interact` run before the game does its part. There, `cancel` stops it. In the three first ones, `set_amount`, `add_amount` and `multiply_amount` change the damage. They have to be before any `wait`.

```json
{
  "on": "before_hurt",
  "if": ["sneaking", "melee"],
  "do": {"effect": "multiply_amount", "by": 0.5}
}
```

## Multiplayer

There's nothing to do: a script runs in the machine of its player, or in the host for the creatures, and the game takes what it does to who has to know. Two things to remember:

- `key`, `key_down` and `mouse` are of the player that the script is for.
- What's done to another player or to the world takes a moment: don't read it in the next effect. Use `wait`.

## Limits and mistakes

- A mistake is told when the world opens, with the file and the place: `scripts/my_mod:venom.do[1] (sound).id: there's no sound called "splat"`.
- `{"effect": "log", "text": "health", "value": "self.health"}` writes in the console of the game, if it was opened from one.
- What nobody can break stays: the edges of the world and the doors of a boss. Bosses can't be made to appear.
- A script that calls itself forever, or creates too many things, is stopped by the game. The limits are in `scripts`, in [data/config.json](data/config.json).

<!-- reference: made by the game, from here to the end -->

## Triggers

There are 64. They go in `on`.

### Fights

| Name | What it is | Parameters |
|---|---|---|
| `before_hit` | It's about to hurt `target`. `set_amount`, `multiply_amount` and `cancel` change the blow. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `hit` | It hurt `target`, with a weapon, something it threw or its body. What an effect does isn't a hit. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `crit` | Its blow was a critical one. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `before_hurt` | Something is about to hurt it. `set_amount`, `multiply_amount` and `cancel` change the blow. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `hurt` | It lost health. `target` is who did it, if someone did. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `low_health` | Its health went down to so much. | **`health`**: number, `1` if it's missing |
| `heal` | It got health back. |  |
| `kill` | It killed `target`. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `before_death` | It's about to die. `cancel` saves it, with 1 of health or what `set_amount` says. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `death` | It died. `target` is who did it, if someone did. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `parry` | A player stopped a blow of `target` with its own. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `deflect` | A player knocked back something that came flying. |  |
| `attack` | A player swings what it has in the hand, even if it hits nobody. | **`item`**: items: ids or tags, optional. Only for these. |

### Moves

| Name | What it is | Parameters |
|---|---|---|
| `walk` | It moves on the ground. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `run` | It runs: the key to sprint, and stamina. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `sneak` | It sneaks. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `climb` | It climbs a ladder or a vine. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `hang` | It hangs from a wall with its pickaxe. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `swim` | It swims. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `fly` | It is in the air: neither on the ground, nor climbing, nor in a liquid. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `fall` | It goes down in the air. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `stand` | It is on the ground. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `idle` | It doesn't move, on the ground. | **`when`**: `start`, `end`, `"start"` if it's missing. As it starts, or as it stops.<br>**`every`**: number, optional. Again and again while it lasts, with these seconds between. |
| `jump` | It jumps. |  |
| `land` | It lands. `height` is how many blocks it fell. Also for the scripts of the block. | **`block`**: blocks: ids or tags, optional. Only for these. |
| `bounce` | A block sends it up again. | **`block`**: blocks: ids or tags, optional. Only for these. |
| `pogo` | A player bounces on something it hits below. |  |
| `dash` | A player dashes with its charm. |  |
| `long_jump` | A player jumps far, from a run. |  |
| `step` | It has a new block under its feet. Also for the scripts of the block. | **`block`**: blocks: ids or tags, optional. Only for these. |
| `touch` | It's against a block, or inside of it. Also for the scripts of the block. | **`block`**: blocks: ids or tags, optional. Only for these.<br>**`every`**: number, `0.5` if it's missing. Seconds before it counts again. |

### Time

| Name | What it is | Parameters |
|---|---|---|
| `tick` | Again and again. | **`every`**: number, `1` if it's missing. Seconds. |
| `spawn` | It comes into the world: a creature appears, or a game starts or is loaded. |  |

### Items, charms and effects

| Name | What it is | Parameters |
|---|---|---|
| `use` | A player uses an item with the right button. `cancel` stops what the item does by itself. | **`item`**: items: ids or tags, optional. Only for these. |
| `pickup` | A player gets an item. `amount` is how many. | **`item`**: items: ids or tags, optional. Only for these. |
| `toss` | A player throws an item away. | **`item`**: items: ids or tags, optional. Only for these. |
| `hold` | A player takes an item in the hand. | **`item`**: items: ids or tags, optional. Only for these. |
| `unhold` | A player no longer has it in the hand. | **`item`**: items: ids or tags, optional. Only for these. |
| `equip` | A player puts a charm on. | **`item`**: items: ids or tags, optional. Only for these. |
| `unequip` | A player takes a charm off. | **`item`**: items: ids or tags, optional. Only for these. |
| `charm_activate` | A player presses the key of the charms. |  |
| `buy` | A player buys an item. | **`item`**: items: ids or tags, optional. Only for these. |
| `sell` | A player sells what it has. `amount` is how many coins it got. |  |
| `effect_start` | It gets an effect. | **`effect`**: potion_effects: ids or tags, optional. Only for these. |
| `effect_end` | An effect ends. | **`effect`**: potion_effects: ids or tags, optional. Only for these. |
| `key` | A player presses a key. An action is better: each player chooses its key in the options. | **`action`**: text, optional. `jump`, `sneak`, `interact`, `charm_activate`... as in `controls` of `data/config.json`.<br>**`key`**: text, optional. `r`, `space`, `left shift`... |

### The world

| Name | What it is | Parameters |
|---|---|---|
| `mine` | A player mines a block by hand. Also for the scripts of the block. | **`block`**: blocks: ids or tags, optional. Only for these. |
| `break` | The block breaks, however it was. Only for the scripts of the block; `self` is who did it, if someone did. |  |
| `place` | A player puts a block. Also for the scripts of the block. | **`block`**: blocks: ids or tags, optional. Only for these. |
| `interact` | A player uses the block with the right button. Only for the scripts of the block. |  |
| `near` | A player is near the block. Only for the scripts of the block. | **`radius`**: number, `4` if it's missing. Blocks.<br>**`every`**: number, `1` if it's missing. Seconds before it counts again. |
| `random_tick` | Now and then, for some blocks near the players: for what grows or changes slowly. Only for the scripts of the block. |  |
| `enter_liquid` | It goes into a liquid. | **`liquid`**: liquids: ids or tags, optional. Only for these. |
| `leave_liquid` | It comes out of a liquid. | **`liquid`**: liquids: ids or tags, optional. Only for these. |
| `enter_biome` | It goes into a biome. | **`biome`**: biomes: ids or tags, optional. Only for these. |
| `leave_biome` | It leaves a biome. | **`biome`**: biomes: ids or tags, optional. Only for these. |
| `enter_structure` | It goes into a structure. | **`structure`**: structures: ids or tags, optional. Only for these. |
| `leave_structure` | It leaves a structure. | **`structure`**: structures: ids or tags, optional. Only for these. |
| `boss_start` | The fight with a boss starts, for each player. `target` is the boss. | **`creature`**: entities: ids or tags, optional. Only for these. |
| `boss_defeated` | A boss was beaten, for each player. | **`creature`**: entities: ids or tags, optional. Only for these. |

### What flies

| Name | What it is | Parameters |
|---|---|---|
| `launch` | It's thrown or shot. Only for the scripts of what flies; `self` is who did it. |  |
| `hit_block` | It hits a block. Only for the scripts of what flies. | **`block`**: blocks: ids or tags, optional. Only for these. |
| `explode` | It explodes. Only for the scripts of what explodes. |  |

### Your own

| Name | What it is | Parameters |
|---|---|---|
| `event` | The effect `emit` calls it: for scripts that talk to each other. | **`name`**: text |

## Conditions

There are 60. They go in `if`.

### Flow

| Name | What it is | Parameters |
|---|---|---|
| `chance` | Only some of the times. | **`of`**: number. 0.2 is 20% of the times. |

### Who it is

| Name | What it is | Parameters |
|---|---|---|
| `exists` | There's someone like that. | **`who`**: who |
| `is` | It's one of these creatures. | **`who`**: who, `"self"` if it's missing<br>**`a`**: entities: ids or tags. `player`, `enemy`, `boss`, `slime`... |
| `is_self` | It's the same one the script is for. | **`who`**: who, `"self"` if it's missing |
| `is_foe` | It's one that `self` fights. | **`who`**: who, `"self"` if it's missing |
| `alive` | It's alive. | **`who`**: who, `"self"` if it's missing |
| `dead` | It's dead. | **`who`**: who, `"self"` if it's missing |
| `can_see` | There's no block between `self` and it. | **`who`**: who, `"self"` if it's missing |
| `within` | It's that close to a place. | **`who`**: who, `"self"` if it's missing<br>**`of`**: where, `"event"` if it's missing<br>**`radius`**: number, `5` if it's missing. Blocks. |
| `facing` | It looks towards a place. | **`who`**: who, `"self"` if it's missing<br>**`to`**: where, `"target"` if it's missing |

### What it's doing

| Name | What it is | Parameters |
|---|---|---|
| `walking` | It moves on the ground. | **`who`**: who, `"self"` if it's missing |
| `running` | It runs: the key to sprint, and stamina. | **`who`**: who, `"self"` if it's missing |
| `sneaking` | It sneaks. | **`who`**: who, `"self"` if it's missing |
| `climbing` | It climbs a ladder or a vine. | **`who`**: who, `"self"` if it's missing |
| `hanging` | It hangs from a wall with its pickaxe. | **`who`**: who, `"self"` if it's missing |
| `swimming` | It swims. | **`who`**: who, `"self"` if it's missing |
| `in_air` | It is in the air: neither on the ground, nor climbing, nor in a liquid. | **`who`**: who, `"self"` if it's missing |
| `falling` | It goes down in the air. | **`who`**: who, `"self"` if it's missing |
| `on_ground` | It is on the ground. | **`who`**: who, `"self"` if it's missing |
| `idle` | It doesn't move, on the ground. | **`who`**: who, `"self"` if it's missing |
| `dashing` | It's in the middle of a dash. | **`who`**: who, `"self"` if it's missing |
| `mining` | It's mining a block. | **`who`**: who, `"self"` if it's missing |
| `key_down` | A player holds a key. In multiplayer, only for the player of the machine the script runs in. | **`who`**: who, `"self"` if it's missing<br>**`action`**: text, optional. As in `controls` of `data/config.json`.<br>**`key`**: text, optional |

### How it is

| Name | What it is | Parameters |
|---|---|---|
| `health` | Its health is between these. | **`who`**: who, `"self"` if it's missing<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much.<br>**`percent`**: true/false, `false` if it's missing. They go from 0 to 100. |
| `full_health` | It can't have more health. | **`who`**: who, `"self"` if it's missing |
| `invulnerable` | Nothing can hurt it now. | **`who`**: who, `"self"` if it's missing |
| `has_effect` | It's under an effect; without `effect`, any. | **`who`**: who, `"self"` if it's missing<br>**`effect`**: potion_effects: ids or tags, optional |
| `immune_to` | An effect does nothing to it. | **`who`**: who, `"self"` if it's missing<br>**`effect`**: id of potion_effects |
| `stamina` | Its stamina is between these. | **`who`**: who, `"self"` if it's missing<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |
| `exhausted` | It has to rest before it runs again. | **`who`**: who, `"self"` if it's missing |
| `holding_breath` | Its head is under a liquid. | **`who`**: who, `"self"` if it's missing |
| `breath` | The seconds of air it has left are between these. | **`who`**: who, `"self"` if it's missing<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |

### What it carries

| Name | What it is | Parameters |
|---|---|---|
| `has_item` | It carries some of these; `min` and `max` are how many. | **`who`**: who, `"self"` if it's missing<br>**`item`**: items: ids or tags<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |
| `holding` | It has one of these in the hand; without `item`, anything. | **`who`**: who, `"self"` if it's missing<br>**`item`**: items: ids or tags, optional |
| `has_charm` | It wears one of these charms. | **`who`**: who, `"self"` if it's missing<br>**`item`**: items: ids or tags, optional |
| `room_for` | One more fits in its bag. | **`who`**: who, `"self"` if it's missing<br>**`item`**: id of items |
| `inventory_full` | It has no free slot. | **`who`**: who, `"self"` if it's missing |
| `coins` | Its coins are between these. | **`who`**: who, `"self"` if it's missing<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |

### Where it is

| Name | What it is | Parameters |
|---|---|---|
| `in_liquid` | It's in a liquid; without `liquid`, any. | **`who`**: who, `"self"` if it's missing<br>**`liquid`**: liquids: ids or tags, optional |
| `on_block` | It stands on one of these. | **`who`**: who, `"self"` if it's missing<br>**`block`**: blocks: ids or tags, optional |
| `touching_block` | It's against one of these, or inside of it. | **`who`**: who, `"self"` if it's missing<br>**`block`**: blocks: ids or tags, optional |
| `touching_wall` | It's against a wall, on either side. | **`who`**: who, `"self"` if it's missing |
| `in_biome` | It's in one of these biomes. | **`who`**: who, `"self"` if it's missing<br>**`biome`**: biomes: ids or tags |
| `in_structure` | It's in a structure; without `structure`, any. | **`who`**: who, `"self"` if it's missing<br>**`structure`**: structures: ids or tags, optional |
| `depth` | The blocks under the surface it is are between these. | **`who`**: who, `"self"` if it's missing<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |
| `underground` | It has a roof over its head. | **`who`**: who, `"self"` if it's missing |

### The world

| Name | What it is | Parameters |
|---|---|---|
| `block_at` | There's one of these blocks there. `air` is that there's none. | **`at`**: where, `"event"` if it's missing<br>**`block`**: blocks: ids or tags |
| `solid_at` | There's a solid block there. | **`at`**: where, `"event"` if it's missing |
| `breakable_at` | The block there can be broken. | **`at`**: where, `"event"` if it's missing |
| `liquid_at` | There's a liquid there; without `liquid`, any. | **`at`**: where, `"event"` if it's missing<br>**`liquid`**: liquids: ids or tags, optional |
| `lit` | A torch, or something else that keeps the enemies away, is near. | **`at`**: where, `"event"` if it's missing |
| `dark` | Almost no light of the sky or of the blocks gets there. What the players carry doesn't count. | **`at`**: where, `"event"` if it's missing<br>**`light`**: number, `0.1` if it's missing. Up to so much, from 0 to 1. The light of a torch is 0.85. |
| `blocks_near` | How many of these blocks there are around is between these. | **`at`**: where, `"event"` if it's missing<br>**`block`**: blocks: ids or tags<br>**`radius`**: number, `3` if it's missing. Blocks.<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |
| `count` | How many of them there are is between these. | **`of`**: who<br>**`min`**: number, optional. At least so much.<br>**`max`**: number, optional. At most so much. |
| `multiplayer` | The game is shared with others. |  |
| `boss_active` | There's a fight with a boss; without `creature`, any. | **`creature`**: entities: ids or tags, optional |
| `boss_defeated` | The boss of a biome was beaten. | **`biome`**: biomes: ids or tags, optional |

### What happened

| Name | What it is | Parameters |
|---|---|---|
| `about` | The item, the block, the effect... that it was about is one of these. | **`a`**: ids or tags |
| `critical` | The blow was a critical one. |  |
| `melee` | The blow was from up close. |  |

## Effects

There are 76. They go in `do` and `else`.

### Flow

| Name | What it is | Parameters |
|---|---|---|
| `wait` | What comes after it in the same list happens later. | **`time`**: number. Seconds. |
| `repeat` | Does some effects several times. In them, `index` is 0, 1, 2... | **`times`**: number<br>**`every`**: number, `0` if it's missing. Seconds between them; 0 is all at once.<br>**`do`**: effects |
| `if` | Does some effects if its conditions are true, and others if they aren't. | **`if`**: conditions<br>**`do`**: effects, optional<br>**`else`**: effects, optional |
| `random` | Does only one of a list. | **`of`**: anything. Effects, lists of them, or `{"weight": 3, "do": [...]}`. |
| `run` | Does what another script says, without waiting for its triggers. Any other key is one of its `params`. | **`script`**: text |
| `stop` | Nothing else of this rule happens. |  |

### Life

| Name | What it is | Parameters |
|---|---|---|
| `damage` | Hurts someone. An enemy never takes more than `combat.enemy_damage_cap` from a player at once. | **`to`**: who, `"target"` if it's missing<br>**`amount`**: number, `1` if it's missing<br>**`push`**: number, `0` if it's missing. How fast it sends it away, in blocks per second.<br>**`from`**: where, optional. It's pushed away from there.<br>**`crit`**: true/false, `false` if it's missing. It looks like a critical one.<br>**`always`**: true/false, `false` if it's missing. Also right after another blow. |
| `heal` | Gives health back. | **`to`**: who, `"self"` if it's missing<br>**`amount`**: number, `1` if it's missing |
| `set_health` | Leaves it with so much health; with 0 it dies. | **`to`**: who, `"self"` if it's missing<br>**`value`**: number |
| `kill` | It dies, whatever protects it. | **`to`**: who, `"target"` if it's missing |
| `revive` | Brings a dead player back where it is, in multiplayer: `{"who": "players", "dead": true}`. | **`to`**: who, `"self"` if it's missing<br>**`health`**: number, `1` if it's missing |
| `max_health` | Gives or takes hearts for the rest of the game. | **`to`**: who, `"self"` if it's missing<br>**`amount`**: number, `1` if it's missing |
| `invulnerable` | Nothing hurts it for a moment. | **`to`**: who, `"self"` if it's missing<br>**`time`**: number, `1` if it's missing. Seconds. |
| `despawn` | It goes away, without dying: no loot. Not for players nor bosses. | **`to`**: who, `"self"` if it's missing |

### Effects on someone

| Name | What it is | Parameters |
|---|---|---|
| `apply` | Gives an effect, like a potion or a poison. | **`to`**: who, `"target"` if it's missing<br>**`id`**: id of potion_effects<br>**`time`**: number, optional. Seconds; without it, the ones of the effect. |
| `cure` | Takes effects away; without `id`, all of them. | **`to`**: who, `"self"` if it's missing<br>**`id`**: potion_effects: ids or tags, optional. `harmful`, `poison`... |
| `speed` | It moves faster or slower for a while. | **`to`**: who, `"self"` if it's missing<br>**`times`**: number. 0.5 is half as fast.<br>**`time`**: number, `3` if it's missing. Seconds. |
| `tint` | It has a color for a while. | **`to`**: who, `"self"` if it's missing<br>**`color`**: color. The fourth number is how strong it is.<br>**`time`**: number, `1` if it's missing. Seconds. |
| `stun` | It can't move by itself for a moment. | **`to`**: who, `"target"` if it's missing<br>**`time`**: number, `1` if it's missing. Seconds. |

### Movement

| Name | What it is | Parameters |
|---|---|---|
| `motion` | Changes its speed, in blocks per second. | **`to`**: who, `"self"` if it's missing<br>**`x`**: number, optional. To the right.<br>**`y`**: number, optional. Down: -10 goes up.<br>**`mode`**: `set`, `add`, `"set"` if it's missing<br>**`forward`**: true/false, `false` if it's missing. `x` is to where it looks. |
| `push` | Sends it away from a place. | **`to`**: who, `"target"` if it's missing<br>**`from`**: where, `"self"` if it's missing<br>**`speed`**: number, `10` if it's missing. Blocks per second.<br>**`lift`**: number, `3` if it's missing. And so many up. |
| `pull` | Brings it to a place. | **`to`**: who, `"target"` if it's missing<br>**`from`**: where, `"self"` if it's missing<br>**`speed`**: number, `10` if it's missing. Blocks per second.<br>**`lift`**: number, `3` if it's missing. And so many up. |
| `jump` | Sends it up so many blocks. | **`to`**: who, `"self"` if it's missing<br>**`height`**: number, `3` if it's missing. Blocks. |
| `halt` | Stops it. | **`to`**: who, `"self"` if it's missing |
| `safe_fall` | Its next fall doesn't hurt. | **`to`**: who, `"self"` if it's missing |
| `teleport` | Takes it to a place, or as close as it fits: a tile, so many blocks from here, or next to someone. | **`to`**: who, `"self"` if it's missing<br>**`where`**: where. `{"tile": [100, 40]}`, `{"from": "self", "x": 5}`, `"nearest_player"`, `"mouse"`... |
| `face` | It turns to look at a place. | **`to`**: who, `"self"` if it's missing<br>**`to_where`**: where, `"target"` if it's missing |

### Items and stamina

| Name | What it is | Parameters |
|---|---|---|
| `give` | Puts items in its bag; the ones that don't fit fall to the floor. | **`to`**: who, `"self"` if it's missing<br>**`item`**: id of items<br>**`count`**: number, `1` if it's missing |
| `take` | Takes items out of its bag. | **`to`**: who, `"self"` if it's missing<br>**`item`**: id of items<br>**`count`**: number, `1` if it's missing |
| `consume` | Spends one of the item that the script is of. | **`to`**: who, `"self"` if it's missing |
| `coins` | Gives coins, or takes them with a negative amount. | **`to`**: who, `"self"` if it's missing<br>**`amount`**: number |
| `drop_held` | What it has in the hand falls. | **`to`**: who, `"self"` if it's missing<br>**`all`**: true/false, `false` if it's missing. All of them, and not only one. |
| `cooldown` | It has to wait to use an item again, one that has `cooldown`. | **`to`**: who, `"self"` if it's missing<br>**`item`**: id of items, optional. Without it, the one of the script.<br>**`time`**: number, `1` if it's missing. Seconds. |
| `stamina` | Gives or takes stamina. | **`to`**: who, `"self"` if it's missing<br>**`amount`**: number |
| `breath` | Gives or takes seconds of air. | **`to`**: who, `"self"` if it's missing<br>**`amount`**: number |

### Blocks and liquids

| Name | What it is | Parameters |
|---|---|---|
| `set_block` | Changes a block. The ones that can't be broken stay. | **`at`**: where, `"event"` if it's missing<br>**`block`**: block. An id, or `air`.<br>**`only`**: blocks: ids or tags, optional. Only where there's one of these: `air`, `stone`... |
| `fill` | Changes all the blocks of a rectangle, with the place in the middle. | **`at`**: where, `"event"` if it's missing<br>**`block`**: block. An id, or `air`.<br>**`width`**: number, `3` if it's missing<br>**`height`**: number, `3` if it's missing<br>**`only`**: blocks: ids or tags, optional. Only where there's one of these: `air`, `stone`... |
| `replace_blocks` | Changes some blocks for others in a circle. | **`at`**: where, `"event"` if it's missing<br>**`from`**: blocks: ids or tags<br>**`block`**: block. An id, or `air`.<br>**`radius`**: number, `3` if it's missing. Blocks. |
| `break_block` | Breaks a block, as if it was mined. | **`at`**: where, `"event"` if it's missing<br>**`radius`**: number, `0` if it's missing. 0 is only that one.<br>**`only`**: blocks: ids or tags, optional. Only where there's one of these: `air`, `stone`...<br>**`drops`**: true/false, `true` if it's missing. It gives what it has. |
| `crack_block` | Mines a part of a block. | **`at`**: where, `"event"` if it's missing<br>**`amount`**: number, `0.5` if it's missing. 1 breaks it. |
| `drop_block` | A block falls, and hurts who it lands on. | **`at`**: where, `"event"` if it's missing |
| `set_liquid` | Puts a liquid where there's no solid block. | **`at`**: where, `"event"` if it's missing<br>**`liquid`**: id of liquids<br>**`amount`**: number, `1` if it's missing. 1 fills the block. |
| `remove_liquid` | Dries the liquids in a circle. | **`at`**: where, `"event"` if it's missing<br>**`radius`**: number, `3` if it's missing. Blocks.<br>**`liquid`**: liquids: ids or tags, optional |

### Creatures and things

| Name | What it is | Parameters |
|---|---|---|
| `spawn` | Creatures appear, as close to the place as they fit. | **`at`**: where, `"event"` if it's missing<br>**`creature`**: id of a creature<br>**`count`**: number, `1` if it's missing<br>**`delay`**: number, `0` if it's missing. Seconds before it does anything.<br>**`health`**: number, optional. Without it, the usual. |
| `drop` | Items fall to the floor. | **`at`**: where, `"event"` if it's missing<br>**`item`**: id of items<br>**`count`**: number, `1` if it's missing<br>**`delay`**: number, `0.3` if it's missing. Seconds before anyone can pick them up. |
| `loot` | What a table of `data/loot` gives falls to the floor. | **`at`**: where, `"event"` if it's missing<br>**`table`**: id of loot |
| `shoot` | Shoots something that flies: an arrow, a rock, dynamite... | **`entity`**: id of something that flies. `arrow`, `thrown_rock`, `dynamite`...<br>**`at`**: where, `"self"` if it's missing<br>**`toward`**: where, `"mouse"` if it's missing<br>**`speed`**: number, `25` if it's missing. Blocks per second.<br>**`count`**: number, `1` if it's missing<br>**`spread`**: number, `0` if it's missing. Degrees between the first and the last.<br>**`turn`**: number, `0` if it's missing. Degrees more, clockwise.<br>**`damage`**: number, `0` if it's missing. 0 is its own. |
| `explode` | An explosion. | **`at`**: where, `"event"` if it's missing<br>**`radius`**: number, `2.5` if it's missing. Blocks.<br>**`damage`**: number, `2` if it's missing<br>**`player_damage`**: number, `1` if it's missing. What it takes from a player.<br>**`breaks`**: true/false, `true` if it's missing. It breaks blocks.<br>**`spares_self`**: true/false, `false` if it's missing. It doesn't hurt `self`. |
| `gust` | A blow of air from the place up to the first ceiling. It lifts creatures, items and what flies, but not bosses. Repeat it to hold them up. | **`at`**: where, `"event"` if it's missing<br>**`width`**: number, `1` if it's missing. Blocks.<br>**`height`**: number, `5` if it's missing. Blocks.<br>**`speed`**: number, `12` if it's missing. Blocks per second.<br>**`safe`**: true/false, `false` if it's missing. Their next fall doesn't hurt. |

### To see and to hear

| Name | What it is | Parameters |
|---|---|---|
| `particles` |  | **`at`**: where, `"event"` if it's missing<br>**`id`**: id of particles<br>**`count`**: number, optional<br>**`color`**: color, optional |
| `ring` | Particles in a circle. | **`at`**: where, `"event"` if it's missing<br>**`id`**: id of particles<br>**`radius`**: number, `2` if it's missing. Blocks.<br>**`count`**: number, `16` if it's missing<br>**`color`**: color, optional |
| `line` | Particles from a place to another. | **`at`**: where, `"event"` if it's missing<br>**`id`**: id of particles<br>**`to`**: where, `"target"` if it's missing<br>**`step`**: number, `0.5` if it's missing. Blocks between them.<br>**`color`**: color, optional |
| `sound` |  | **`at`**: where, `"event"` if it's missing<br>**`id`**: id of a sound<br>**`volume`**: number, `1` if it's missing<br>**`pitch`**: number, `1` if it's missing. 2 is twice as high. |
| `text` | A short text that goes up, like the damage. | **`at`**: where, `"event"` if it's missing<br>**`text`**: text, `""` if it's missing<br>**`value`**: number, optional. A number after the text.<br>**`color`**: color, optional |
| `shake` | The screens near the place shake. | **`at`**: where, `"event"` if it's missing<br>**`intensity`**: number, `2` if it's missing. Pixels.<br>**`time`**: number, `0.2` if it's missing. Seconds. |
| `flash` | A light for a moment. | **`at`**: where, `"event"` if it's missing<br>**`radius`**: number, `5` if it's missing. Blocks.<br>**`time`**: number, `0.3` if it's missing. Seconds.<br>**`color`**: color, optional |
| `wave` | The wave and the smoke of an explosion, without it. | **`at`**: where, `"event"` if it's missing<br>**`radius`**: number, `2` if it's missing. Blocks. |
| `beam` | A column of light. | **`at`**: where, `"event"` if it's missing<br>**`height`**: number, `4` if it's missing. Blocks.<br>**`time`**: number, `1` if it's missing. Seconds.<br>**`color`**: color, optional |
| `hit_flash` | The spark of a blow. | **`at`**: where, `"event"` if it's missing<br>**`kind`**: `hit`, `kill`, `crit`, `"hit"` if it's missing |
| `animate_block` | A block moves, without changing. | **`at`**: where, `"event"` if it's missing<br>**`move`**: name of a block move, `"wobble"` if it's missing. `sway`, `wobble`, `place`, `land`, `bounce`, `warn`... |
| `hit_stop` | The game stops for an instant. Not in multiplayer. | **`time`**: number, `0.05` if it's missing. Seconds. |
| `screen_flash` | Its whole screen has a color for a moment. | **`to`**: who, `"self"` if it's missing<br>**`color`**: color<br>**`time`**: number, `0.3` if it's missing. Seconds.<br>**`strength`**: number, `0.4` if it's missing. From 0 to 1. |
| `squash` | It's squashed or stretched, and goes back. | **`to`**: who, `"self"` if it's missing<br>**`x`**: number, `1.3` if it's missing. Times as wide.<br>**`y`**: number, `0.7` if it's missing. Times as tall. |
| `notice` | A card on its screen. The texts can be keys of the languages. | **`to`**: who, `"self"` if it's missing<br>**`title`**: text<br>**`text`**: text, `""` if it's missing<br>**`hint`**: text, `""` if it's missing. A second line. |

### Scripts

| Name | What it is | Parameters |
|---|---|---|
| `each` | Does some effects for each one: in them, it's the `target`. | **`of`**: who<br>**`do`**: effects |
| `each_block` | Does some effects for each block in a circle: in them, it's the place of the event. | **`at`**: where, `"event"` if it's missing<br>**`radius`**: number, `3` if it's missing. Blocks.<br>**`block`**: blocks: ids or tags, optional. Without it, also the air.<br>**`do`**: effects |
| `emit` | Calls the trigger `event` of the scripts of someone. | **`to`**: who, `"self"` if it's missing<br>**`name`**: text<br>**`amount`**: number, `0` if it's missing. What `amount` is there. |
| `cancel` | It doesn't happen: for `before_hit`, `before_hurt`, `before_death`, `use` and `interact`. Not after a `wait`. |  |
| `set_amount` | Changes the damage of the blow, in the triggers that start with `before`. | **`value`**: number |
| `add_amount` | Adds to it. | **`value`**: number |
| `multiply_amount` | Multiplies it. | **`by`**: number |
| `set_var` | A variable of someone, saved with a player: `self.var.NAME`. | **`to`**: who, `"self"` if it's missing<br>**`name`**: text<br>**`value`**: number |
| `add_var` | Adds to a variable of someone. | **`to`**: who, `"self"` if it's missing<br>**`name`**: text<br>**`value`**: number, `1` if it's missing |
| `set_world_var` | A variable of the world, saved with it: `world.NAME`. | **`name`**: text<br>**`value`**: number |
| `add_world_var` | Adds to a variable of the world. | **`name`**: text<br>**`value`**: number, `1` if it's missing |
| `log` | Writes a line in the console, to find mistakes. | **`text`**: text, `""` if it's missing<br>**`value`**: number, optional |

## Values

### Of the event and the world

For numbers and comparisons.

| Name | What it is |
|---|---|
| `amount` | how much: the damage, the health it got, the items it picked up |
| `height` | how many blocks it fell (`land`) |
| `crit` | 1 if the blow was a critical one |
| `melee` | 1 if the blow was from up close |
| `index` | 0, 1, 2... inside of `repeat`, `each` and `each_block` |
| `distance` | blocks between `self` and `target` |
| `time` | seconds that the world has been running |
| `players` | how many players are alive |
| `enemies` | how many enemies there are |
| `world.NAME` | a variable of the world, that `set_world_var` changes |

### Of someone

After `self.` or `target.`: `self.health`, `target.var.marks`.

| Name | What it is |
|---|---|
| `health` | its health |
| `max_health` | the most it can have |
| `x` | where it is, in blocks from the left |
| `y` | in blocks from the top |
| `vx` | its speed to the right, in blocks per second |
| `vy` | its speed down |
| `facing` | 1 = it looks to the right, -1 = to the left |
| `depth` | how many blocks under the surface it is |
| `stamina` | of a player |
| `max_stamina` | of a player |
| `breath` | seconds of air that a player has left |
| `coins` | of a player |
| `item.ID` | how many of an item it carries |
| `effect.ID` | seconds left of an effect |
| `var.NAME` | a variable of its own, that `set_var` changes (0 until then) |

Functions: `abs`, `ceil`, `clamp`, `cos`, `floor`, `max`, `min`, `pow`, `rand`, `randi`, `round`, `sign`, `sin`, `sqrt`, `when`.

## Who

For the parameters of the kind *who*.

| Name | What it is |
|---|---|
| `self` | who the script is for: who carries the item, wears the charm, stepped on the block, or the creature itself |
| `target` | the other one: who it hit, who hurt it, who it killed |
| `owner` | who a pet or a hired miner goes with |
| `attacker` | the last one that hurt `self` |
| `nearest_player` | the closest player that isn't `self` |
| `nearest_enemy` | the closest enemy that isn't `self` |
| `nearest_foe` | the closest one that `self` fights: an enemy for a player, a player for an enemy |
| `nearest_creature` | the closest one of any kind |
| `random_player` | any player |
| `random_enemy` | any enemy in the radius |
| `players` | all the players |
| `teammates` | the other players |
| `enemies` | all the enemies in the radius |
| `foes` | all the ones that `self` fights in the radius |
| `creatures` | everyone in the radius, but `self` |
| `everyone` | everyone in the radius, also `self` |

## Where

For the parameters of the kind *where*. Any name of [Who](#who) is a place too: where they are.

| Name | What it is |
|---|---|
| `event` | where it happened |
| `block` | the middle of the block it was about |
| `mouse` | where the player points; a creature points forward |
| `spawn` | where the players start |
