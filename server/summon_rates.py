"""Exact doubled four-star probability, retaining relative weights within rarity."""
from math import gcd
from functools import lru_cache

@lru_cache(None)
def four_star_souls():
    from progression import table
    return frozenset(r['item_id'] for r in table('ItemSoul') if r['tier']==4)

def boosted_pool(pool):
    stars=four_star_souls()
    high=sum(r['weight'] for r in pool if r.get('item_type',40)==40 and r['item_id'] in stars)
    low=sum(r['weight'] for r in pool)-high
    if not high or not low:return pool
    if high>=low:return [dict(r,weight=r['weight'] if r.get('item_type',40)==40 and r['item_id'] in stars else 0) for r in pool]
    divisor=gcd(high,low)
    return [dict(r,weight=r['weight']*(2*low//divisor if r.get('item_type',40)==40 and r['item_id'] in stars else (low-high)//divisor)) for r in pool]
