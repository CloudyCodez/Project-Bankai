"""Exercise the real stream handlers with isolated in-memory account state."""
import asyncio,sqlite3,struct,tempfile,unittest
from pathlib import Path
import main
from protocol import packet,unpack_packet,login_request

class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_db=main.DB;self.original_runtime=main.RUNTIME
        self.temp=tempfile.TemporaryDirectory();main.RUNTIME=Path(self.temp.name)
        main.DB=sqlite3.connect(':memory:')
        for name in ('accounts','settings','login_days','wallet','sessions','avatars'):
            sql=self.original_db.execute('SELECT sql FROM sqlite_master WHERE name=?',(name,)).fetchone()[0]
            main.DB.execute(sql)
        self.sessions=dict(main.SESSIONS);main.SESSIONS.clear()
        self.servers=[];self.writers=[]
    async def asyncTearDown(self):
        for writer in self.writers:writer.close();await writer.wait_closed()
        for server in self.servers:server.close();await server.wait_closed()
        await asyncio.sleep(.01)
        main.DB.close();main.DB=self.original_db;main.RUNTIME=self.original_runtime
        main.SESSIONS.clear();main.SESSIONS.update(self.sessions);self.temp.cleanup()
    async def connect(self,service):
        server=await asyncio.start_server(lambda r,w:main.serve(r,w,service),'127.0.0.1',0)
        self.servers.append(server)
        reader,writer=await asyncio.open_connection('127.0.0.1',server.sockets[0].getsockname()[1]);self.writers.append(writer)
        return reader,writer
    async def exchange(self,connection,body):
        reader,writer=connection;writer.write(packet(packet(body),True));await writer.drain()
        output=b''
        while True:
            output+=await asyncio.wait_for(reader.read(1024),2)
            try:
                body,encrypted,used=unpack_packet(output)
                self.assertFalse(encrypted);self.assertEqual(used,len(output))
                return body
            except ValueError:continue
    async def test_authenticated_login_language_and_daily_replay(self):
        login=await self.connect('login')
        reply=await self.exchange(login,login_request(1,b'g'*16,b'k'*16,1,'US','en'))
        self.assertEqual(struct.unpack_from('<HqHq',reply),(0,1,0,1))
        game=await self.connect('game')
        hello=await self.exchange(game,struct.pack('<Hq',1,2)+reply[-16:])
        self.assertEqual(struct.unpack('<HqHq',hello),(1,2,0,1))
        alive=await self.exchange(game,struct.pack('<Hq',144,0))
        self.assertEqual(alive,struct.pack('<HqH',144,0,0))
        user=await self.exchange(game,struct.pack('<Hq',4097,20))
        self.assertEqual(struct.unpack_from('<Biq',user,30),(2,-1,0))
        self.assertEqual(struct.unpack_from('<q',user,22)[0],0)
        version=await self.exchange(game,struct.pack('<Hq',4098,21))
        self.assertEqual(struct.unpack_from('<5i',version,30),(58591,58782,58782,10000001,10000001))
        await self.exchange(game,struct.pack('<HqB',4099,3,2))
        self.assertEqual(main.DB.execute('SELECT language_id FROM accounts').fetchone()[0],2)
        a=await self.exchange(game,struct.pack('<Hqq',4105,4,1))
        b=await self.exchange(game,struct.pack('<Hqq',4105,5,1))
        self.assertEqual((a[30],b[30]),(1,0))
        self.assertEqual(main.DB.execute('SELECT count(*) FROM login_days').fetchone()[0],1)
        inventory=await self.exchange(game,struct.pack('<Hqi',4115,6,0))
        self.assertEqual(struct.unpack_from('<ii',inventory,42),(500000,499999))
        self.assertEqual(main.DB.execute('SELECT count(*),min(quantity),max(quantity) FROM wallet').fetchone(),(5,9999,9999))
        self.assertLess(len(packet(packet(inventory),True)),5000)
        avatar_reply=await self.exchange(game,struct.pack('<Hq',4880,7))
        self.assertEqual(struct.unpack_from('<i',avatar_reply,30)[0],1)
        self.assertEqual(struct.unpack_from('<i',avatar_reply,54)[0],910100000)
        cosmetics=await self.exchange(game,struct.pack('<Hqi',4130,8,1))
        self.assertEqual(struct.unpack_from('<iii',cosmetics,30),(1,175,1))
    async def test_unknown_session_cannot_enter_game(self):
        reader,writer=await self.connect('game');writer.write(packet(struct.pack('<Hq',1,1)+b'x'*16));await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.read(1024),2),b'')
    async def test_reconnaissance_inventory_dispatch_and_claim_on_stream(self):
        from wire import SCHEMA,encode,decode
        import progression
        login=await self.connect('login')
        reply=await self.exchange(login,login_request(1,b'r'*16,b'k'*16,1,'US','en'))
        game=await self.connect('game')
        await self.exchange(game,struct.pack('<Hq',1,2)+reply[-16:])
        progression.setup(main.DB)
        main.DB.execute('INSERT INTO characters VALUES(1,1002024,1,0,0,0)');main.DB.commit()
        async def call(c,**req):
            result=await self.exchange(game,struct.pack('<Hq',c,3)+encode(SCHEMA['commands'][str(c)]['request'],req))
            common,off=decode('ALMA.Api.CommonResponse',result,12);value={}
            for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:value[f['name']],off=decode(f['type'],result,off)
            self.assertEqual(off,len(result));return value
        self.assertTrue((await call(4149))['items'])
        self.assertTrue((await call(4150))['items'])
        start=await call(6481,questPlaceId=100,nonce=1,**{'sallyCharacter'+str(i)+'Id':1002024 if i==1 else -1 for i in range(1,7)})
        self.assertGreater(start['questEndDate'],0)
        await call(6483,questPlaceId=100,nonce=2)
        self.assertEqual((await call(6480))['questPlaceInfos'][0]['questStatus'],2)
        rewards=await call(6482,questPlaceIds=[100],nonce=3)
        self.assertTrue(rewards['questResultList'][0]['normalRewards'])
    async def test_custom_sword_name_validation_save_and_bond_idle(self):
        from wire import SCHEMA,encode,decode
        login=await self.connect('login')
        reply=await self.exchange(login,login_request(1,b'n'*16,b'k'*16,1,'US','en'))
        game=await self.connect('game');await self.exchange(game,struct.pack('<Hq',1,2)+reply[-16:])
        async def call(c,req):
            result=await self.exchange(game,struct.pack('<Hq',c,3)+encode(SCHEMA['commands'][str(c)]['request'],req))
            common,off=decode('ALMA.Api.CommonResponse',result,12);value={}
            for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:value[f['name']],off=decode(f['type'],result,off)
            self.assertEqual(off,len(result));return value
        check=await call(4167,dict(checkWordList=[dict(index=0,checkWord='Zangetsu'),dict(index=1,checkWord='Rise'),dict(index=2,checkWord='\n')]))
        self.assertEqual(check['invalidIndexList'],[2])
        name=dict(swordNamePresetId=-1,releasePresetId=-1,swordName='Zangetsu',release1='Rise',release2='Now',releaseVoiceId=0,entryActionId=0)
        await call(4884,name)
        saved=(await call(4883,{}))['swordInfo']
        for key,value in name.items():self.assertEqual(saved[key],value)
        idle=await call(4888,{})
        self.assertEqual(idle['battleStatus'],0);self.assertEqual(idle['sessionInfo']['sessionKey'],'')
    async def test_title_change_completes_task_and_notifies_client(self):
        from wire import SCHEMA,encode,decode
        import progression,missions
        login=await self.connect('login')
        reply=await self.exchange(login,login_request(1,b't'*16,b'k'*16,1,'US','en'))
        game=await self.connect('game')
        await self.exchange(game,struct.pack('<Hq',1,2)+reply[-16:])
        progression.setup(main.DB);missions.setup(main.DB)
        progression.give(main.DB,1,94,940000001,1)
        for ident in (10010001,10010002,10010003):missions.mark(main.DB,1,'task',ident)
        main.DB.commit()
        result=await self.exchange(game,struct.pack('<Hqi',4372,3,940000001))
        common,end=decode('ALMA.Api.CommonResponse',result,12)
        self.assertEqual(end,len(result));self.assertEqual(common['achievedMissionFlg'],1)
        self.assertEqual(missions.progress(main.DB,1,missions.task(main.DB,1)),(1,1))
        await self.exchange(game,struct.pack('<Hqi',4372,4,940000001))
        self.assertEqual(missions.query(main.DB,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10016'),1)
        result=await self.exchange(game,struct.pack('<Hq',5443,5)+encode(SCHEMA['commands']['5443']['request'],dict(taskId=10010004,nonce=1)))
        common,end=decode('ALMA.Api.CommonResponse',result,12)
        fields={}
        for f in SCHEMA['types'][SCHEMA['commands']['5443']['response']][1:]:fields[f['name']],end=decode(f['type'],result,end)
        self.assertEqual(fields['newPlayerLevel'],5)
