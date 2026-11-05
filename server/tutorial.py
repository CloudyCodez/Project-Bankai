"""Optional free-play unlocks in the client's native hexadecimal bitset format."""
import json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Native TutorialFlag enum plus IDs actually referenced by GuidedTutorial.
IDS=tuple(list(range(1001,1008))+[1009]+list(range(2001,2025))+list(range(3001,3005))+list(range(4001,4014)))

def enabled():
    p=ROOT/'runtime/gameplay.json'
    return p.exists() and json.loads(p.read_bytes()).get('skipTutorial',False) is True

def unlock(value='[]'):
    if not re.fullmatch(r'\[(?:[0-9a-fA-F]+(?:,[0-9a-fA-F]+)*)?\]',value):raise ValueError('Malformed native tutorial flags')
    words=[int(x,16) for x in value[1:-1].split(',')] if value!='[]' else []
    if len(words)>16 or any(x>=1<<24 for x in words):raise ValueError('Tutorial flag capacity exceeded')
    for flag in IDS:
        group,kind=divmod(flag,1000)
        while len(words)<group:words.append(0)
        words[group-1]|=1<<(kind-1)
    return '['+','.join(format(x,'x') for x in words)+']'
