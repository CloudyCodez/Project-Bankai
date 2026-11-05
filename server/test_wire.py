import struct,unittest,json
from pathlib import Path
import wire

class WireTests(unittest.TestCase):
    def test_startup_records_follow_recovered_response_contracts(self):
        entries=json.loads(Path(__file__).with_name('empty_lists.json').read_text())
        for command,entry in entries.items():
            with self.subTest(command=command):
                response=wire.SCHEMA['commands'][command]['response']
                raw=bytes.fromhex(entry['suffix']);offset=0
                for field in wire.SCHEMA['types'][response][1:]:
                    _,offset=wire.decode(field['type'],raw,offset)
                self.assertEqual(offset,len(raw))
    def test_captured_live_version_contract(self):
        value={'common':{'serverTime':1793321730732,'userDataVersion':[],'achievedMissionFlg':0,'actionId':0},'masterCdnVersion':58591,'androidAssetVersion':58782,'iosAssetVersion':58782,'androidRomVersion':10000001,'iosRomVersion':10000001}
        raw=wire.encode('ALMA.Api.GetVersionResponse',value)
        self.assertEqual(raw,struct.pack('<q',1793321730732)+b'\x80\0'+struct.pack('<q5i',0,58591,58782,58782,10000001,10000001))
        actual,end=wire.decode('ALMA.Api.GetVersionResponse',raw)
        self.assertEqual(actual,value);self.assertEqual(end,len(raw))
    def test_missing_fields_and_truncation_rejected(self):
        with self.assertRaises(ValueError):wire.encode('ALMA.Api.CustomizeItem',{'itemId':910100000})
        with self.assertRaises(ValueError):wire.decode('ALMA.Api.CustomizeItem',b'\0'*11)
    def test_native_collection_and_string_bounds(self):
        value=[{'itemId':910100000,'registeredDate':-1},{'itemId':910600000,'registeredDate':-1}]
        kind={'list':'ALMA.Api.CustomizeItem'};raw=wire.encode(kind,value)
        self.assertEqual(wire.decode(kind,raw),(value,len(raw)))
        with self.assertRaises(ValueError):wire.encode('ALMA.Api.String10','a'*11)

    def test_home_response_contains_valid_recovered_initial_story(self):
        import home,progression
        raw=home.handle(None,1,b'\0'*10);result={};offset=0
        for field in wire.SCHEMA['types']['ALMA.Api.GetHomeInfoResponse'][1:]:
            result[field['name']],offset=wire.decode(field['type'],raw,offset)
        self.assertEqual(offset,len(raw))
        story=result['currentMainStoryProgress']
        self.assertEqual(story['inProgressStoryId'],-1)
        self.assertTrue(any(r['story_id']==story['highestReachedStoryId'] and r['map_id']==story['highestReachedMapId'] for r in progression.table('StoryMap')))
        self.assertGreater(result['staminaInfo']['currentStamina'],0)
        with self.assertRaises(ValueError):home.handle(None,1,b'')

    def test_no_personal_message_uses_native_negative_sentinel(self):
        entries=json.loads(Path(__file__).with_name('empty_lists.json').read_text())
        raw=bytes.fromhex(entries['4356']['suffix'])
        self.assertEqual(struct.unpack_from('<q',raw)[0],-1)
