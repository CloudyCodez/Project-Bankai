import unittest,sqlite3,struct,json,tempfile
from unittest.mock import patch
from pathlib import Path
import gameplay,progression,development,reconnaissance,home
from wire import SCHEMA,encode,decode

class VanillaTests(unittest.TestCase):
 def setUp(self):
  self.mode=patch('gameplay.custom',return_value=False);self.mode.start()
  self.db=sqlite3.connect(':memory:')
  self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
  progression.setup(self.db)
 def tearDown(self):self.db.close();self.mode.stop()
 def call(self,c,**v):
  handler=reconnaissance.handle if c in reconnaissance.COMMANDS else progression.handle
  raw=handler(self.db,1,c,struct.pack('<Hq',c,1)+encode(SCHEMA['commands'][str(c)]['request'],v));out={};off=0
  for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:out[f['name']],off=decode(f['type'],raw,off)
  self.assertEqual(off,len(raw));return out
 def test_inventory_and_roster_do_not_top_up(self):
  for c in (4112,4113,4119,4121,4146,4149,4150):self.assertEqual(self.call(c)['items'],[] if c not in (4149,4150) else [{'itemId':140000001 if c==4149 else 180000001,'itemNum':0}])
  additions=self.call(4118,page=1)['items']
  self.assertEqual({r['characterId'] for r in additions},{group*10+star for group in (101503,102802) for star in range(1,5)})
  self.assertTrue(all(r['soulRank']==7 for r in additions))
  self.assertEqual(gameplay.stones(self.db,1),(0,0));self.assertFalse(development.auto_max_bonds())
 def test_summon_spends_earned_currency_once_and_keeps_replay_balance(self):
  m=next(r for r in progression.table('GashaPack') if r['consume_item_type']==10 and r['consume_item_num']>0)
  with self.assertRaises(ValueError):self.call(4688,gashaId=m['gasha_pack_id'],nonce=1)
  progression.give(self.db,1,10,100000001,m['consume_item_num']+75);self.db.commit()
  out=self.call(4688,gashaId=m['gasha_pack_id'],nonce=2)
  self.assertEqual(out['consumeItem']['realVar'],75)
  self.assertEqual(gameplay.stones(self.db,1),(0,75))
  self.assertEqual(out,self.call(4688,gashaId=m['gasha_pack_id'],nonce=2))
  self.assertEqual(gameplay.stones(self.db,1),(0,75))
 def test_level_and_grade_require_earned_materials(self):
  self.db.execute('INSERT INTO characters VALUES(1,1002024,1,0,0,0)');self.db.commit()
  with self.assertRaises(ValueError):self.call(4865,characterId=1002024,items=[dict(itemId=300000001,itemNum=1)],nonce=1)
  progression.give(self.db,1,30,300000001,2);self.db.commit()
  self.call(4865,characterId=1002024,items=[dict(itemId=300000001,itemNum=1)],nonce=2)
  self.assertEqual(self.db.execute('SELECT quantity FROM wallet WHERE item_id=300000001').fetchone()[0],1)
  with self.assertRaises(ValueError):self.call(4866,characterId=1002024,nonce=3)
 def test_config_defaults_to_custom_and_honors_vanilla(self):
  self.mode.stop()
  with tempfile.TemporaryDirectory() as folder,patch('gameplay.CONFIG',Path(folder)/'gameplay.json'):
   self.assertTrue(gameplay.custom())
   gameplay.CONFIG.write_text(json.dumps(dict(mode='vanilla')));self.assertFalse(gameplay.custom())
   self.assertEqual(gameplay.database_name(),'players-vanilla.sqlite3')
   gameplay.CONFIG.write_text(json.dumps(dict(mode='custom')));self.assertTrue(gameplay.custom())
   self.assertEqual(gameplay.database_name(),'players.sqlite3')
  self.mode.start()
 def test_bond_idle_read_does_not_disconnect(self):
  status=self.call(4888)
  self.assertEqual(status['battleStatus'],0);self.assertEqual(status['sessionInfo'],dict(sessionKey=''))
 def test_vanilla_starter_mail_claims_once_with_custom_message(self):
  import economy
  def call(c,**v):
   raw=economy.handle(self.db,1,c,struct.pack('<Hq',c,1)+encode(SCHEMA['commands'][str(c)]['request'],v));out={};off=0
   for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:out[f['name']],off=decode(f['type'],raw,off)
   return out
  boxes=call(4353,page=1)['presentBoxList']
  self.assertEqual({(r['itemType'],r['itemId'],r['itemNum']) for r in boxes},{(10,100000001,30000),(15,150000004,100)})
  self.assertTrue(all(r['titleDefType']==2 for r in boxes))
  self.assertEqual(call(4104,customMessageId=economy.TESTER_MESSAGE_ID)['message'],'Thank you for testing Project: Bankai!')
  ids=[r['presentBoxId'] for r in boxes]
  result=call(4355,presentBoxIds=ids,nonce=71)
  self.assertEqual(result,call(4355,presentBoxIds=ids,nonce=71))
  self.assertEqual(call(4353,page=1)['presentCount'],0)
  self.assertEqual(gameplay.stones(self.db,1),(0,30000))
  self.assertEqual(self.db.execute('SELECT quantity FROM wallet WHERE item_type=15 AND item_id=150000004').fetchone()[0],100)

if __name__=='__main__':unittest.main()
