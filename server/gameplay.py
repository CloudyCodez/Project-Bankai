"""Local play rules; Custom is the backward-compatible default."""
import json
from pathlib import Path
CONFIG=Path(__file__).resolve().parents[1]/'runtime/gameplay.json'

def custom():
    return not CONFIG.exists() or json.loads(CONFIG.read_bytes()).get('mode','custom')!='vanilla'

def option(name):
    return custom() and (not CONFIG.exists() or json.loads(CONFIG.read_bytes()).get(name,True) is True)

def materials():return option('renewableMaterials')
def currency():return option('infiniteCurrency')

def inventory(db,uid,name,kind):
    from progression import table
    if (currency() if kind==15 else materials()):return [dict(itemId=r['item_id'],itemNum=r['num_limit']) for r in table(name)]
    return [dict(itemId=item,itemNum=count) for item,count in db.execute('SELECT item_id,quantity FROM wallet WHERE uid=? AND item_type=? AND quantity>0 ORDER BY item_id',(uid,kind))]

def stones(db,uid):
    if currency():return (500000,499999)
    values=dict(db.execute('SELECT item_id,quantity FROM wallet WHERE uid=? AND item_type=10',(uid,)))
    return values.get(100000000,0),values.get(100000001,0)

def database_name():
    import re
    config=json.loads(CONFIG.read_bytes()) if CONFIG.exists() else {}
    value=config.get('saveFile')
    if value is not None:
        if value not in ('players.sqlite3','players-vanilla.sqlite3') and not re.fullmatch(r'profiles/[a-f0-9]{32}\.sqlite3',value):raise ValueError('Invalid profile database path')
        return value
    return 'players.sqlite3' if custom() else 'players-vanilla.sqlite3'
