"""Private-host ALMA login prototype. Unknown gameplay messages are not success."""
import asyncio
import json
import secrets
import sqlite3
import struct
import time
import ipaddress
from urllib.parse import urlsplit
from pathlib import Path
from protocol import decode_integer, encode_integer, packet, unpack_packet, response, string,read_string
import avatar
import progression
import home
import story
import myroom
import economy
import shops
import missions
import reconnaissance
import gameplay
import tutorial

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'runtime'
RUNTIME.mkdir(exist_ok=True)
TRANSPORT=RUNTIME/'transport.json'
HOST=json.loads(TRANSPORT.read_text())['host'] if TRANSPORT.exists() else '127.0.0.1'
if not ipaddress.IPv4Address(HOST).is_private:raise ValueError('Local server host must be a private address')
LISTEN=list(dict.fromkeys(['127.0.0.1',HOST]))
DB=sqlite3.connect(RUNTIME/gameplay.database_name())
DB.execute('CREATE TABLE IF NOT EXISTS accounts (uid INTEGER PRIMARY KEY, guid BLOB UNIQUE NOT NULL, key BLOB NOT NULL, name TEXT NOT NULL DEFAULT "Player")')
DB.commit()
if 'language_id' not in {row[1] for row in DB.execute('PRAGMA table_info(accounts)')}:
    DB.execute('ALTER TABLE accounts ADD COLUMN language_id INTEGER NOT NULL DEFAULT 0')
    DB.commit()
if 'created_at' not in {row[1] for row in DB.execute('PRAGMA table_info(accounts)')}:
    DB.execute('ALTER TABLE accounts ADD COLUMN created_at INTEGER NOT NULL DEFAULT 0')
    DB.execute('UPDATE accounts SET created_at=? WHERE created_at=0',(int(time.time()*1000),));DB.commit()
SESSIONS={}
DB.execute('CREATE TABLE IF NOT EXISTS settings (uid INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(uid,key))')
DB.execute('CREATE TABLE IF NOT EXISTS login_days (uid INTEGER NOT NULL, day INTEGER NOT NULL, PRIMARY KEY(uid,day))')
DB.execute('CREATE TABLE IF NOT EXISTS wallet (uid INTEGER NOT NULL, item_type INTEGER NOT NULL, item_id INTEGER NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY(uid,item_type,item_id))')
DB.execute('CREATE TABLE IF NOT EXISTS sessions (token BLOB PRIMARY KEY, uid INTEGER NOT NULL, expires INTEGER NOT NULL)')
DB.execute('CREATE TABLE IF NOT EXISTS avatars (uid INTEGER PRIMARY KEY, base_type INTEGER NOT NULL, last_name TEXT NOT NULL, first_name TEXT NOT NULL, custom BLOB NOT NULL)')
DB.commit()


def account(guid: bytes, key: bytes):
    row=DB.execute('SELECT uid,key FROM accounts WHERE guid=?',(guid,)).fetchone()
    if row:
        if not secrets.compare_digest(row[1],key):
            raise ValueError('Local account key mismatch')
        return row[0]
    result=DB.execute('INSERT INTO accounts(guid,key,created_at) VALUES(?,?,?)',(guid,key,int(time.time()*1000)))
    DB.commit()
    return result.lastrowid


def log(event, **values):
    with (RUNTIME/'server.jsonl').open('a',encoding='utf8') as out:
        out.write(json.dumps({'event':event,**values})+'\n')


async def serve(reader, writer, service):
    log('connected',service=service)
    pending=b''
    session_uid=None
    try:
        while chunk:=await reader.read(8192):
            pending+=chunk
            if len(pending)>65536:
                raise ValueError('Input buffer exceeded')
            while pending:
                try:
                    length,start=decode_integer(pending)
                except ValueError:
                    if len(pending)<10:break
                    raise
                if not 0<abs(length)<=5000:
                    log('frame-prefix',service=service,header=pending[:8].hex(),decoded_length=length)
                    raise ValueError('Invalid native frame size')
                if len(pending)<start+abs(length)+2:break
                body, encrypted, used=unpack_packet(pending)
                pending=pending[used:]
                if encrypted:
                    # Recovered LoginAPI context constructs DummyPacketCipher.
                    # Encode wraps the original complete packet inside a second
                    # flagged envelope; Decode returns that inner packet.
                    inner,inner_encrypted,inner_used=unpack_packet(body)
                    if inner_encrypted or inner_used!=len(body):raise ValueError('Invalid nested login frame')
                    body=inner
                if len(body)<10:raise ValueError('Truncated request header')
                command,timestamp=struct.unpack_from('<Hq',body)
                log('request',service=service,command=command,bytes=len(body),timestamp=timestamp,encrypted=encrypted)
                if service=='login' and command in (0,3):
                    minimum=42 if command==3 else 44
                    if len(body)<minimum:raise ValueError('Truncated login identity')
                    uid=account(body[10:26],body[26:42])
                    if command==3:
                        payload=struct.pack('<q',uid)+string('US')+string('EN')
                    else:
                        token=secrets.token_bytes(16)
                        SESSIONS[token]=uid
                        DB.execute('INSERT INTO sessions VALUES(?,?,?)',(token,uid,int(time.time())+3600));DB.commit()
                        payload=struct.pack('<q',uid)+ipaddress.IPv4Address(HOST).packed+struct.pack('<i',11891)+token
                    encoded=packet(response(command,timestamp,payload))
                    writer.write(encoded)
                    await writer.drain()
                    log('login-response',command=command,uid=uid,bytes=len(encoded),encrypted=encrypted)
                elif service=='game' and command==1:
                    if len(body)!=26:raise ValueError('Invalid Hello request')
                    row=DB.execute('SELECT uid FROM sessions WHERE token=? AND expires>?',(body[10:26],int(time.time()))).fetchone()
                    session_uid=row[0] if row else None
                    if session_uid is None:raise ValueError('Unrecognized local session token')
                    encoded=packet(response(command,timestamp,struct.pack('<q',session_uid)))
                    writer.write(encoded)
                    await writer.drain()
                    log('game-session-ready',uid=session_uid)
                elif service=='game' and command==144:
                    if session_uid is None or len(body)!=10:raise ValueError('Invalid session liveness request')
                    writer.write(packet(response(command,timestamp)))
                    await writer.drain()
                    log('session-alive',uid=session_uid)
                elif service=='game' and (command in reconnaissance.COMMANDS or command in missions.COMMANDS or command in economy.COMMANDS or command in shops.COMMANDS or command in myroom.COMMANDS or command in progression.COMMANDS or command in home.COMMANDS or command in story.COMMANDS or command in (4096,4097,4098,4099,4100,4101,4102,4103,4105,4115,4130,4131,4167,4370,4880,4881,4882,5380,5381,5386,5387)):
                    if session_uid is None:raise ValueError('Gameplay login before Hello')
                    if command==4099:
                        if len(body)!=11:raise ValueError('Invalid user language setting')
                        DB.execute('UPDATE accounts SET language_id=? WHERE uid=?',(body[10],session_uid));DB.commit()
                    # CommonResponse: fixed server milliseconds, VInt list
                    # count, mission flag, fixed action ID.
                    payload=struct.pack('<q',int(time.time()*1000))+encode_integer(0)+b'\0'+struct.pack('<q',0)
                    if command in progression.COMMANDS:payload+=progression.handle(DB,session_uid,command,body)
                    if command in home.COMMANDS:payload+=home.handle(DB,session_uid,body,command)
                    if command in story.COMMANDS:payload+=story.handle(DB,session_uid,command,body)
                    if command in myroom.COMMANDS:payload+=myroom.handle(DB,session_uid,command,body)
                    if command in economy.COMMANDS:payload+=economy.handle(DB,session_uid,command,body)
                    if command in shops.COMMANDS:payload+=shops.handle(DB,session_uid,command,body)
                    if command in missions.COMMANDS:payload+=missions.handle(DB,session_uid,command,body)
                    if command in reconnaissance.COMMANDS:payload+=reconnaissance.handle(DB,session_uid,command,body)
                    if command==4167:
                        from wire import SCHEMA,decode,encode
                        request,end=decode(SCHEMA['commands']['4167']['request'],body,10)
                        if end!=len(body):raise ValueError('Trailing local name validation request')
                        # Offline names do not depend on the unavailable official
                        # moderation endpoint. Reject empty/control-only input.
                        invalid=[r['index'] for r in request['checkWordList'] if not r['checkWord'].strip() or any(ord(ch)<32 for ch in r['checkWord'])]
                        payload+=encode({'list':'u16'},invalid)
                    if command==4097:payload+=struct.pack('<Biq',2,-1,0)
                    if command in (4880,4881,4882):payload+=avatar.handle(DB,ROOT,session_uid,command,body)
                    if command in (4130,4131):payload+=avatar.inventory(ROOT,body,sword=command==4131)
                    if command==4098:payload+=struct.pack('<iiiii',58591,58782,58782,10000001,10000001)
                    if command==4100:
                        payload+=bytes([DB.execute('SELECT language_id FROM accounts WHERE uid=?',(session_uid,)).fetchone()[0]])
                    if command==4101:
                        count,offset=decode_integer(body,10)
                        if not 0<=count<=100:raise ValueError('Invalid KVS key count')
                        entries=[];keys=[]
                        for _ in range(count):
                            key,offset=read_string(body,offset,30);keys.append(key)
                            row=DB.execute('SELECT value FROM settings WHERE uid=? AND key=?',(session_uid,key)).fetchone()
                            if key=='tutorial_flags' and tutorial.enabled():
                                value=tutorial.unlock(row[0] if row else '[]')
                                DB.execute('INSERT INTO settings VALUES(?,?,?) ON CONFLICT(uid,key) DO UPDATE SET value=excluded.value',(session_uid,key,value));DB.commit()
                                entries.append(string(key)+string(value))
                            elif row:entries.append(string(key)+string(row[0]))
                        if offset!=len(body):raise ValueError('Trailing KVS request bytes')
                        payload+=encode_integer(len(entries))+b''.join(entries)
                        log('settings-read',uid=session_uid,keys=keys)
                    if command==4102:
                        key,offset=read_string(body,10,30);value,offset=read_string(body,offset,100)
                        if offset!=len(body):raise ValueError('Trailing KVS write bytes')
                        if key=='tutorial_flags' and tutorial.enabled():value=tutorial.unlock(value)
                        DB.execute('INSERT INTO settings(uid,key,value) VALUES(?,?,?) ON CONFLICT(uid,key) DO UPDATE SET value=excluded.value',(session_uid,key,value));DB.commit()
                    if command==4103:payload+=encode_integer(0)
                    if command==4105:
                        if len(body)!=18:raise ValueError('Invalid new-day request')
                        day=int(time.time()//86400)
                        fresh=DB.execute('INSERT OR IGNORE INTO login_days(uid,day) VALUES(?,?)',(session_uid,day)).rowcount
                        economy.setup(DB);economy.refresh_login(DB,session_uid)
                        DB.commit()
                        days={r[0] for r in DB.execute('SELECT day FROM login_days WHERE uid=?',(session_uid,))}
                        continuous=0
                        while day-continuous in days:continuous+=1
                        payload+=struct.pack('<BiiH',bool(fresh),len(days),continuous,0)
                        payload+=struct.pack('<HHqH',100,300,int(time.time()*1000)+300000,0)
                        payload+=struct.pack('<Bi',0,-1)
                    if command==4115:
                        if len(body)!=14:raise ValueError('Invalid inventory page request')
                        page=struct.unpack_from('<i',body,10)[0]
                        if page not in (0,1):raise ValueError('Inventory page outside local range')
                        # Testing supplies use the recovered native currency
                        # caps and the five ticket IDs present in gasha costs.
                        if gameplay.currency():
                            for item_id in (150000001,150000002,150000003,150000004,151000001):
                                DB.execute('INSERT INTO wallet VALUES(?,?,?,?) ON CONFLICT(uid,item_type,item_id) DO UPDATE SET quantity=max(quantity,excluded.quantity)',(session_uid,15,item_id,9999))
                        DB.commit()
                        items=DB.execute('SELECT item_type,item_id,quantity FROM wallet WHERE uid=? ORDER BY item_type,item_id',(session_uid,)).fetchall()
                        payload+=struct.pack('<iiiii',page,100,page,*gameplay.stones(DB,session_uid))+encode_integer(len(items))
                        for item_type,item_id,quantity in items:payload+=struct.pack('<Biiqq',item_type,item_id,quantity,-1,-1)
                    if command==5380:payload+=struct.pack('<ii',*gameplay.stones(DB,session_uid))
                    if command==4370:
                        name,created=DB.execute('SELECT name,created_at FROM accounts WHERE uid=?',(session_uid,)).fetchone()
                        days=DB.execute('SELECT count(*) FROM login_days WHERE uid=?',(session_uid,)).fetchone()[0]
                        profile_row=DB.execute('SELECT value FROM settings WHERE uid=? AND key=?',(session_uid,'profile')).fetchone()
                        profile=json.loads(profile_row[0]) if profile_row else {}
                        missions.setup(DB)
                        payload+=struct.pack('<BBii',profile.get('birthdayMm',0),profile.get('birthdayDd',0),profile.get('affiliationId',0),profile.get('itemId',940000000))+string(name)+struct.pack('<HiiiB',missions.level(DB,session_uid),0,0,0,0)
                        payload+=struct.pack('<iHiq',0,0,days,created)+struct.pack('<9i',*([0]*9))
                    if command in (4372,6481,6482):
                        active=missions.task(DB,session_uid)
                        current,total=missions.progress(DB,session_uid,active) if active else (0,1)
                        if current>=total or missions.ready_count(DB,session_uid):
                            # CommonResponse.achievedMissionFlg tells the native
                            # menus to request updated mission/task status.
                            payload=payload[:9]+b'\1'+payload[10:]
                    encoded=packet(response(command,timestamp,payload))
                    writer.write(encoded)
                    await writer.drain()
                    log('player-login-ready',uid=session_uid,command=command)
                else:
                    empty_lists=json.loads((ROOT/'server/empty_lists.json').read_text(encoding='utf8'))
                    entry=empty_lists.get(str(command)) if service=='game' and session_uid is not None else None
                    if entry:
                        payload=struct.pack('<q',int(time.time()*1000))+encode_integer(0)+b'\0'+struct.pack('<q',0)+bytes.fromhex(entry['suffix'])
                        encoded=packet(response(command,timestamp,payload))
                        writer.write(encoded);await writer.drain()
                        log('empty-account-list',uid=session_uid,command=command,name=entry['name'])
                        continue
                    log('unsupported',service=service,command=command)
                    encoded=packet(response(command,timestamp,status=1))
                    writer.write(encoded)
                    await writer.drain()
    except Exception as error:
        log('connection-error',service=service,error=str(error))
    finally:
        writer.close()
        await writer.wait_closed()


async def main():
    login=await asyncio.start_server(lambda r,w:serve(r,w,'login'),LISTEN,11890)
    game=await asyncio.start_server(lambda r,w:serve(r,w,'game'),LISTEN,11891)
    http=await asyncio.start_server(serve_http,LISTEN,11892)
    extra_http=await asyncio.start_server(serve_http,HOST,80) if HOST!='127.0.0.1' else None
    log('ready',login=11890,game=11891,http=11892)
    async with login,game,http:
        await asyncio.gather(login.serve_forever(),game.serve_forever(),http.serve_forever())


async def serve_http(reader,writer):
    try:
        header=await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'),10)
        if len(header)>16384:raise ValueError('Oversized HTTP header')
        method,target,_=header.split(b'\r\n',1)[0].decode('ascii').split(' ',2)
        path=urlsplit(target).path
        log('http-request',method=method,path=path)
        if path=='/health':
            status=200;payload={'project':'Project: Bankai','status':'local-prototype'}
        elif path.startswith('/information/') and path.endswith('.json'):
            status=200;payload=[]
        elif path=='/maintenance/maintenance.json':
            status=200;payload={'beginDate':'','endDate':'','infomationId':0,'maintenanceMode':0,'andJp':False,'andWw':False,'iosJp':False,'iosWw':False}
        elif path.startswith('/clientdata/') and path.rsplit('/',1)[-1] in ('catalog_0.0.0.hash','catalog_0.0.0.bin'):
            status=200;payload=None
            asset_file=ROOT/'assets/phone-external/files/com.unity.addressables'/path.rsplit('/',1)[-1]
        elif path.startswith('/clientdata/') and (ROOT/'assets/recovered-master'/(path.rsplit('/',1)[-1]+'.gz')).is_file():
            status=200;payload=None
            asset_file=ROOT/'assets/recovered-master'/(path.rsplit('/',1)[-1]+'.gz')
        else:
            status=404;payload={'error':'Local route not implemented'}
        body=asset_file.read_bytes() if payload is None else json.dumps(payload).encode('utf8')
        writer.write(f'HTTP/1.1 {status} {"OK" if status==200 else "Not Found"}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode()+body)
        await writer.drain()
    except Exception as e:log('http-error',error=str(e))
    finally:writer.close();await writer.wait_closed()


if __name__=='__main__':asyncio.run(main())
