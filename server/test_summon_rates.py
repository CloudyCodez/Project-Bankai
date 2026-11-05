import unittest
from fractions import Fraction
from summon_rates import boosted_pool,four_star_souls
from progression import table
class RateTests(unittest.TestCase):
 def test_every_recovered_pool_doubles_exactly_and_preserves_relative_odds(self):
  stars=four_star_souls()
  for name,key in [('GashaTableItem','gasha_table_id'),('RetryGashaTable','fixed_flag')]:
   rows=table(name)
   for ident in {r[key] for r in rows}:
    pool=[r for r in rows if r[key]==ident and r['weight']>0];boost=boosted_pool(pool)
    high=lambda rs:sum(r['weight'] for r in rs if r.get('item_type',40)==40 and r['item_id'] in stars)
    before=Fraction(high(pool),sum(r['weight'] for r in pool));after=Fraction(high(boost),sum(r['weight'] for r in boost));self.assertEqual(after,min(before*2,1))
    self.assertEqual([(r['item_id'],r['item_num'] if 'item_num' in r else 1) for r in pool],[(r['item_id'],r['item_num'] if 'item_num' in r else 1) for r in boost])

 def test_within_rarity_relative_weights_are_unchanged(self):
  stars=four_star_souls()
  for ident in {r['gasha_table_id'] for r in table('GashaTableItem')}:
   pool=[r for r in table('GashaTableItem') if r['gasha_table_id']==ident and r['weight']>0];after=boosted_pool(pool)
   for group in (True,False):
    pairs=[(a,b) for a,b in zip(pool,after) if (a['item_type']==40 and a['item_id'] in stars)==group and b['weight']>0]
    if pairs:
     a,b=pairs[0]
     for x,y in pairs:self.assertEqual(x['weight']*b['weight'],y['weight']*a['weight'])
