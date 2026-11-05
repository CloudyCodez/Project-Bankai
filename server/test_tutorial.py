import unittest
from tutorial import unlock,IDS
class TutorialTests(unittest.TestCase):
    def test_native_hex_groups_preserved_and_all_known_locks_removed(self):
        result=unlock('[3,401802]')
        words=[int(x,16) for x in result[1:-1].split(',')]
        for flag in IDS:
            group,kind=divmod(flag,1000)
            self.assertTrue(words[group-1] & 1<<(kind-1))
        self.assertEqual(result,unlock(result))
        self.assertLessEqual(len(words),16)
        self.assertTrue(all(x<1<<24 for x in words))
        self.assertEqual(unlock('[800003]')[:7],'[80017f')
    def test_malformed_flags_rejected(self):
        for value in ['garbage','[1000000]','[-1]','[1,]']:
            with self.assertRaises(ValueError):unlock(value)
