import unittest,sqlite3,struct,time,datetime
from unittest.mock import patch
import economy,missions,story
from progression import table,give
from wire import SCHEMA,encode,decode

class EconomyTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:')
  self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
  story.setup(self.db);economy.setup(self.db);missions.setup(self.db);self.db.commit()
 def tearDown(self):self.db.close()
 def request(self,c,**v):
  module=missions if c in missions.COMMANDS else economy
  raw=module.handle(self.db,1,c,struct.pack('<Hq',c,1)+encode(SCHEMA['commands'][str(c)]['request'],v))
  out={};off=0
  for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:out[f['name']],off=decode(f['type'],raw,off)
  self.assertEqual(off,len(raw));return out
 def test_mail_claim_is_atomic_owned_and_replay_safe(self):
  for uid,expiry in [(1,-1),(2,-1),(1,1)]:self.db.execute('INSERT INTO mail(uid,kind,item,quantity,expires) VALUES(?,12,120000001,7,?)',(uid,expiry))
  self.db.commit()
  self.assertEqual(self.request(4353,page=1)['presentCount'],1)
  first=self.request(4355,presentBoxIds=[1,1,2,3],nonce=1)
  self.assertEqual(len(first['givenItemList']),1)
  self.assertEqual(first,self.request(4355,presentBoxIds=[1,1,2,3],nonce=1))
  self.assertEqual(self.request(4355,presentBoxIds=[1],nonce=2)['givenItemList'],[])
  self.assertEqual(economy.balance(self.db,1,12,120000001),7)
 def test_daily_login_boxes_once_and_claim_once(self):
  first=self.request(4360,page=1)['loginBonusBoxList'];self.assertTrue(first)
  self.assertEqual(first,self.request(4360,page=1)['loginBonusBoxList'])
  ids=[r['loginBonusBoxId'] for r in first]
  got=self.request(4361,loginBonusBoxIds=ids,nonce=3)
  self.assertEqual(len(got['givenItemList']),len(ids))
  wallet=self.db.execute('SELECT * FROM wallet').fetchall()
  self.assertEqual(got,self.request(4361,loginBonusBoxIds=ids,nonce=3))
  self.assertEqual(self.request(4361,loginBonusBoxIds=ids,nonce=4)['givenItemList'],[])
  self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
 def test_selection_pack_cost_and_validation(self):
  master=table('ItemSelectPack')[0];ident=master['item_id']
  rows=[r for r in table('SelectPackTable') if r['select_pack_table_id']==master['select_pack_table_id']]
  give(self.db,1,17,ident,2);self.db.commit()
  with self.assertRaises(ValueError):self.request(4144,selectPackId=ident,count=1,selectorIds=[65535],nonce=1)
  self.assertEqual(economy.balance(self.db,1,17,ident),2)
  result=self.request(4144,selectPackId=ident,count=2,selectorIds=[rows[0]['selector_id']],nonce=2)
  self.assertEqual(economy.balance(self.db,1,17,ident),0)
  self.assertEqual(result['items'][0]['item']['itemCount'],rows[0]['item_num']*2)
  self.assertEqual(result,self.request(4144,selectPackId=ident,count=2,selectorIds=[rows[0]['selector_id']],nonce=2))
 def test_exchange_inventory_and_limits(self):
  now=int(time.time()*1000)
  m=next(r for r in table('MedalShopMaster') if r['tradable_count']>0 and r['start_date']<=now<r['end_date'] and r['need_item_num']>0)
  cost=m['need_item_num']*m['tradable_count'];give(self.db,1,m['need_item_type'],m['need_item_id'],cost*2);self.db.commit()
  req=dict(medalShopItemId=m['medal_shop_item_id'],tradeCount=m['tradable_count'],nonce=1)
  out=self.request(5378,**req)
  self.assertEqual(out,self.request(5378,**req))
  self.assertEqual(economy.balance(self.db,1,m['need_item_type'],m['need_item_id']),cost)
  with self.assertRaises(ValueError):self.request(5378,**dict(req,tradeCount=1,nonce=2))
  self.assertEqual(economy.balance(self.db,1,m['need_item_type'],m['need_item_id']),cost)
 def test_monthly_exchange_reset_matches_native_enum(self):
  ts=lambda y,m,d:datetime.datetime(y,m,d,tzinfo=datetime.timezone.utc).timestamp()
  with patch('economy.time.time',return_value=ts(2026,10,1)):a=economy.reset_period(dict(reset_mode=3))
  with patch('economy.time.time',return_value=ts(2026,10,31)):self.assertEqual(a,economy.reset_period(dict(reset_mode=3)))
  with patch('economy.time.time',return_value=ts(2026,11,1)):self.assertNotEqual(a,economy.reset_period(dict(reset_mode=3)))
 def test_story_clear_task_claim_and_player_level_once(self):
  m=table('MissionTaskMaster')[0]
  with self.assertRaises(ValueError):self.request(5443,taskId=m['task_id'],nonce=1)
  self.db.execute('INSERT INTO story_map_clears VALUES(1,10101,1,1,1)');self.db.commit()
  self.assertEqual(self.request(5442)['progStatus'],2)
  result=self.request(5443,taskId=m['task_id'],nonce=2)
  self.assertEqual(result['newPlayerLevel'],2);self.assertTrue(result['plvupRewardList'])
  wallet=self.db.execute('SELECT * FROM wallet').fetchall()
  self.assertEqual(result,self.request(5443,taskId=m['task_id'],nonce=2))
  with self.assertRaises(ValueError):self.request(5443,taskId=m['task_id'],nonce=3)
  self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
 def test_daily_mission_points_not_double_claimed(self):
  missions.bump(self.db,1,10002);self.db.commit()
  result=self.request(5446,pmInsId=1010001,nonce=1)
  self.assertEqual(result['currentPoint'],10)
  self.assertEqual(self.request(5446,pmInsId=1010001,nonce=2)['currentPoint'],10)
  self.assertEqual(result,self.request(5446,pmInsId=1010001,nonce=1))
 def test_grade_requirements_parse_native_text_keys(self):
  self.db.execute('INSERT INTO characters VALUES(1,1002024,80,0,0,0)')
  m=next(r for r in table('MissionPlayerMaster') if r['text_id']==80807)
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),0)
  self.db.execute('UPDATE characters SET grade=1')
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),1)
  m=next(r for r in table('MissionTaskMaster') if r['text_id']==50808)
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),0)
  self.db.execute('INSERT INTO characters VALUES(1,1001010,80,0,1,0)')
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),1)
 def test_agent_level_mission_requires_correct_rarity(self):
  m=next(r for r in table('MissionPlayerMaster') if r['text_id']==80801)
  self.db.execute('INSERT INTO characters VALUES(1,1002023,80,0,0,0)')
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),0)
  self.db.execute('INSERT INTO characters VALUES(1,1002024,10,0,0,0)')
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),10)
 def test_bond_skirmish_requires_actual_completion(self):
  m=next(r for r in table('MissionPlayerMaster') if r['text_id']==2102)
  self.db.execute('INSERT INTO bonds VALUES(1,100202,0,4500,0)')
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),0)
  self.db.execute('UPDATE bonds SET completed=5')
  self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),1)
  for ref,key,threshold in [(2022,'KIZUNA_00020',10),(2023,'KIZUNA_00021',15),(2024,'KIZUNA_00022',20)]:
   later=dict(m,text_param2=key)
   self.assertEqual(missions.current_value(self.db,1,ref,later),0)
   self.db.execute('UPDATE bonds SET completed=?',(threshold,))
   self.assertEqual(missions.current_value(self.db,1,ref,later),1)
 def test_daily_and_weekly_counters_reset_without_lifetime_loss(self):
  daily=next(r for r in table('MissionPlayerMaster') if r['pm_id']==1010001)
  groups={g['pm_group_id']:g for g in table('MissionPlayerGroupMaster')}
  monday=datetime.datetime(2026,10,26,tzinfo=datetime.timezone.utc).timestamp()
  with patch('missions.time.time',return_value=monday):
   missions.bump(self.db,1,10002)
   self.assertEqual(missions.progress(self.db,1,daily,groups[101]),(1,1))
  with patch('missions.time.time',return_value=monday+86400):
   self.assertEqual(missions.progress(self.db,1,daily,groups[101]),(0,1))
   self.assertEqual(missions.progress(self.db,1,daily,groups[102]),(1,1))
  with patch('missions.time.time',return_value=monday+7*86400):
   self.assertEqual(missions.progress(self.db,1,daily,groups[102]),(0,1))
   self.assertEqual(missions.progress(self.db,1,daily),(1,1))
 def test_bulk_claim_returns_next_tier_without_claiming_it(self):
  original=missions.table
  first=next(r for r in original('MissionPlayerMaster') if r['pm_id']==1010001)
  second=dict(first,pm_id=1010002,leading_pm_id1=1010001)
  def tables(name):return [first,second] if name=='MissionPlayerMaster' else original(name)
  missions.bump(self.db,1,10002);self.db.commit()
  with patch('missions.table',side_effect=tables):
   result=self.request(5447,pmGroupInsId=101,nonce=11)
   self.assertEqual([r['pmId'] for r in result['completedPmList']],[1010001])
   self.assertEqual([r['pmId'] for r in result['subPmList']],[1010002])
   self.assertEqual(result['subPmList'][0]['progStatus'],2)
   self.assertEqual(self.request(5446,pmInsId=1010002,nonce=12)['currentPoint'],20)
 def test_story_titles_and_stamina_items_are_account_scoped(self):
  self.assertEqual([r['itemId'] for r in self.request(4148,page=1)['items']],[940000000])
  give(self.db,1,94,940000001,1);give(self.db,2,94,940000002,1)
  give(self.db,1,19,190000001,2);self.db.commit()
  self.assertEqual([r['itemId'] for r in self.request(4148,page=1)['items']],[940000000,940000001])
  self.assertEqual(self.request(4153)['items'],[dict(itemId=190000001,itemNum=2)])
 def test_only_owned_titles_can_be_equipped_and_selection_persists(self):
  import home
  self.db.execute('CREATE TABLE settings(uid INTEGER,key TEXT,value TEXT,PRIMARY KEY(uid,key))')
  def equip(ident):return home.handle(self.db,1,struct.pack('<Hq',4372,1)+encode(SCHEMA['commands']['4372']['request'],dict(itemId=ident)),4372)
  with self.assertRaises(ValueError):equip(940000001)
  with self.assertRaises(ValueError):equip(123)
  give(self.db,1,94,940000001,1);self.db.commit();equip(940000001)
  self.assertEqual(missions.query(self.db,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10016'),1)
  equip(940000001)
  self.assertEqual(missions.query(self.db,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10016'),1)
  import json
  self.assertEqual(json.loads(self.db.execute("SELECT value FROM settings WHERE uid=1 AND key='profile'").fetchone()[0])['itemId'],940000001)
  equip(940000000)
  self.assertEqual(missions.query(self.db,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10016'),2)
 def test_legacy_title_selection_credits_mission_once_on_home(self):
  import home,json
  self.db.execute('CREATE TABLE settings(uid INTEGER,key TEXT,value TEXT,PRIMARY KEY(uid,key))')
  give(self.db,1,94,940000001,1)
  self.db.execute('INSERT INTO settings VALUES(?,?,?)',(1,'profile',json.dumps(dict(itemId=940000001))))
  self.db.commit()
  home.handle(self.db,1,b'\0'*10);home.handle(self.db,1,b'\0'*10)
  self.assertEqual(missions.query(self.db,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10016'),1)

if __name__=='__main__':unittest.main()
