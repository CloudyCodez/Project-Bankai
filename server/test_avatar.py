import sqlite3, struct, unittest
from pathlib import Path
import avatar
from protocol import string

class AvatarTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE avatars (uid INTEGER PRIMARY KEY,base_type INTEGER,last_name TEXT,first_name TEXT,custom BLOB)')
        self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
        self.root=Path(__file__).resolve().parents[1]
    def tearDown(self): self.db.close()
    def test_fresh_avatar_and_saved_creation(self):
        result=avatar.handle(self.db,self.root,1,4880,b'\0'*10)
        self.assertEqual(len(result),144)
        self.assertEqual(struct.unpack_from('<iqHHiBB',result),(1,0,0,0,1060,1,0))
        custom=result[24:]
        self.assertEqual(struct.unpack_from('<i',custom)[0],910100000)
        avatar.handle(self.db,self.root,1,4881,b'\0'*10+string('Cloud')+string('Tester'))
        reply=avatar.handle(self.db,self.root,1,4882,b'\0'*10+b'\1'+custom)
        self.assertEqual(reply,string('Cloud')+string('Tester'))
        row=avatar.get_avatar(self.db,self.root,1)
        self.assertEqual(row,(1,'Cloud','Tester',custom))
    def test_invalid_parts_do_not_overwrite_appearance(self):
        before=avatar.get_avatar(self.db,self.root,1)
        invalid=struct.pack('<i',123)+before[3][4:]
        with self.assertRaises(ValueError):avatar.handle(self.db,self.root,1,4882,b'\0'*11+invalid)
        self.assertEqual(avatar.get_avatar(self.db,self.root,1),before)
    def test_all_enabled_avatar_and_sword_parts_are_owned(self):
        from progression import table
        from wire import decode
        for sword,name in [(False,'ItemCustomAvatar'),(True,'ItemCustomSword')]:
            raw=avatar.inventory(self.root,b'\0'*10+struct.pack('<i',1),sword=sword)
            items,end=decode({'list':'ALMA.Api.CustomizeItem'},raw,12)
            self.assertEqual(end,len(raw))
            self.assertEqual({r['itemId'] for r in items},{r['item_id'] for r in table(name) if not r['disable_flag']})
            second=avatar.inventory(self.root,b'\0'*10+struct.pack('<i',2),sword=sword)
            self.assertEqual(decode({'list':'ALMA.Api.CustomizeItem'},second,12)[0],[])
