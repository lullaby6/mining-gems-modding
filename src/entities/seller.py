import math, random
from src import config, content, hooks
from src.entities.miner import Miner
from src.inventory import limit

HOST_KEY = '__host__'


def sell_price(item_id):
    # what the seller pays for an item: (coins, lot), `lot` of them for that many coins, from seller.json >
    # trade.buys (one table for every item, mods patch it); None if he doesn't buy it
    entry = content.entities[config.SELLER['entity']].trade.get('buys', {}).get(item_id)
    if not entry or not entry.get('price'):
        return None
    return entry['price'], max(1, entry.get('lot', 1))


def player_key(name=None):
    return f'p:{name}' if name else HOST_KEY


def offer_left(offer, key=HOST_KEY):
    cap = offer.get('left')
    if cap is None:
        return None
    bought = (offer.get('bought') or {}).get(key, 0)
    return max(0, cap - bought)


def record_buy(offer, key=HOST_KEY):
    cap = offer.get('left')
    if cap is None:
        return False
    bought = offer.setdefault('bought', {})
    used = bought.get(key, 0)
    if used >= cap:
        return False
    bought[key] = used + 1
    return True


def stock_left(offer, rng):
    # how many times it can be bought: the offer's `max` (a number or a [min, max] range), or 1 for items that
    # don't stack (weapons, tools); None = no limit
    most = offer.get('max')
    if isinstance(most, list):
        return rng.randint(*most)
    if most is not None:
        return most
    return 1 if limit(offer['item']) == 1 else None


def roll_offer(offer, rng):
    price = offer['price']
    return dict(offer, price=rng.randint(*price) if isinstance(price, list) else price, left=stock_left(offer, rng))


def roll_stock(spec, rng):
    if isinstance(spec, list):
        return [dict(o, left=stock_left(o, rng)) for o in spec]
    offers = [roll_offer(o, rng) for o in spec['base']]
    pool = list(spec['random'])
    # at most `max_extra` offers besides the base ones (a group like bow + arrows counts as 2)
    most = len(offers) + spec['max_extra']
    for _ in range(rng.randint(*spec['picks'])):
        pool = [g for g in pool if len(offers) + g.get('pick', len(g['offers'])) <= most]
        if not pool:
            break
        group = rng.choices(pool, weights=[g['weight'] for g in pool])[0]
        pool.remove(group)
        chosen = (rng.sample(group['offers'], min(group['pick'], len(group['offers'])))
                  if group.get('pick') else group['offers'])
        offers += [roll_offer(o, rng) for o in chosen]
    return offers


class Seller(Miner):
    def __init__(self, definition, x, y, world=None, stock='surface', intro=False, arrived=False, offers=None, seed=None,
                 roaming=False):
        super().__init__(definition, x, y, world=world)
        self.trade = definition.trade
        self.stock, self.intro, self.arrived = stock, intro, arrived
        self.offers = offers if offers is not None else roll_stock(self.trade['stock'][stock], random.Random(seed))
        if offers is None:
            self.offers = hooks.modify('shop_stock', self.offers, self)
        for offer in self.offers:
            if 'left' not in offer:  # saves from before the stock limits
                offer['left'] = stock_left(offer, random.Random(seed))
        self.says, self.says_time = None, 0.0
        self.image_alpha = 255 if arrived else 0
        self.best, self.stuck, self.leaving = math.inf, 0.0, False
        # roaming: he's exploring the cave on his own (a chance meeting) until he sees you close by (`trade.roam_notice`)
        # departing: you went too far away, he fades out and is gone
        self.roaming, self.departing = roaming, False

    def damage(self, *args, **kwargs):
        return False

    def distance_to(self, player):
        return math.hypot(player.center_x - self.center_x, player.center_y - self.center_y) / config.TILE

    def can_talk(self, player):
        return player is not None and not player.dead and self.distance_to(player) <= self.trade['talk_range']

    def say(self, text):
        self.says, self.says_time = text, self.trade['greet_time']

    def update_awareness(self, player, distance):
        if self.roaming and player is not None and distance <= self.trade['roam_notice'] and self.sees(player):
            self.roaming = False
        self.aware = player is not None and not self.arrived and not self.roaming and not self.departing

    def update_wander(self, dt):
        if self.roaming and not self.departing:
            super().update_wander(dt)
        else:
            self.wandering = False

    def depart(self):
        self.departing, self.path, self.dig = True, None, None

    def update(self):
        player = getattr(self.scene, 'player', None)
        self.says_time = max(0.0, self.says_time - self.dt)
        fade = round(255 * self.dt / self.trade['fade_in'])
        self.image_alpha = max(0, self.image_alpha - fade) if self.leaving or self.departing else min(255, self.image_alpha + fade)
        if self.departing and self.image_alpha == 0:
            self.destroy()
            return
        if player is not None and not self.arrived and not self.departing and self.on_ground and \
                self.distance_to(player) <= self.trade['arrive'] and \
                self.world.raycast(self.center_x, self.center_y, player.center_x, player.center_y) is None:
            self.arrived, self.roaming, self.path, self.dig = True, False, None, None
            self.scene.game.emit('seller_arrived', self)
        if player is not None and not self.arrived and not self.roaming and not self.departing:
            self.update_stuck(player)
        super().update()
        if self.arrived and player is not None:
            self.face(1 if player.center_x >= self.center_x else -1)

    def update_stuck(self, player):
        rule, distance = self.trade['stuck'], self.distance_to(player)
        if distance < self.best - rule['progress']:
            self.best, self.stuck = distance, 0.0
            return
        self.stuck += self.dt
        if self.stuck >= rule['time']:
            self.leaving = True
        if self.leaving and (self.image_alpha == 0 or not self.scene.game.camera.is_rect_visible(*self.outer_rect)):
            self.scene.relocate_seller()

    def relocate(self, x, y):
        self.set_position(x, y)
        self.velocity, self.path, self.dig = (0.0, 0.0), None, None
        self.best, self.stuck, self.image_alpha, self.leaving = math.inf, 0.0, 0, False

    def to_save(self):
        return dict(x=round(self.x, 2), y=round(self.y, 2), stock=self.stock, intro=self.intro, arrived=self.arrived,
                    offers=self.offers, roaming=self.roaming)
