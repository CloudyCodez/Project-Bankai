"""Persistent reconnaissance dispatch, return timers and local rewards."""
import json,time
from progression import table,give,setup as inventory_setup,character
from development import weighted
from economy import consume,snapshot
from wire import SCHEMA,encode,decode
import missions
import gameplay

COMMANDS={4149,4150,6480,6481,6482,6483}

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS recon_sessions(uid INTEGER,place INTEGER,started INTEGER,ends INTEGER,characters TEXT,power INTEGER,speedups INTEGER DEFAULT 0,PRIMARY KEY(uid,place))')
    db.execute('CREATE TABLE IF NOT EXISTS recon_dispatches(uid INTEGER,place INTEGER,day INTEGER,count INTEGER,PRIMARY KEY(uid,place,day))')
    db.execute('CREATE TABLE IF NOT EXISTS recon_receipts(uid INTEGER,command INTEGER,nonce INTEGER,request BLOB,response BLOB,PRIMARY KEY(uid,command,nonce))')

def unlocked(db,uid,m):
    rule=next((r for r in table('QuestUnlock') if r['quest_unlock_id']==m['quest_unlock_id']),None)
    if rule is None:return True
    if rule['subscription_item_id']>0:
        # Local accounts have no paid subscription entitlement.
        return False
    count=missions.query(db,'SELECT count(*) FROM characters WHERE uid=? AND character_id!=1001010',(uid,))
    graded=missions.query(db,'SELECT count(*) FROM characters WHERE uid=? AND character_id!=1001010 AND grade>=?',(uid,rule['condition_grade']))
    return count>=rule['condition_character_num'] and graded>=rule['condition_grade_character_num']

def remaining(db,uid,m):
    used=missions.query(db,'SELECT count FROM recon_dispatches WHERE uid=? AND place=? AND day=?',(uid,m['quest_place_id'],int(time.time()//86400)))
    return max(0,m['challenge_limit_count']-used)

def handle(db,uid,c,body):
    inventory_setup(db);setup(db)
    contract=SCHEMA['commands'][str(c)];req,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing reconnaissance request')
    nonce=req.get('nonce')
    if nonce is not None:
        old=db.execute('SELECT request,response FROM recon_receipts WHERE uid=? AND command=? AND nonce=?',(uid,c,nonce)).fetchone()
        if old:
            if old[0]!=body[10:]:raise ValueError('Reconnaissance nonce reused')
            return old[1]
    now=int(time.time()*1000)
    places={m['quest_place_id']:m for m in table('QuestPlace') if m['start_date']<=now<m['end_date']}
    with db:
        if c in (4149,4150):
            name,kind=('ItemQuest',14) if c==4149 else ('ItemQuestTimeSaving',18)
            # Match the renewable development supplies used by this test server.
            if gameplay.materials():
                for m in table(name):
                    db.execute('INSERT INTO wallet VALUES(?,?,?,?) ON CONFLICT(uid,item_type,item_id) DO UPDATE SET quantity=max(quantity,excluded.quantity)',(uid,kind,m['item_id'],m['num_limit']))
            value={'items':[dict(itemId=m['item_id'],itemNum=missions.query(db,'SELECT quantity FROM wallet WHERE uid=? AND item_type=? AND item_id=?',(uid,kind,m['item_id']))) for m in table(name)]}
        elif c==6480:
            infos=[]
            for ident,m in places.items():
                row=db.execute('SELECT started,ends,characters,speedups FROM recon_sessions WHERE uid=? AND place=?',(uid,ident)).fetchone()
                infos.append(dict(questPlaceId=ident,questStatus=(2 if row[1]<=now else 1) if row else 0,questStartDate=row[0] if row else -1,questEndDate=row[1] if row else -1,questCharacterIds=json.loads(row[2]) if row else [],timeSaveCount=row[3] if row else 0,challengeLimitCount=remaining(db,uid,m)))
            value={'questPlaceInfos':infos}
        elif c==6481:
            ident=req['questPlaceId'];m=places.get(ident)
            if not m or not unlocked(db,uid,m):raise ValueError('Reconnaissance location is locked')
            if db.execute('SELECT 1 FROM recon_sessions WHERE uid=? AND place=?',(uid,ident)).fetchone():raise ValueError('Location already has an unclaimed dispatch')
            if not remaining(db,uid,m):raise ValueError('Daily dispatch limit reached')
            selected=[req['sallyCharacter'+str(i)+'Id'] for i in range(1,7) if req['sallyCharacter'+str(i)+'Id']>0]
            if not 1<=len(selected)<=m['quest_slot_num'] or len(set(selected))!=len(selected):raise ValueError('Invalid reconnaissance party')
            busy={cid for (raw,) in db.execute('SELECT characters FROM recon_sessions WHERE uid=?',(uid,)) for cid in json.loads(raw)}
            power=0
            for cid in selected:
                row=db.execute('SELECT character_id,level,exp,grade,registered FROM characters WHERE uid=? AND character_id=?',(uid,cid)).fetchone()
                if row is None or cid in busy:raise ValueError('Reconnaissance character is unowned or already dispatched')
                power+=character(db,uid,row)['sp']
            spent=consume(db,uid,14,m['cost_item_id'],m['cost_item_num'])
            ends=now+m['quest_hour']*3600000
            db.execute('INSERT INTO recon_sessions VALUES(?,?,?,?,?,?,0)',(uid,ident,now,ends,json.dumps(selected),power))
            db.execute('INSERT INTO recon_dispatches VALUES(?,?,?,1) ON CONFLICT(uid,place,day) DO UPDATE SET count=count+1',(uid,ident,int(time.time()//86400)))
            missions.bump(db,uid,10011)
            value=dict(questEndDate=ends,consumedItem=spent,eventBattleItems=[])
        elif c==6483:
            ident=req['questPlaceId'];m=places.get(ident)
            row=db.execute('SELECT ends,speedups FROM recon_sessions WHERE uid=? AND place=?',(uid,ident)).fetchone()
            if not m or not row:raise ValueError('No reconnaissance to accelerate')
            if row[0]<=now:
                quantity=missions.query(db,'SELECT quantity FROM wallet WHERE uid=? AND item_type=18 AND item_id=?',(uid,m['time_saving_item_id']))
                spent=dict(resultCode=0,itemIns=snapshot(18,m['time_saving_item_id'],quantity))
            else:
                if row[1]>=m['time_saving_limit_count']:raise ValueError('Reconnaissance speed-up limit reached')
                spent=consume(db,uid,18,m['time_saving_item_id'],1)
                db.execute('UPDATE recon_sessions SET ends=?,speedups=speedups+1 WHERE uid=? AND place=?',(now,uid,ident))
            value={'consumedItem':spent}
        elif c==6482:
            results=[]
            for ident in dict.fromkeys(req['questPlaceIds']):
                m=places.get(ident);row=db.execute('SELECT ends,characters,power FROM recon_sessions WHERE uid=? AND place=?',(uid,ident)).fetchone()
                if not m or not row:continue
                if row[0]>now:raise ValueError('Reconnaissance is still running')
                pool=[r for r in table('QuestSpecialReward') if r['special_reward_table_id']==m['special_reward_table_id']]
                # The server-side normal-yield formula is absent from the dump.
                # Use explicit local SP-scaled yields for the recovered zero-count
                # display entries; preserve the native weighted special pool.
                normal=[give(db,uid,r['item_type'],r['item_id'],max(1,row[2]//1000)) for r in pool if r['weight']==0 and r['item_num']==0 and r['item_type']>0]
                specials=[];lottery=[r for r in pool if r['weight']>0]
                for _ in json.loads(row[1]):
                    if not lottery:break
                    reward=weighted(lottery)
                    if reward['item_type']>0 and reward['item_num']>0:specials.append(give(db,uid,reward['item_type'],reward['item_id'],reward['item_num']))
                results.append(dict(questPlaceId=ident,normalRewards=normal,specialRewards=specials))
                db.execute('DELETE FROM recon_sessions WHERE uid=? AND place=?',(uid,ident))
            value={'questResultList':results}
        else:raise ValueError('Unknown reconnaissance command')
        raw=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
        if nonce is not None:db.execute('INSERT INTO recon_receipts VALUES(?,?,?,?,?)',(uid,c,nonce,body[10:],raw))
        return raw
