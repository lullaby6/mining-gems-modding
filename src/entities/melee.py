import math, random
import pygame
from src import audio, config, fx, hooks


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


def swing(attacker, item, angle, targets, crit_chance=0.0, crit=None, damage=None, knockback=None, reach_mult=1.0):
    attack, world = item.attack, attacker.world
    x, y = attacker.center_x, attacker.center_y
    reach = attack['reach'] * config.TILE * reach_mult
    half = math.radians(attack['cone']) / 2
    is_crit = random.random() < crit_chance
    amount = (item.damage if damage is None else damage) * (crit['multiplier'] if is_crit else 1)
    hits = []
    for o in targets:
        if o is attacker or o.destroyed or getattr(o, 'dead', False):
            continue
        if not in_cone(x, y, angle, reach, half, o.outer_rect):
            continue
        if world.raycast(x, y, o.center_x, o.center_y) is not None:
            continue
        if o.damage(amount, x, knockback or item.knockback, crit=is_crit, attacker=attacker):
            hits.append(o)
            if is_crit and crit:
                attacker.scene.particles.play(crit['particles'], o.center_x, o.center_y)
            item.call('on_hit', attacker, o, amount, is_crit)
            hooks.emit('melee_hit', attacker, item, o, amount, is_crit)
    audio.play_for(item, 'swing', x, y)
    if hits:
        audio.play_for(item, 'hit', hits[0].center_x, hits[0].center_y)
    end = reach * attack.get('slash_at', 1.0)
    attacker.scene.add(fx.Slash(x + math.cos(angle) * end, y + math.sin(angle) * end, angle, attack,
                                 item.get('held_scale', 1) * reach_mult))
    return hits


def draw_cone(screen, x, y, angle, item, ox, oy, active, reach_mult=1.0):
    attack = item.attack
    reach = attack['reach'] * config.TILE * reach_mult
    half = math.radians(attack['cone']) / 2
    steps = config.COMBAT['debug_cone']['steps']
    points = [(x - ox, y - oy)] + [(x - ox + math.cos(angle - half + 2 * half * i / steps) * reach,
                                    y - oy + math.sin(angle - half + 2 * half * i / steps) * reach)
                                   for i in range(steps + 1)]
    cone = config.COMBAT['debug_cone']
    pygame.draw.polygon(screen, cone['active_color'] if active else cone['color'], points, cone['width'])
