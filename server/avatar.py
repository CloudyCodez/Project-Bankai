"""Native avatar wire contract and recovered starter appearance."""
import gzip
import json
import struct
from pathlib import Path
from protocol import string, read_string
from wire import encode

MASTER_GUID = 'b6765fa1f661b7645ae9d4234c8b1397'
PART_CATEGORIES = (100, 200, 201, 400, 500, 600)


def default_custom(root: Path) -> bytes:
    rows = json.loads(gzip.decompress((root/'assets/recovered-master'/f'{MASTER_GUID}.gz').read_bytes()))['data']
    return b''.join(struct.pack('<5i', next(r['item_id'] for r in rows if r['category']==category and r['number']==0), 0, 0, 0, 0) for category in PART_CATEGORIES)


def validate_custom(root: Path, custom: bytes):
    if len(custom) != 120:
        raise ValueError('Invalid avatar custom length')
    rows = json.loads(gzip.decompress((root/'assets/recovered-master'/f'{MASTER_GUID}.gz').read_bytes()))['data']
    for index, category in enumerate(PART_CATEGORIES):
        item_id = struct.unpack_from('<i', custom, index*20)[0]
        if not any(r['item_id']==item_id and r['category']==category and not r['disable_flag'] for r in rows):
            raise ValueError('Avatar part is not in the recovered category')


def get_avatar(db, root: Path, uid: int):
    row = db.execute('SELECT base_type,last_name,first_name,custom FROM avatars WHERE uid=?', (uid,)).fetchone()
    if row is None:
        row = (0, '', '', default_custom(root))
        db.execute('INSERT INTO avatars VALUES(?,?,?,?,?)', (uid, *row))
        db.commit()
    return row


def handle(db, root: Path, uid: int, command: int, body: bytes) -> bytes:
    base_type, last, first, custom = get_avatar(db, root, uid)
    if command == 4880:
        if len(body)!=10: raise ValueError('Invalid avatar info request')
        from progression import setup,tactics,character
        from development import owned
        setup(db)
        stats=character(db,uid,owned(db,uid,1001010))
        slot,_=tactics(db,uid);db.commit()
        # AvatarInfo(reader): Int32, Int64, UInt16, UInt16, Int32,
        # Byte slot, Byte base, String12 last/first, AvatarCustomInfo.
        return struct.pack('<iqHHiBB', stats['level'], stats['charaExp'], stats['grade'], stats['soulRank'], stats['sp'], slot, base_type)+string(last)+string(first)+custom
    if command == 4881:
        last, offset = read_string(body, 10, 9)
        first, offset = read_string(body, offset, 9)
        if offset != len(body): raise ValueError('Trailing avatar name data')
        db.execute('UPDATE avatars SET last_name=?,first_name=? WHERE uid=?', (last, first, uid))
        db.commit()
        return b''
    if command == 4882:
        if len(body)!=131 or body[10] not in (0, 1): raise ValueError('Invalid avatar base/custom request')
        validate_custom(root, body[11:])
        db.execute('UPDATE avatars SET base_type=?,custom=? WHERE uid=?', (body[10],body[11:],uid))
        db.commit()
        return string(last)+string(first)
    raise ValueError('Unknown avatar command')


def inventory(root: Path, body: bytes, sword: bool = False) -> bytes:
    if len(body)!=14:raise ValueError('Invalid avatar inventory request')
    page=struct.unpack_from('<i',body,10)[0]
    if page<1:raise ValueError('Customization inventory starts at native page 1')
    # Test accounts own every enabled part, including story reward parts.
    # Disabled entries may refer to absent assets and remain excluded.
    from progression import table
    rows=table('ItemCustomSword' if sword else 'ItemCustomAvatar')
    items=[{'itemId':r['item_id'],'registeredDate':-1} for r in rows if not r['disable_flag']]
    return struct.pack('<iii',page,175,max(1,(len(items)+174)//175))+encode({'list':'ALMA.Api.CustomizeItem'},items[(page-1)*175:page*175])
