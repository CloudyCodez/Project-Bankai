import sqlite3,struct,unittest
from unittest.mock import patch
import myroom,home
from progression import table,setup
from wire import SCHEMA,encode,decode

class MyRoomTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
        setup(self.db)
    def tearDown(self):self.db.close()
    def call(self,c,v,uid=1):
        contract=SCHEMA['commands'][str(c)]
        raw=myroom.handle(self.db,uid,c,struct.pack('<Hq',c,1)+encode(contract['request'],v))
        out={};offset=0
        for f in SCHEMA['types'][contract['response']][1:]:out[f['name']],offset=decode(f['type'],raw,offset)
        self.assertEqual(offset,len(raw));return out
    def test_furniture_inventory_and_saved_room_are_account_scoped(self):
        self.assertEqual(set(self.call(4145,dict(page=1))['items']),{r['item_id'] for r in table('ItemFurniture')})
        room=self.call(4944,{})
        self.assertEqual(room['visitorCharacterGroupId'],-1)
        self.assertEqual(room['isDailyRewardReceived'],0)
        furniture=dict(alcoveLeftItemId=210070001,alcoveCenterItemId=210050001,alcoveRightItemId=-1,wallItemId=210250001)
        interior=dict(wallPaperColor=2,wallPaperPatternId=5)
        self.call(4947,dict(furnitureInfo=furniture,interiorInfo=interior))
        self.assertEqual(self.call(4944,{})['furnitureInfo'],furniture)
        self.assertEqual(self.call(4944,{})['interiorInfo'],interior)
        self.assertNotEqual(self.call(4944,{},uid=2)['furnitureInfo'],furniture)
        invalid=dict(furniture,wallItemId=210070001)
        with self.assertRaises(ValueError):self.call(4947,dict(furnitureInfo=invalid,interiorInfo=interior))
        self.assertEqual(self.call(4944,{})['furnitureInfo'],furniture)
    def test_all_four_visitor_scenarios_and_archives_claim_once(self):
        for n,m in enumerate(r for r in table('ItemFurniture') if r['demo_id']>0):
            selected=self.call(4948,dict(itemId=m['item_id']))
            self.assertEqual(selected['playableDemoId'],m['demo_id'])
            self.assertEqual(self.call(4944,{})['visitorCharacterGroupId'],m['character_group_id'])
            req=dict(demoId=m['demo_id'],nonce=n*3+1)
            reward=self.call(4945,req);self.assertTrue(reward['reward'])
            wallet=self.db.execute('SELECT * FROM wallet').fetchall()
            self.assertEqual(reward,self.call(4945,req))
            self.assertEqual(self.call(4945,dict(req,nonce=n*3+2))['reward'],[])
            self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
            self.assertEqual(self.db.execute('SELECT quantity FROM wallet WHERE item_type=22 AND item_id=?',(m['archive_item_id'],)).fetchone()[0],1)
    def test_daily_claim_retries_and_day_rollover(self):
        with patch('myroom.time.time',return_value=20000*86400),patch('secrets.randbelow',return_value=0):
            first=self.call(4946,dict(nonce=1))
            wallet=self.db.execute('SELECT * FROM wallet').fetchall()
            self.assertEqual(first,self.call(4946,dict(nonce=1)))
            self.assertEqual(first,self.call(4946,dict(nonce=2)))
            self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
            self.assertEqual(self.call(4944,{})['isDailyRewardReceived'],1)
            self.assertFalse(myroom.daily_available(self.db,1))
        with patch('myroom.time.time',return_value=20001*86400),patch('secrets.randbelow',return_value=0):
            self.assertTrue(myroom.daily_available(self.db,1))
            self.call(4946,dict(nonce=3))
            self.assertEqual(self.db.execute('SELECT count(*) FROM myroom_daily').fetchone()[0],2)
    def test_no_scenario_and_invalid_input_do_not_mutate_room(self):
        self.assertEqual(self.call(4948,dict(itemId=210000001))['playableDemoId'],-1)
        before=self.call(4944,{})
        with self.assertRaises(ValueError):self.call(4945,dict(demoId=123,nonce=1))
        with self.assertRaises(ValueError):self.call(4948,dict(itemId=123))
        self.assertEqual(self.call(4944,{}),before)
        self.assertEqual(self.call(4145,dict(page=2))['items'],[])

if __name__=='__main__':unittest.main()
