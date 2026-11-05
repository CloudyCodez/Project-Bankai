import json,sqlite3,struct,unittest
from unittest.mock import patch
from pathlib import Path
import progression,development,avatar,story
from wire import SCHEMA,encode,decode

class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
        self.db.execute('CREATE TABLE avatars(uid INTEGER PRIMARY KEY,base_type INTEGER,last_name TEXT,first_name TEXT,custom BLOB)')
        progression.setup(self.db)
        self.cid=1002024
        self.db.execute('INSERT INTO characters VALUES(?,?,1,0,0,1)',(1,self.cid));self.db.commit()
    def tearDown(self):self.db.close()
    def call(self,c,v,handler=progression.handle):
        contract=SCHEMA['commands'][str(c)]
        body=struct.pack('<Hq',c,1)+encode(contract['request'],v)
        result=handler(self.db,1,c,body);offset=0;out={}
        for field in SCHEMA['types'][contract['response']][1:]:out[field['name']],offset=decode(field['type'],result,offset)
        self.assertEqual(offset,len(result));return out
    def test_soul_conversion_updates_rank_and_stats_once(self):
        soul=next(r for r in progression.table('ItemSoul') if r['character_id']==self.cid)
        initial=progression.character(self.db,1,(self.cid,1,0,0,1))
        req=dict(characterId=self.cid,items=[dict(itemId=410000004,itemNum=300)],nonce=1)
        converted=self.call(4120,req)
        self.assertEqual(converted['composedItem']['item']['itemCount'],300)
        self.assertEqual(self.call(4120,req),converted)
        info=progression.character(self.db,1,(self.cid,1,0,0,1))
        self.assertEqual(info['soulRank'],3);self.assertGreater(info['sp'],initial['sp'])
        self.assertEqual(self.db.execute('SELECT quantity FROM wallet WHERE item_id=?',(soul['item_id'],)).fetchone()[0],300)
        with self.assertRaises(ValueError):self.call(4120,dict(characterId=self.cid,items=[dict(itemId=410000001,itemNum=1)],nonce=2))
    def test_character_arts_roll_confirm_restore_and_reject_forgery(self):
        spec=next(r for r in progression.table('CharacterSpec') if r['character_id']==self.cid)
        req=dict(characterId=self.cid,artsType=1,artsId=spec['normal_arts1_spec_id'],artsAbilityId=100,nonce=1)
        result=self.call(4867,req)
        self.assertEqual(result,self.call(4867,req))
        pending=self.call(4869,{})
        self.assertEqual(pending['lotteryResult'],result['lotteryResult'])
        self.assertEqual(pending['lotteryStatus'],1)
        with self.assertRaises(ValueError):self.call(4868,dict(artsAbilityId=123,nonce=2))
        self.call(4868,dict(artsAbilityId=result['lotteryResult'],nonce=3))
        self.assertEqual(self.call(4869,{})['lotteryStatus'],0)
        row=self.db.execute('SELECT character_id,level,exp,grade,registered FROM characters WHERE character_id=?',(self.cid,)).fetchone()
        self.assertEqual(progression.character(self.db,1,row)['arts1AbilityId'],result['lotteryResult'])
        with self.assertRaises(ValueError):self.call(4867,dict(req,artsType=0,nonce=4))
    def test_auto_matching_exp_reaches_previewed_grade_cap_and_replays_once(self):
        cap=next(r['level_cap'] for r in progression.table('CharacterGrade') if r['character_rarity']==4 and r['character_grade_id']==0)
        required=next(r['exp_total'] for r in progression.table('CharacterLevel') if r['character_rarity']==4 and r['level']==cap)
        material=next(r for r in progression.table('ItemExp') if r['item_id']==300000004)
        count=(required+material['attribute_exp_value']-1)//material['attribute_exp_value']
        req=dict(characterId=self.cid,items=[dict(itemId=material['item_id'],itemNum=count)],nonce=1)
        result=self.call(4865,req)
        self.assertEqual(result['level'],cap)
        self.assertEqual(result['charaExp'],count*material['attribute_exp_value'])
        self.assertEqual(self.call(4865,req),result)
        self.assertEqual(self.db.execute('SELECT exp FROM characters WHERE character_id=?',(self.cid,)).fetchone()[0],result['charaExp'])
    def test_nonmatching_exp_uses_base_value(self):
        material=next(r for r in progression.table('ItemExp') if r['item_id']==300000014)
        result=self.call(4865,dict(characterId=self.cid,items=[dict(itemId=material['item_id'],itemNum=1)],nonce=1))
        self.assertEqual(result['charaExp'],material['exp_value'])
    def test_universal_and_matching_attribute_shards_keep_renewable_balance(self):
        with patch('gameplay.materials',return_value=True):
            for nonce,item in enumerate((411000504,410000004),1):
                req=dict(characterId=self.cid,items=[dict(itemId=item,itemNum=100)],nonce=nonce)
                reply=self.call(4120,req)
                remaining=reply['consumedItemList'][0]['itemIns']
                self.assertEqual(int.from_bytes(bytes(remaining['itemNum']),'big'),600)
                self.assertEqual(remaining['realVar'],600)
                self.assertEqual(reply['composedItem']['item']['itemCount'],100)
                self.assertEqual(self.call(4120,req),reply)
    def test_vanilla_shards_deduct_only_selected_count_and_wrong_attribute_rolls_back(self):
        with patch('gameplay.materials',return_value=False):
            for item in (411000504,410000004,410000014):
                progression.give(self.db,1,41,item,450)
            self.db.commit()
            for nonce,item in enumerate((411000504,410000004),1):
                req=dict(characterId=self.cid,items=[dict(itemId=item,itemNum=100)],nonce=nonce)
                reply=self.call(4120,req)
                self.assertEqual(int.from_bytes(bytes(reply['consumedItemList'][0]['itemIns']['itemNum']),'big'),350)
                self.assertEqual(self.db.execute('SELECT quantity FROM wallet WHERE item_type=41 AND item_id=?',(item,)).fetchone()[0],350)
                self.assertEqual(self.call(4120,req),reply)
            before=self.db.execute('SELECT * FROM wallet ORDER BY item_type,item_id').fetchall()
            with self.assertRaises(ValueError):
                self.call(4120,dict(characterId=self.cid,items=[dict(itemId=411000504,itemNum=100),dict(itemId=410000014,itemNum=100)],nonce=3))
            self.assertEqual(self.db.execute('SELECT * FROM wallet ORDER BY item_type,item_id').fetchall(),before)
    def test_avatar_level_grade_and_arts_persist(self):
        root=Path(__file__).resolve().parents[1]
        avatar.handle(self.db,root,1,4880,b'\0'*10)
        leveled=self.call(4865,dict(characterId=1001010,items=[dict(itemId=300000001,itemNum=100)],nonce=1))
        self.assertGreater(leveled['level'],1)
        self.call(4866,dict(characterId=1001010,nonce=2))
        saved,_=decode('ALMA.Api.AvatarInfo',avatar.handle(self.db,root,1,4880,b'\0'*10))
        self.assertEqual(saved['level'],leveled['level']);self.assertEqual(saved['grade'],1)
        result=self.call(4867,dict(characterId=1001010,artsType=1,artsId=921001011,artsAbilityId=100,nonce=3))
        self.call(4868,dict(artsAbilityId=result['lotteryResult'],nonce=4))
        self.assertEqual(next(r for r in self.call(4128,{})['artsList'] if r['artsId']==921001011)['artsAbilityId'],result['lotteryResult'])
    def test_bond_gauges_battle_gate_rewards_and_replay(self):
        development.gain_bonds(self.db,1,[self.cid],1)
        self.db.execute('UPDATE bonds SET points=5000 WHERE uid=1 AND character_group=100202');self.db.commit()
        rewards=[]
        for n in range(25):
            req=dict(characterGroupId=100202,nonce=n+1)
            reply=self.call(4872,req);rewards+=reply['levelUpRewards']
            self.assertEqual(reply,self.call(4872,req))
        self.assertEqual(reply['bondLevel'],5);self.assertEqual(reply['bondBattleFlag'],1)
        self.assertEqual(len(rewards),5)
        self.assertEqual(self.call(4872,dict(characterGroupId=100202,nonce=30))['consumeBondPoint'],4500)
        session=self.call(4886,dict(characterGroupId=100202,bondBattleLevel=5,tacticsSlotId=1,battleCharacter1Id=self.cid,battleCharacter2Id=0,nonce=31))['sessionInfo']
        self.assertEqual(self.call(4888,{})['battleStatus'],1)
        end=dict(sessionInfo=session,result=1,battleInfoList=[],nonce=32)
        win=self.call(4887,end);before=self.db.execute('SELECT * FROM wallet').fetchall()
        self.assertTrue(win['clearRewards'])
        self.assertEqual(win,self.call(4887,dict(end,nonce=33)))
        self.assertEqual(before,self.db.execute('SELECT * FROM wallet').fetchall())
        self.assertEqual(self.call(4873,dict(page=1))['bondInfos'][0]['completedBondBattleLevel'],5)
        self.assertGreater(self.call(4872,dict(characterGroupId=100202,nonce=34))['consumeBondPoint'],4500)
    def test_bond_battle_loss_does_not_grant_clear(self):
        development.bond_state(self.db,1,100202)
        self.db.execute('UPDATE bonds SET consumed=4500');self.db.commit()
        session=self.call(4886,dict(characterGroupId=100202,bondBattleLevel=5,tacticsSlotId=1,battleCharacter1Id=self.cid,battleCharacter2Id=0,nonce=1))['sessionInfo']
        self.assertEqual(self.call(4887,dict(sessionInfo=session,result=2,battleInfoList=[],nonce=2))['clearRewards'],[])
        self.assertEqual(development.bond_state(self.db,1,100202)['completedBondBattleLevel'],0)
    def test_story_wins_award_bonds_once_not_on_loss_or_replayed_result(self):
        session=self.call(4438,dict(partyId=1,storyId=10101,mapId=1,difficulty=1,nonce=1),story.handle)['sessionInfo']
        self.call(4440,dict(sessionInfo=session,nextStageId=14,nonce=2),story.handle)
        self.call(4441,dict(sessionInfo=session,battleCharacters=[dict(position=0,characterId=self.cid,characterType=0)],nonce=3),story.handle)
        end=dict(sessionInfo=session,result=1,nonNpcBattlePartyHealth=[],npcEnemyCharacter1Health=0,npcEnemyCharacter2Health=0,npcEnemyCharacter3Health=0,battleInfoList=[],nonce=4)
        win=self.call(4448,end,story.handle)
        self.assertEqual(win['bondPointGainInfoList'],[dict(characterGroupId=100202,bondPoint=20)])
        self.assertEqual(self.call(4448,dict(end,nonce=5),story.handle)['bondPointGainInfoList'],[])
        self.assertEqual(development.bond_state(self.db,1,100202)['bondPoint'],20)
    def test_all_recovered_multi_packs_have_expected_counts_and_bonus_tables(self):
        nonce=1
        for pack in progression.table('GashaPack'):
            tables=[r for r in progression.table('GashaTable') if r['gasha_pack_id']==pack['gasha_pack_id']]
            result=self.call(4688,dict(gashaId=pack['gasha_pack_id'],nonce=nonce));nonce+=1
            self.assertEqual(len(result['gashaRewardList']),sum(r['lottery_num'] for r in tables))
            rewards=[r for r in progression.table('GashaReward') if r['reward_pack_id']==pack['reward_pack_id']]
            self.assertEqual(len(result['bonusItemList']),len(rewards))
    def test_native_sp_bonus_formula_and_persistence(self):
        soul=next(r for r in progression.table('ItemSoul') if r['character_id']==self.cid)
        progression.give(self.db,1,40,soul['item_id'],700)
        self.db.execute('UPDATE characters SET grade=3,level=120 WHERE uid=1 AND character_id=?',(self.cid,));self.db.commit()
        row=self.db.execute('SELECT character_id,level,exp,grade,registered FROM characters WHERE uid=1 AND character_id=?',(self.cid,)).fetchone()
        value=progression.character(self.db,1,row)
        spec=next(r for r in progression.table('CharacterSpec') if r['character_id']==self.cid)
        self.assertEqual(value['soulRank'],7)
        self.assertEqual(value['sp'],(spec['initial_sp']+119*spec['sp_per_level'])*145//100)
    def test_complete_bond_track_reaches_twenty_and_stops_cleanly(self):
        development.bond_state(self.db,1,100202)
        self.db.execute('UPDATE bonds SET points=20000');self.db.commit()
        nonce=100;reward_count=0
        for level in range(1,21):
            for gauge in range(5):
                result=self.call(4872,dict(characterGroupId=100202,nonce=nonce));nonce+=1
                reward_count+=len(result['levelUpRewards'])
            self.assertEqual(result['bondLevel'],level)
            if level%5==0:
                session=self.call(4886,dict(characterGroupId=100202,bondBattleLevel=level,tacticsSlotId=1,battleCharacter1Id=self.cid,battleCharacter2Id=0,nonce=nonce))['sessionInfo'];nonce+=1
                self.call(4887,dict(sessionInfo=session,result=4,battleInfoList=[],nonce=nonce));nonce+=1
        self.assertEqual(reward_count,20)
        final=self.call(4872,dict(characterGroupId=100202,nonce=nonce))
        self.assertEqual(final['bondLevel'],20);self.assertEqual(final['consumeBondPoint'],18000)
        self.assertEqual(final['levelUpRewards'],[]);self.assertEqual(final['bondBattleFlag'],0)
    def test_testing_mode_maxes_all_recovered_bonds_without_reward_duplicates(self):
        with patch('development.auto_max_bonds',return_value=True):
            rows=self.call(4873,dict(page=1))['bondInfos']
            self.assertEqual(len(rows),len(progression.table('BondGroup')))
            self.assertTrue(all(r['bondLevel']==20 and r['completedBondBattleLevel']==20 for r in rows))
            for nonce in (1,2):
                reply=self.call(4872,dict(characterGroupId=100202,nonce=nonce))
                self.assertEqual(reply['levelUpRewards'],[])
                self.assertEqual(reply['bondBattleFlag'],0)
    def test_summon_guaranteed_pools_bonuses_and_persistent_counts(self):
        with patch('secrets.randbelow',return_value=0):
            multi=self.call(4688,dict(gashaId=711,nonce=1))
        self.assertEqual(len(multi['gashaRewardList']),10)
        self.assertEqual(multi['bonusItemList'][0]['item']['itemCount'],10)
        self.assertEqual(multi['bonusItemList'][0]['item']['itemId'],121010001)
        self.assertEqual(multi,self.call(4688,dict(gashaId=711,nonce=1)))
        info=self.call(4689,dict(page=1))['gashaInfoList']
        self.assertEqual(next(r for r in info if r['gashaPackId']==711)['currentDrawCount'],1)
        self.assertEqual(self.db.execute('SELECT quantity FROM wallet WHERE item_id=121010001').fetchone()[0],10)
        tables=[r for r in progression.table('GashaTable') if r['gasha_pack_id']==711]
        self.assertEqual(sorted(r['lottery_num'] for r in tables),[1,9])
        guaranteed=next(r for r in tables if r['lottery_num']==1)['gasha_table_id']
        choices={r['item_id'] for r in progression.table('GashaTableItem') if r['gasha_table_id']==guaranteed and r['weight']>0}
        self.assertIn(multi['gashaRewardList'][-1]['item']['itemId'],choices)
    def test_consecutive_multis_keep_currency_and_send_cumulative_souls(self):
        soul=next(r for r in progression.table('ItemSoul') if r['character_id']==self.cid)
        reward=dict(item_type=40,item_id=soul['item_id'],item_num=100,weight=1)
        original=progression.table
        def tables(name):
            if name=='GashaTableItem':return [dict(reward,gasha_table_id=n) for n in (710,711)]
            return original(name)
        with patch.object(progression,'table',side_effect=tables):
            for nonce in range(1,4):
                result=self.call(4688,dict(gashaId=711,nonce=nonce))
                self.assertEqual(int.from_bytes(bytes(result['consumeItem']['itemNum']),'big'),999999)
                counts=[int.from_bytes(bytes(r['itemInsList'][0]['itemNum']),'big') for r in result['gashaRewardList']]
                self.assertEqual(counts,list(range((nonce-1)*1000+100,nonce*1000+1,100)))
                before=self.db.execute('SELECT quantity FROM wallet WHERE item_id=?',(soul['item_id'],)).fetchone()[0]
                self.assertEqual(result,self.call(4688,dict(gashaId=711,nonce=nonce)))
                self.assertEqual(before,self.db.execute('SELECT quantity FROM wallet WHERE item_id=?',(soul['item_id'],)).fetchone()[0])
        row=self.db.execute('SELECT character_id,level,exp,grade,registered FROM characters WHERE character_id=?',(self.cid,)).fetchone()
        self.assertEqual(progression.character(self.db,1,row)['soulRank'],7)

if __name__=='__main__':unittest.main()
