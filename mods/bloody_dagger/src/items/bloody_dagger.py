import random
from src import art, config


def on_image(item, surface):
    b = item.bleed
    return art.tint_surface(surface, tuple(b['tint']), b['tint_mix'])


def _bleed_tick(target, st, dt):
    cfg = st['cfg']
    scene = getattr(target, 'scene', None)
    particles = getattr(scene, 'particles', None)
    if particles is not None:
        particles.play(config.BLOOD['particles'], target.center_x, target.center_y,
                       count=cfg['particle_count'], color=cfg['color'])
    st['dmg_timer'] -= dt
    if st['dmg_timer'] <= 0:
        st['dmg_timer'] += cfg['damage_interval']
        prev_inv = target.invulnerable
        target.damage(cfg['tick_damage'], ignore_invulnerability=True, attacker=st.get('attacker'))
        target.invulnerable = prev_inv


def apply_bleed(target, cfg, attacker=None):
    if getattr(target, 'dead', False) or getattr(target, 'destroyed', False):
        return False
    if not hasattr(target, 'add_status'):
        return False
    if random.random() >= cfg['chance']:
        return False
    target.add_status('bleed', cfg['duration'], speed_mult=cfg['speed_mult'],
                      interval=cfg['particle_interval'], on_tick=_bleed_tick,
                      cfg=cfg, dmg_timer=cfg['damage_interval'], attacker=attacker)
    scene = getattr(target, 'scene', None)
    particles = getattr(scene, 'particles', None)
    if particles is not None:
        particles.play(config.BLOOD['particles'], target.center_x, target.center_y,
                       count=cfg['particle_count'], color=cfg['color'])
    return True


def on_hit(item, attacker, target, damage, crit):
    apply_bleed(target, item.bleed, attacker=attacker)
