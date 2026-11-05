"""Recovered regular-shop catalog and local testing purchases. No store billing."""
import json,time
from progression import table,give,setup as inventory_setup
from wire import SCHEMA,encode,decode
import gameplay
COMMANDS={4166,5379,5381,5382,5383,5384,5385,5386,5387,5388,5389,5394,5395,5396,5397,5398,5399}

def setup(db):
    db.executescript("""CREATE TABLE IF NOT EXISTS shop_purchases(uid INTEGER,offer INTEGER,count INTEGER,PRIMARY KEY(uid,offer));
    CREATE TABLE IF NOT EXISTS shop_receipts(uid INTEGER,command INTEGER,nonce INTEGER,request BLOB,response BLOB,PRIMARY KEY(uid,command,nonce));
    CREATE TABLE IF NOT EXISTS shop_preflight(uid INTEGER PRIMARY KEY,offer INTEGER);
    CREATE TABLE IF NOT EXISTS shop_transactions(uid INTEGER,transaction_id TEXT,response BLOB,PRIMARY KEY(uid,transaction_id));
    CREATE TABLE IF NOT EXISTS shop_logs(uid INTEGER,offer INTEGER,stamp INTEGER,product TEXT);
    CREATE TABLE IF NOT EXISTS shop_vip(uid INTEGER,vip INTEGER,expires INTEGER,received INTEGER,last_day INTEGER,PRIMARY KEY(uid,vip));""")

def bonuses(m):return [r for r in table('ShopItemBonus') if r['shop_item_id']==m['shop_item_id']]
def supported(m):return m['shop_item_category']!=3 and (m['product_num']>0 or m['free_stone_num']>0 or bool(bonuses(m)) or m['product_vip_id']>0)

def master(ident):
    m=next((r for r in table('ShopItem') if r['shop_item_id']==ident),None)
    now=int(time.time()*1000)
    if not m or not supported(m) or not m['start_date']<=now<m['end_date']:raise ValueError('No active recovered shop product')
    return m

def validate(db,uid,m):
    if not gameplay.custom():raise ValueError('Premium test grants are available in Custom profiles only')
    count=db.execute('SELECT count FROM shop_purchases WHERE uid=? AND offer=?',(uid,m['shop_item_id'])).fetchone()
    if m['purchasable_count']>=0 and (count[0] if count else 0)>=m['purchasable_count']:raise ValueError('Shop purchase limit reached')

def product(db,uid,m):
    count=db.execute('SELECT count FROM shop_purchases WHERE uid=? AND offer=?',(uid,m['shop_item_id'])).fetchone();count=count[0] if count else 0
    vip=db.execute('SELECT expires FROM shop_vip WHERE uid=? AND vip=?',(uid,m['product_vip_id'])).fetchone()
    out=dict(shopItemId=m['shop_item_id'],shopItemCategory=m['shop_item_category'],shopSeriesId=0,stepNumber=0,saleId=0,productNameId=m['product_name_id'],productNum=m['product_num'],freeStoneNum=m['free_stone_num'],productVipId=m['product_vip_id'],icon=m['icon'],conditionType=0,startDate=m['start_date'],endDate=m['end_date'],displayOrder=m['display_order'],purchasableCount=m['purchasable_count'],resetMode=0,productPrice=0,vipEndDate=vip[0] if vip else -1,remainingCount=max(0,m['purchasable_count']-count) if m['purchasable_count']>=0 else -1,bonusItemList=[dict(itemType=r['item_type'],itemId=r['item_id'],itemCount=r['item_num']) for r in bonuses(m)],unlockStatus=0,missionPremiumProduct=0,stepNumberMax=0)
    for region in ('jpn','other'):
        for os in ('ios','android'):
            for discount in ('','_undiscount'):
                key=region+'_'+os+discount+'_product_id';camel=region+os.title()+('Undiscount' if discount else '')+'ProductId';out[camel]=m[key]
    return out

def handle(db,uid,command,body):
    inventory_setup(db);setup(db)
    contract=SCHEMA['commands'][str(command)];req,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing shop request')
    nonce=req.get('nonce')
    if nonce is not None:
        old=db.execute('SELECT request,response FROM shop_receipts WHERE uid=? AND command=? AND nonce=?',(uid,command,nonce)).fetchone()
        if old:
            if old[0]!=body[10:]:raise ValueError('Shop nonce reused')
            return old[1]
    with db:
        value={}
        if command in (5381,5386):
            number=req['page']
            if number<1:raise ValueError('Invalid shop page')
            now=int(time.time()*1000)
            products=[product(db,uid,m) for m in sorted(table('ShopItem'),key=lambda m:m['display_order']) if supported(m) and m['start_date']<=now<m['end_date'] and (command==5381 or m['product_vip_id']>0)]
            value=dict(currentPage=number,totalPage=max(1,(len(products)+19)//20),pageSize=20,age=18,shopItemList=products[(number-1)*20:number*20])
            if command==5381:value['webStoreReceivableStatus']=0
        elif command==5382:
            m=master(req['shopItemId']);validate(db,uid,m)
            db.execute('INSERT INTO shop_preflight VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET offer=excluded.offer',(uid,m['shop_item_id']))
        elif command==5383:
            if not gameplay.custom():raise ValueError('Premium test grants are available in Custom profiles only')
            transaction=req['transactionId'];previous=db.execute('SELECT response FROM shop_transactions WHERE uid=? AND transaction_id=?',(uid,transaction)).fetchone() if transaction else None
            if previous:return previous[0]
            pre=db.execute('SELECT offer FROM shop_preflight WHERE uid=?',(uid,)).fetchone()
            if not pre:raise ValueError('Shop preflight required')
            m=master(pre[0]);validate(db,uid,m)
            if req['purchaseData']:
                payload=json.loads(req['purchaseData']);sku=payload.get('productId')
                valid={v for k,v in m.items() if k.endswith('product_id') and v}
                if sku and sku not in valid:raise ValueError('Shop product does not match preflight')
            paid=give(db,uid,10,100000000,m['product_num'])
            free=give(db,uid,10,100000001,m['free_stone_num'])
            rewards=[give(db,uid,r['item_type'],r['item_id'],r['item_num']) for r in bonuses(m)]
            vip=m['product_vip_id']
            if vip>0:
                spec=next(r for r in table('VipMaster') if r['vip_id']==vip)
                old=db.execute('SELECT expires FROM shop_vip WHERE uid=? AND vip=?',(uid,vip)).fetchone();expiry=max(int(time.time()*1000),old[0] if old else 0)+spec['vip_duration_time']*86400000
                db.execute('INSERT INTO shop_vip VALUES(?,?,?,0,-1) ON CONFLICT(uid,vip) DO UPDATE SET expires=excluded.expires,received=0,last_day=-1',(uid,vip,expiry))
            db.execute('INSERT INTO shop_purchases VALUES(?,?,1) ON CONFLICT(uid,offer) DO UPDATE SET count=count+1',(uid,m['shop_item_id']))
            db.execute('INSERT INTO shop_logs VALUES(?,?,?,?)',(uid,m['shop_item_id'],int(time.time()*1000),'local-test'))
            value=dict(addition=m['product_num'],totalStone=sum(gameplay.stones(db,uid)),freeStoneGrantResult=free,bonusItemList=rewards,unreceivedRewardMissionType=0,shopItemId=m['shop_item_id'])
        elif command==5385:
            number=req['page']
            if number<1:raise ValueError('Invalid history page')
            logs=db.execute('SELECT offer,stamp,product FROM shop_logs WHERE uid=? ORDER BY rowid DESC',(uid,)).fetchall();masters={m['shop_item_id']:m for m in table('ShopItem')}
            value={'purchaseHistory':dict(currentPage=number,totalPage=max(1,(len(logs)+19)//20),pageSize=20,purchaseLogList=[dict(shopItemId=i,shopItemCategory=masters[i]['shop_item_category'],productId=p,productNameId=masters[i]['product_name_id'],productNum=masters[i]['product_num'],price='0',currencyCode='LOCAL',purchaseDate=t) for i,t,p in logs[(number-1)*20:number*20]])}
        elif command==5387:value={'vipIdList':[r[0] for r in db.execute('SELECT vip FROM shop_vip WHERE uid=? AND expires>?',(uid,int(time.time()*1000)))]}
        elif command in (5388,5389):
            spec=next((r for r in table('VipMaster') if r['vip_id']==req['vipId']),None)
            if not spec:raise ValueError('Unknown VIP')
            row=db.execute('SELECT expires,received,last_day FROM shop_vip WHERE uid=? AND vip=?',(uid,req['vipId'])).fetchone();day=int(time.time()//86400);now=int(time.time()*1000)
            if command==5388:value=dict(vipStatus=int(bool(row and row[0]>now)),vipEndDate=row[0] if row else -1,vipReceiveCount=row[1] if row else 0,vipMaxCount=spec['max_count'],nextVipRewardDate=(day+1)*86400000 if row and row[2]==day else now)
            else:
                if not row or row[0]<=now or row[1]>=spec['max_count'] or row[2]==day:raise ValueError('VIP reward unavailable')
                rewards=[r for r in table('VipReward') if r['vip_reward_table_id']==spec['vip_reward_table_id'] and r['reward_pack_id']==row[1]]
                if not rewards:raise ValueError('No recovered VIP reward')
                value={'vipRewardItemList':[give(db,uid,r['item_type'],r['item_id'],r['item_num']) for r in rewards]}
                db.execute('UPDATE shop_vip SET received=received+1,last_day=? WHERE uid=? AND vip=?',(day,uid,req['vipId']))
        elif command==5394:value={'statusList':[]}
        elif command==5395:raise ValueError('No active local subscription')
        elif command==5396:value=dict(totalStone=sum(gameplay.stones(db,uid)),givenItemList=[])
        elif command==5397:master(req['shopItemId'])
        elif command==5399:raise ValueError('No Google subscription in the local server')
        elif command not in (4166,5379,5384,5398):raise ValueError('Unknown shop command')
        raw=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
        if nonce is not None:db.execute('INSERT INTO shop_receipts VALUES(?,?,?,?,?)',(uid,command,nonce,body[10:],raw))
        if command==5383 and req['transactionId']:db.execute('INSERT INTO shop_transactions VALUES(?,?,?)',(uid,req['transactionId'],raw))
        return raw
