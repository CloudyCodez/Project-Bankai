import sqlite3,struct,unittest
import story
from wire import SCHEMA,encode,decode

class StoryTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
    def tearDown(self):self.db.close()
    def request(self,c,v):
        raw=story.handle(self.db,1,c,struct.pack('<Hq',c,1)+encode(SCHEMA['commands'][str(c)]['request'],v))
        out={};offset=0
        for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:out[f['name']],offset=decode(f['type'],raw,offset)
        self.assertEqual(offset,len(raw));return out
    def test_story_session_resume_rewards_once_and_nonce_replay(self):
        request=dict(partyId=1,storyId=10101,mapId=1,difficulty=1,nonce=1)
        start=self.request(4438,request);session=start['sessionInfo']
        import home
        self.assertEqual(home.story_progress(self.db,1)['inProgressStoryId'],10101)
        self.assertEqual(home.story_progress(self.db,1)['progressStatus'],0)
        self.assertEqual(home.story_progress(self.db,2)['inProgressStageId'],1)
        self.assertNotEqual(story.ensure_initial_session(self.db,2)[0],session['sessionKey'])
        self.assertEqual(start,self.request(4438,request))
        self.request(4440,dict(sessionInfo=session,nextStageId=1,nonce=2))
        state=self.request(4451,{})
        self.assertEqual(state['reachedStageIds'],[0,1])
        first=self.request(4456,dict(sessionInfo=session))
        self.assertTrue(first['tempRewards'])
        self.assertEqual(self.request(4456,dict(sessionInfo=session))['tempRewards'],[])
        end=dict(sessionInfo=session,result=1,nonce=3)
        given=self.request(4439,end);wallet=self.db.execute('SELECT * FROM wallet').fetchall()
        self.assertEqual(home.story_progress(self.db,1)['inProgressStoryId'],-1)
        self.assertEqual(home.story_progress(self.db,1)['progressStatus'],1)
        self.assertEqual(given,self.request(4439,end))
        self.assertEqual(given,self.request(4439,dict(end,nonce=7)))
        self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
        with self.assertRaises(ValueError):self.request(4440,dict(sessionInfo={'sessionKey':'wrong'},nextStageId=2,nonce=4))

    def test_all_recovered_maps_complete_and_persist_rewards(self):
        chapters=self.request(4434,dict(storyPartId=1))['storyChapterInfoList']
        self.assertEqual([r['chapterId'] for r in chapters],list(range(1,11)))
        nonce=100
        for map_info in story.table('StoryMapDifficulty'):
            with self.subTest(story=map_info['story_id'],map=map_info['map_id'],difficulty=map_info['difficulty']):
                nonce+=1
                session=self.request(4438,dict(partyId=1,storyId=map_info['story_id'],mapId=map_info['map_id'],difficulty=map_info['difficulty'],nonce=nonce))['sessionInfo']
                stages=[r for r in story.table('StoryMapStage') if r['story_id']==map_info['story_id'] and r['map_id']==map_info['map_id']]
                # Visit exits last so EndMap tests actual map completion.
                for stage in sorted(stages,key=lambda r:(r['is_map_clear'],r['stage_id'])):
                    nonce+=1
                    self.request(4440,dict(sessionInfo=session,nextStageId=stage['stage_id'],nonce=nonce))
                    label={1:'normal',2:'hard',3:'veryhard'}[map_info['difficulty']]
                    if stage['battle_id_'+label]>=0:
                        nonce+=1
                        self.request(4441,dict(sessionInfo=session,battleCharacters=[dict(position=0,characterId=story.AVATAR_ID,characterType=0)],nonce=nonce))
                        nonce+=1
                        self.request(4448,dict(sessionInfo=session,result=1,nonNpcBattlePartyHealth=[dict(characterId=story.AVATAR_ID,health=750000)],npcEnemyCharacter1Health=0,npcEnemyCharacter2Health=0,npcEnemyCharacter3Health=0,battleInfoList=[],nonce=nonce))
                    elif stage['demo_type']!=0:
                        self.request(4456,dict(sessionInfo=session))
                nonce+=1
                result=self.request(4439,dict(sessionInfo=session,result=1,nonce=nonce))
                self.assertTrue(result['mapClearRewards'])
                self.assertTrue(result['mapCompletelyClearRewards'])
                ident=(1,map_info['story_id'],map_info['map_id'],map_info['difficulty'])
                self.assertEqual(self.db.execute('SELECT count FROM story_map_clears WHERE uid=? AND story=? AND map=? AND difficulty=?',ident).fetchone()[0],1)

    def test_item_events_choices_and_fixed_point_health(self):
        session=self.request(4438,dict(partyId=1,storyId=10102,mapId=1,difficulty=1,nonce=1))['sessionInfo']
        self.request(4440,dict(sessionInfo=session,nextStageId=6,nonce=2))
        state=self.request(4451,{})
        self.assertEqual(state['avatarHealth'],1000000)
        self.assertIn(60001,state['buffDebuffIds'])
        self.assertEqual(state['currentStageClearStatus'],1)
        self.request(4450,dict(sessionInfo=session,result=dict(demoId=10102001,demoSelectionValue=2)))
        self.request(4438,dict(partyId=1,storyId=10102,mapId=2,difficulty=1,nonce=3))
        self.assertEqual(self.request(4449,dict(demoIds=[10102001],difficulty=1))['results'],[dict(demoId=10102001,demoSelectionValue=2)])
        self.assertEqual(self.request(4449,dict(demoIds=[10102001],difficulty=2))['results'],[])

    def test_map_clear_result_and_replaying_do_not_regress_progress(self):
        import home
        session=self.request(4438,dict(partyId=1,storyId=10103,mapId=1,difficulty=1,nonce=1))['sessionInfo']
        stages=[r for r in story.table('StoryMapStage') if r['story_id']==10103 and r['map_id']==1 and r['is_map_clear']]
        self.request(4440,dict(sessionInfo=session,nextStageId=stages[0]['stage_id'],nonce=2))
        self.request(4448,dict(sessionInfo=session,result=4,nonNpcBattlePartyHealth=[],npcEnemyCharacter1Health=0,npcEnemyCharacter2Health=0,npcEnemyCharacter3Health=0,battleInfoList=[],nonce=3))
        result=self.request(4439,dict(sessionInfo=session,result=4,nonce=4))
        self.assertTrue(result['mapClearRewards'])
        self.request(4438,dict(partyId=1,storyId=10101,mapId=1,difficulty=1,nonce=5))
        progress=home.story_progress(self.db,1)
        self.assertEqual(progress['highestReachedStoryId'],10103)
        self.assertEqual(progress['highestClearedStoryId'],10103)
        self.assertEqual(progress['inProgressStoryId'],10101)

    def test_battle_failure_retry_recovery_and_resume(self):
        session=self.request(4438,dict(partyId=1,storyId=10101,mapId=1,difficulty=1,nonce=1))['sessionInfo']
        self.request(4440,dict(sessionInfo=session,nextStageId=14,nonce=2))
        team=[dict(position=0,characterId=story.AVATAR_ID,characterType=0)]
        self.request(4441,dict(sessionInfo=session,battleCharacters=team,nonce=3))
        self.assertEqual(self.request(4451,{})['battleCharacters'],team)
        result=dict(sessionInfo=session,result=2,nonNpcBattlePartyHealth=[dict(characterId=story.AVATAR_ID,health=0)],npcEnemyCharacter1Health=200000,npcEnemyCharacter2Health=0,npcEnemyCharacter3Health=0,battleInfoList=[],nonce=4)
        self.request(4448,result)
        state=self.request(4451,{})
        self.assertEqual(state['avatarHealth'],0);self.assertEqual(state['npcEnemyCharacter1Health'],200000)
        self.assertEqual(state['currentStageClearStatus'],0)
        heal=self.request(4453,dict(sessionInfo=session,characterId=story.AVATAR_ID,itemId=200000101,nonce=5))
        self.assertEqual(heal['recoveredHealth'],100000)
        self.request(4454,dict(sessionInfo=session,itemId=200000201,nonce=6))
        self.assertIn(60004,self.request(4451,{})['activeEnchancementIds'])
        self.request(4441,dict(sessionInfo=session,battleCharacters=team,nonce=7))
        result.update(result=1,nonce=8)
        self.request(4448,result)
        self.assertEqual(self.request(4451,{})['currentStageClearStatus'],1)
        self.assertEqual(self.request(4451,{})['battleStatus'],0)
