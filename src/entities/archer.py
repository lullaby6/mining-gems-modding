import math, random
from src import audio, config, content
from src.entities.walker import Walker


def launch_angle(dx, dy, speed, gravity):
    rise = -dy
    v2 = speed * speed
    disc = v2 * v2 - gravity * (gravity * dx * dx + 2 * rise * v2)
    if disc < 0 or dx == 0:
        return math.radians(45)
    return math.atan2(v2 - math.sqrt(disc), gravity * abs(dx))


class Archer(Walker):
    def __init__(self, definition, x, y, world=None):
        super().__init__(definition, x, y, world=world)
        bow = definition.bow
        self.shot_timer = random.uniform(*bow['cooldown'])
        self.draw_timer = None
        self.aim = math.radians(bow['idle_angle'])
        self.sight_left = 0.0
        self.clear, self.clear_left = True, 0.0

    def spec(self):
        # the shot's settings: its bow (the stone golem throws its rocks with the same aim, from `golem.throw`)
        return self.definition.bow

    def can_lunge(self, player, distance):
        return False

    def update(self):
        super().update()
        if self.dying is None and not self.destroyed:
            self.update_shoot(self.dt)

    def in_range(self, player):
        bow = self.spec()
        distance = math.hypot(player.center_x - self.center_x, player.center_y - self.center_y) / config.TILE
        return distance <= bow['range'] and self.sees(player), distance

    def clear_shot(self, target, x=None, y=None):
        # the arrow's flight from (x, y) (its own centre by default), as it would shoot it (bow.check_step,
        # bow.check_time): False if it runs into a block before reaching the target; with `check_radius` px a
        # flight that passes that close to a block counts as blocked too (room for its spread)
        bow, world = self.spec(), self.world
        r = bow.get('check_radius', 0)
        probes = ((0, 0), (r, r), (-r, r), (r, -r), (-r, -r)) if r else ((0, 0),)
        sx = self.center_x if x is None else x
        sy = self.center_y if y is None else y
        f = 1 if target.center_x >= sx else -1
        hx, hy = bow['hand_offset']
        px, py = sx + hx * f, sy + hy
        dx, dy = target.center_x - px, target.center_y - py
        speed, gravity = bow['speed'], self.arrow_gravity()
        angle = launch_angle(dx, dy, speed, gravity)
        vx, vy = math.cos(angle) * speed * f, -math.sin(angle) * speed
        tx, ty, tw, th = target.outer_rect
        step, t = bow.get('check_step', 1 / 60), 0.0
        while t < bow.get('check_time', 2.5):
            px += vx * step
            vy += gravity * step
            py += vy * step
            t += step
            if tx <= px <= tx + tw and ty <= py <= ty + th:
                return True
            if any(world.is_solid(*world.to_tile(px + ox, py + oy)) for ox, oy in probes):
                return False
            if (px - sx) * f > abs(dx) + config.TILE:
                return True  # past the target (a miss), not into a wall
        return True

    def arrow_gravity(self):
        arrow = content.entities[self.spec()['arrow']]
        return self.scene.space.gravity[1] * arrow.gravity_scale

    def update_shoot(self, dt):
        bow = self.spec()
        player = self.foe()
        self.shot_timer -= dt
        if player is None or player.dead or not self.aware or getattr(self, 'stunned', 0.0) > 0:
            self.draw_timer = None
            return
        visible, _ = self.in_range(player)
        # only a shot that gets there: with a block in the way of its arrow it walks somewhere else (update_walk)
        self.clear_left -= dt
        if visible and self.clear_left <= 0:
            self.clear_left = bow.get('check_interval', 0.2)
            self.clear = self.clear_shot(player)
        # never from off the player's screen (Living.may_target)
        visible = visible and self.clear and self.may_target(player, 'shoot')
        dx, dy = player.center_x - self.center_x, player.center_y - self.center_y
        if visible:
            self.face(1 if dx >= 0 else -1)
            self.aim = launch_angle(dx, dy, bow['speed'], self.arrow_gravity())
        if self.draw_timer is not None:
            self.draw_timer -= dt
            if not visible:
                self.draw_timer = None
            elif self.draw_timer <= 0:
                self.draw_timer = None
                # with `recheck` it looks again as it lets go (you moved during a long windup): no clean shot, no shot
                if bow.get('recheck') and not self.clear_shot(player):
                    self.clear, self.clear_left = False, bow.get('check_interval', 0.2)
                    return
                self.shot_timer = random.uniform(*bow['cooldown'])
                self.shoot()
        elif visible and self.shot_timer <= 0:
            self.draw_timer = bow['draw_time']
            self.sound('attack')

    def shoot(self):
        bow = self.spec()
        angle = self.aim + math.radians(random.uniform(-bow['spread'], bow['spread']))
        hx, hy = bow['hand_offset']
        x, y = self.center_x + hx * self.facing, self.center_y + hy
        velocity = (math.cos(angle) * bow['speed'] * self.facing, -math.sin(angle) * bow['speed'])
        arrow = content.entities.create(bow['arrow'], x, y, world=self.world, velocity=velocity, owner=self)
        self.scene.add(arrow)
        audio.play(bow['sound'], x, y)

    def update_walk(self, dt, player, distance):
        bow = self.spec()
        target = self.foe()
        if target is not None and not target.dead and self.aware and getattr(self, 'stunned', 0.0) <= 0:
            visible, dist = self.in_range(target)
            # off the player's screen it can't shoot (Living.may_target): it walks on until it's in view
            visible = visible and self.clear and self.may_target(target, 'shoot')
            # a moment of memory: losing sight for a frame (a ledge corner) doesn't send it walking again
            self.sight_left = bow['sight_memory'] if visible else max(0.0, self.sight_left - dt)
            # in the air it finishes the jump it started: stopping there drops it back under the ledge, where it
            # can't see you, so it would jump again forever
            if (visible or self.sight_left > 0) and self.on_ground and self.leap_to is None:
                away = -1 if target.center_x >= self.center_x else 1
                # backs off when you're too close, but never off a ledge or into a wall; with `retreat_level` only
                # when you're about as high as it (a step down loses the shot it just climbed up to get), and
                # `retreat_margin` px more of floor behind it (so it stops before it slides off the edge)
                level = bow.get('retreat_level')
                high = level is not None and self.y + self.height - (target.y + target.height) > level * config.TILE
                retreat = (dist < bow['keep_distance'] and self.draw_timer is None and not high
                           and not self.touching_wall(away) and not self.over_gap(away, bow.get('retreat_margin', 0)))
                self.move(dt, away if retreat else 0)
                return
        super().update_walk(dt, player, distance)

    def held_pose(self):
        bow = self.definition.bow
        return bow['item'], bow['scale'], bow['hand_offset'], bow['image_angle'] - math.degrees(self.aim)

    def draw(self):
        if self.dying is None and not self.destroyed:
            self.queue_held()
