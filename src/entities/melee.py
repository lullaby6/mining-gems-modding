import math, random
from src import audio, config, fx, hooks
from engine import gfx

PROJECTILE_PARRY = config.COMBAT['projectile_parry']
MELEE_PARRY = config.COMBAT['melee_parry']


def in_cone(x, y, angle, reach, half, rect):
    rx, ry, rw, rh = rect
    if rx <= x <= rx + rw and ry <= y <= ry + rh:
        return True
    near = (min(max(x, rx), rx + rw), min(max(y, ry), ry + rh))
    for px, py in (near, (rx + rw / 2, ry + rh / 2)):
        if math.hypot(px - x, py - y) > reach:
            continue
        diff = (math.atan2(py - y, px - x) - angle + math.pi) % math.tau - math.pi
        if abs(diff) <= half:
            return True
    return False


def allied(a, b):
    # two creatures of one band (a tag of combat.allied_tags, like the goblins) never hurt each other: their
    # blows and arrows go past their friends
    if a is None or b is None:
        return False
    tags = getattr(a, 'tags', ())
    other = getattr(b, 'tags', ())
    return any(t in tags and t in other for t in config.COMBAT.get('allied_tags', ()))


def swing(attacker, item, angle, targets, crit_chance=0.0, crit=None, damage=None, knockback=None, reach_mult=1.0):
    attack, world = item.attack, attacker.world
    x, y = attacker.center_x, attacker.center_y
    reach = attack['reach'] * config.TILE * reach_mult
    half = math.radians(attack['cone']) / 2
    is_crit = random.random() < crit_chance
    amount = (item.damage if damage is None else damage) * (crit['multiplier'] if is_crit else 1)
    hits = []
    for o in targets:
        if o is attacker or o.destroyed or getattr(o, 'dead', False) or allied(attacker, o):
            continue
        if not in_cone(x, y, angle, reach, half, o.outer_rect):
            continue
        if world.raycast(x, y, o.center_x, o.center_y) is not None:
            continue
        if o.damage(amount, x, knockback or item.knockback, crit=is_crit, attacker=attacker):
            hits.append(o)
            if is_crit and crit:
                attacker.scene.particles.play(crit['particles'], o.center_x, o.center_y)
                crit_fx(attacker.scene, o.center_x, o.center_y, local=attacker.has_tag('player'))
            item.call('on_hit', attacker, o, amount, is_crit)
            hooks.emit('melee_hit', attacker, item, o, amount, is_crit)
    audio.play_for(item, 'swing', x, y)
    if hits:
        audio.play_for(item, 'hit', hits[0].center_x, hits[0].center_y)
    end = reach * attack.get('slash_at', 1.0)
    attacker.scene.add(fx.Slash(x + math.cos(angle) * end, y + math.sin(angle) * end, angle, attack,
                                 item.get('held_scale', 1) * reach_mult))
    return hits


def can_parry(attacker, shot):
    # a projectile in flight (`combat.projectile_parry.tag`) that an enemy threw or shot: the player's swing can knock it away
    if not PROJECTILE_PARRY['enabled'] or shot.destroyed or PROJECTILE_PARRY['tag'] not in shot.tags or not hasattr(shot, 'deflect'):
        return False
    owner = getattr(shot, 'owner', None)
    return owner is not attacker and not ({'player', 'ally'} & set(getattr(owner, 'tags', ())))


def parry_targets(attacker, angle, reach, half):
    # the projectiles inside the swing's cone with nothing solid in between
    x, y, world = attacker.center_x, attacker.center_y, attacker.world
    found = []
    for o in attacker.scene.spatial(PROJECTILE_PARRY['tag']).near(x, y, reach):
        if o.destroyed:
            continue
        if not in_cone(x, y, angle, reach, half, (o.x, o.y, o.width, o.height)):
            continue
        if world.raycast(x, y, o.center_x, o.center_y) is None:
            found.append(o)
    return found


def parry_fx(scene, x, y):
    particles = getattr(scene, 'particles', None)
    if particles is not None:
        particles.play(PROJECTILE_PARRY['particles'], x, y, count=PROJECTILE_PARRY['particle_count'])
    audio.play(PROJECTILE_PARRY['sound'], x, y)


def crit_fx(scene, x, y, local=True, exclude=None):
    # a critical hit: a star of rays with light (fx.CritFlash), the hit sound higher pitched (crit_hit) and, for whoever
    # struck it, a beat of hit-stop and shake (combat.crit_fx)
    if hasattr(scene, 'net_broadcast'):  # LAN: everyone sees it (exclude = the client that struck, it already did)
        scene.net_broadcast({'t': 'fx', 'k': 'crit', 'x': round(x, 1), 'y': round(y, 1)}, exclude=exclude)
    c = config.COMBAT['crit_fx']
    scene.add(fx.CritFlash(x, y))
    audio.play(c['sound'], x, y)
    game = getattr(scene, 'game', None)
    if local and game is not None and getattr(game, 'camera', None) is not None:
        fx.hit_stop(game, c['hit_stop'])
        fx.shake(game.camera, **c['shake'])


def faces(attacker, angle, half, target):
    # is target inside the swing's direction (with combat.melee_parry.cone_margin of slack)?
    to = math.atan2(target.center_y - attacker.center_y, target.center_x - attacker.center_x)
    diff = (to - angle + math.pi) % math.tau - math.pi
    return abs(diff) <= half + math.radians(MELEE_PARRY['cone_margin'])


def melee_parry_fx(scene, x, y, local=True):
    # both blows cancel out: sparks, a ring, the clash and (for the one who parried) a beat of hit-stop and shake
    particles = getattr(scene, 'particles', None)
    if particles is not None:
        particles.play(MELEE_PARRY['particles'], x, y)
    audio.play(MELEE_PARRY['sound'], x, y)
    scene.add(fx.ParryFlash(x, y))
    game = getattr(scene, 'game', None)
    if local and game is not None and getattr(game, 'camera', None) is not None:
        fx.hit_stop(game, MELEE_PARRY['hit_stop'])
        fx.shake(game.camera, **MELEE_PARRY['shake'])


def draw_cone(screen, x, y, angle, item, ox, oy, active, reach_mult=1.0):
    attack = item.attack
    reach = attack['reach'] * config.TILE * reach_mult
    half = math.radians(attack['cone']) / 2
    steps = config.COMBAT['debug_cone']['steps']
    points = [(x - ox, y - oy)] + [(x - ox + math.cos(angle - half + 2 * half * i / steps) * reach,
                                    y - oy + math.sin(angle - half + 2 * half * i / steps) * reach)
                                   for i in range(steps + 1)]
    cone = config.COMBAT['debug_cone']
    gfx.polygon(screen, cone['active_color'] if active else cone['color'], points, cone['width'])
