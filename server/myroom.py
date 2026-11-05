"""Native My Room state, free-play furniture and idempotent rewards."""
import json,time
import gameplay
from progression import table,give
from development import weighted
from wire import SCHEMA,encode,decode

COMMANDS={4145,4944,4945,4946,4947,4948}
DEFAULT_PATTERN=300000024  # Native MyRoomUtility.GetDefaultInteriorPatternId.
SLOTS=('alcoveLeftItemId','alcoveCenterItemId','alcoveRightItemId','wallItemId')

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS myroom(uid INTEGER PRIMARY KEY,state TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS myroom_daily(uid INTEGER,day INTEGER,reward TEXT NOT NULL,PRIMARY KEY(uid,day))')
    db.execute('CREATE TABLE IF NOT EXISTS myroom_scenarios(uid INTEGER,demo INTEGER,rewards TEXT NOT NULL,PRIMARY KEY(uid,demo))')
    db.execute('CREATE TABLE IF NOT EXISTS myroom_receipts(uid INTEGER,command INTEGER,nonce INTEGER,request BLOB,response BLOB,PRIMARY KEY(uid,command,nonce))')

def state(db,uid):
    row=db.execute('SELECT state FROM myroom WHERE uid=?',(uid,)).fetchone()
    if row:return json.loads(row[0])
    value=dict(visitorCharacterGroupId=-1,isOppGenderAvatarPresent=0,furnitureInfo={k:-1 for k in SLOTS},interiorInfo=dict(wallPaperColor=0,wallPaperPatternId=DEFAULT_PATTERN))
    db.execute('INSERT INTO myroom VALUES(?,?)',(uid,json.dumps(value)))
    return value

def daily_available(db,uid):
    setup(db)
    return not db.execute('SELECT 1 FROM myroom_daily WHERE uid=? AND day=?',(uid,int(time.time()//86400))).fetchone()

def handle(db,uid,command,body):
    setup(db)
    contract=SCHEMA['commands'][str(command)];req,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing My Room request bytes')
    nonce=req.get('nonce')
    if nonce is not None:
        receipt=db.execute('SELECT request,response FROM myroom_receipts WHERE uid=? AND command=? AND nonce=?',(uid,command,nonce)).fetchone()
        if receipt:
            if receipt[0]!=body[10:]:raise ValueError('My Room nonce reused with different request')
            return receipt[1]
    with db:
        current=state(db,uid);masters={r['item_id']:r for r in table('ItemFurniture')}
        if command==4145:
            page=req['page']
            if page<1:raise ValueError('Invalid furniture page')
            items=sorted(masters) if gameplay.materials() else [item for (item,) in db.execute('SELECT item_id FROM wallet WHERE uid=? AND item_type=21 AND quantity>0',(uid,)) if item in masters]
            value=dict(page=page,pageSize=175,lastPage=max(1,(len(items)+174)//175),items=items[(page-1)*175:page*175])
        elif command==4944:
            value={**current,'isDailyRewardReceived':int(not daily_available(db,uid))}
        elif command==4947:
            furniture=req['furnitureInfo'];interior=req['interiorInfo']
            for slot,item in furniture.items():
                if item in (-1,0):continue
                if item not in masters:raise ValueError('Unknown furniture item')
                if not gameplay.materials() and not db.execute('SELECT 1 FROM wallet WHERE uid=? AND item_type=21 AND item_id=? AND quantity>0',(uid,item)).fetchone():raise ValueError('Furniture is not owned')
                required=2 if slot=='wallItemId' else 1
                if masters[item]['ornament_type']!=required:raise ValueError('Furniture does not fit selected slot')
            valid_patterns={DEFAULT_PATTERN,-1}|{r['interior_id'] for r in table('MyRoomInterior')}
            if interior['wallPaperPatternId'] not in valid_patterns:raise ValueError('Unknown interior pattern')
            # Color is a native Int32 setting, not a furniture/item identifier.
            current.update(furnitureInfo=furniture,interiorInfo=interior);value={}
        elif command==4948:
            master=masters.get(req['itemId'])
            if master is None:raise ValueError('Unknown visitor furniture')
            if not gameplay.materials() and not db.execute('SELECT 1 FROM wallet WHERE uid=? AND item_type=21 AND item_id=? AND quantity>0',(uid,req['itemId'])).fetchone():raise ValueError('Visitor furniture is not owned')
            current['visitorCharacterGroupId']=master['character_group_id']
            value={'playableDemoId':master['demo_id']}
        elif command==4945:
            demo=req['demoId'];master=next((r for r in masters.values() if r['demo_id']==demo and demo>0),None)
            if master is None:raise ValueError('Unknown My Room scenario')
            claimed=db.execute('SELECT rewards FROM myroom_scenarios WHERE uid=? AND demo=?',(uid,demo)).fetchone()
            if claimed:value={'reward':[]}
            else:
                rewards=[give(db,uid,r['item_type'],r['item_id'],r['item_num']) for r in table('MyRoomScenarioReward') if r['reward_item_group_id']==master['reward_item_group_id']]
                if master['archive_item_id']>0:rewards.append(give(db,uid,22,master['archive_item_id'],1))
                db.execute('INSERT INTO myroom_scenarios VALUES(?,?,?)',(uid,demo,json.dumps(rewards)))
                value={'reward':rewards}
        elif command==4946:
            day=int(time.time()//86400)
            existing=db.execute('SELECT reward FROM myroom_daily WHERE uid=? AND day=?',(uid,day)).fetchone()
            if existing:reward=json.loads(existing[0])
            else:
                chosen=weighted(table('MyRoomDailyReward'))
                reward=give(db,uid,chosen['item_type'],chosen['item_id'],chosen['item_num'])
                db.execute('INSERT INTO myroom_daily VALUES(?,?,?)',(uid,day,json.dumps(reward)))
                from missions import bump
                bump(db,uid,10014)
            value={'dailyReward':reward}
        else:raise ValueError('Unknown My Room command')
        db.execute('UPDATE myroom SET state=? WHERE uid=?',(json.dumps(current),uid))
        response=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
        if nonce is not None:db.execute('INSERT INTO myroom_receipts VALUES(?,?,?,?,?)',(uid,command,nonce,body[10:],response))
        return response
