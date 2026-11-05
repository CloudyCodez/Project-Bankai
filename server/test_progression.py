import sqlite3,struct,unittest
import progression
from wire import encode,decode,SCHEMA

class ProgressionTests(unittest.TestCase):
    def test_daily_shop_lottery_grants_once_and_resets_next_day(self):
        from unittest.mock import patch
        import missions
        request=dict(gashaId=10,platformCode=2,romType=1,nonce=501)
        with patch('progression.time.time',return_value=1793318400):
            first=self.request(5390,request)
            self.assertTrue(first['gashaRewardList'])
            wallet=self.db.execute('SELECT * FROM wallet').fetchall()
            self.assertEqual(first,self.request(5390,request))
            with self.assertRaises(ValueError):self.request(5390,dict(request,nonce=502))
            with self.assertRaises(ValueError):self.request(4688,dict(gashaId=10,nonce=503))
            self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
            counts={r['gashaPackId']:r['currentDrawCount'] for r in self.request(4689,dict(page=1))['gashaInfoList']}
            self.assertEqual(counts[10],1)
            m=next(r for r in progression.table('MissionPlayerMaster') if r['text_id']==701)
            self.assertEqual(missions.current_value(self.db,1,m['curval_ref_id1'],m),1)
        with patch('progression.time.time',return_value=1793318400+86400):
            counts={r['gashaPackId']:r['currentDrawCount'] for r in self.request(4689,dict(page=1))['gashaInfoList']}
            self.assertEqual(counts[10],0)
            self.assertTrue(self.request(5390,dict(request,nonce=504))['gashaRewardList'])
    def test_daily_shop_endpoint_rejects_regular_banner(self):
        with self.assertRaises(ValueError):self.request(5390,dict(gashaId=500,platformCode=2,romType=1,nonce=505))
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
    def tearDown(self):self.db.close()
    def request(self,command,value):
        c=SCHEMA['commands'][str(command)]
        body=struct.pack('<Hq',command,1)+encode(c['request'],value)
        raw=progression.handle(self.db,1,command,body)
        fields=SCHEMA['types'][c['response']][1:];out={};offset=0
        for f in fields:out[f['name']],offset=decode(f['type'],raw,offset)
        self.assertEqual(offset,len(raw));return out
    def test_summon_retry_is_idempotent_and_nonce_is_bound(self):
        first=self.request(4688,{'gashaId':500,'nonce':1})
        self.assertEqual(int.from_bytes(bytes(first['consumeItem']['itemNum']),'big'),999999)
        before=self.db.execute('SELECT * FROM wallet').fetchall()
        self.assertEqual(first,self.request(4688,{'gashaId':500,'nonce':1}))
        self.assertEqual(before,self.db.execute('SELECT * FROM wallet').fetchall())
        with self.assertRaises(ValueError):self.request(4688,{'gashaId':501,'nonce':1})

    def test_multi_summon_native_currency_width(self):
        multi=self.request(4688,{'gashaId':711,'nonce':7})
        self.assertEqual(len(multi['gashaRewardList']),10)
        self.assertEqual(int.from_bytes(bytes(multi['consumeItem']['itemNum']),'big'),999999)
        self.assertEqual(len(multi['consumeItem']['itemNum']),8)
    def test_avatar_combat_loadout_and_slot_survive_reloads(self):
        first=self.request(4871,{})
        self.assertEqual(first['equipmentSlotId'],1)
        loadout=first['tacticsInfos'][0]
        arts={r['artsId'] for r in self.request(4128,{})['artsList']}
        self.assertTrue({loadout[k] for k in ('normalArts1Id','normalArts2Id','specialArtsId','skillArtsId')}.issubset(arts))
        loadout.update(slotId=2,slotName='Test',normalArts1Id=921001015)
        self.request(4870,{'tacticsInfo':loadout})
        self.request(4889,{'equipSlotId':2})
        current=self.request(4871,{})
        self.assertEqual(current['equipmentSlotId'],2)
        self.assertIn(loadout,current['tacticsInfos'])
        self.assertEqual(current,self.request(4871,{}))
        with self.assertRaises(ValueError):self.request(4889,{'equipSlotId':3})
    def test_retry_confirmation_grants_persisted_characters_once(self):
        roll=self.request(4694,{'nonce':2})
        self.assertEqual(len(roll['gashaItemList']),10)
        result=self.request(4695,{'nonce':3})
        self.assertEqual(len(result['result']),10)
        self.assertEqual(result,self.request(4695,{'nonce':3}))
        with self.assertRaises(ValueError):self.request(4695,{'nonce':4})
        self.assertGreater(self.db.execute('SELECT count(*) FROM characters').fetchone()[0],0)
    def test_native_test_variants_and_development_supplies(self):
        roster=self.request(4118,{'page':1})['items']
        self.assertTrue({1002034,1002054,1007024,1007044,1009014}.issubset({r['characterId'] for r in roster}))
        for command in (4112,4113,4146):self.assertTrue(self.request(command,{})['items'])
        info=self.request(4865,{'characterId':1007024,'items':[{'itemId':300000001,'itemNum':100}],'nonce':5})
        self.assertGreater(info['level'],1)
        self.assertEqual(info,self.request(4865,{'characterId':1007024,'items':[{'itemId':300000001,'itemNum':100}],'nonce':5}))

    def test_only_four_star_variants_of_requested_and_updated_groups_granted(self):
        expected={1002034,1002054,1004024,1007024,1007044,1009014,1013014,1014014,1015014,1020034,1027014,1076014}|{group*10+star for group in (101503,102802) for star in range(1,5)}
        self.request(4118,{'page':1})
        ids={r[0] for r in self.db.execute('SELECT character_id FROM characters WHERE uid=1')}
        self.assertEqual(ids,expected)
        self.request(4118,{'page':1})
        self.assertEqual(self.db.execute('SELECT count(*) FROM characters WHERE uid=1').fetchone()[0],20)
        import development
        for cid in sorted(expected):
            if cid//10 in (101503,102802):
                self.assertEqual(development.soul_rank(self.db,1,cid),max(r['soul_rank'] for r in progression.table('SoulRank') if r['rarity']==cid%10))
