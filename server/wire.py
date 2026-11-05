"""Strict serialization using the recovered ALMA field contracts."""
import json,re,struct
from pathlib import Path
from protocol import encode_integer,decode_integer,string,read_string
SCHEMA=json.loads(Path(__file__).with_name('wire-schema.json').read_bytes())
FORMATS={'bool':'?','i8':'b','u8':'B','u16':'H','i32':'i','u32':'I','i64':'q','u64':'Q','f32':'f','f64':'d'}

def encode(kind,value):
    if isinstance(kind,dict):
        if 'list' not in kind:raise ValueError('Unsupported generic wire type')
        if len(value)>10000:raise ValueError('List exceeds response budget')
        return encode_integer(len(value))+b''.join(encode(kind['list'],v) for v in value)
    if kind in FORMATS:return struct.pack('<'+FORMATS[kind],value)
    match=re.fullmatch(r'ALMA(?:\.Login)?\.Api\.String(\d+)',kind)
    if kind=='string' or match:
        if match and len(value)>int(match[1]):raise ValueError('Native string limit exceeded')
        return string(value)
    fields=SCHEMA['types'][kind]
    if set(value)!={f['name'] for f in fields}:raise ValueError('Incomplete native structure '+kind)
    return b''.join(encode(f['type'],value[f['name']]) for f in fields)

def decode(kind,data,offset=0):
    if isinstance(kind,dict):
        if 'list' not in kind:raise ValueError('Unsupported generic wire type')
        count,offset=decode_integer(data,offset)
        if not 0<=count<=10000:raise ValueError('Invalid native list length')
        result=[]
        for _ in range(count):
            value,offset=decode(kind['list'],data,offset);result.append(value)
        return result,offset
    if kind in FORMATS:
        fmt='<'+FORMATS[kind];size=struct.calcsize(fmt)
        if offset+size>len(data):raise ValueError('Truncated native field')
        return struct.unpack_from(fmt,data,offset)[0],offset+size
    match=re.fullmatch(r'ALMA(?:\.Login)?\.Api\.String(\d+)',kind)
    if kind=='string' or match:return read_string(data,offset,int(match[1]) if match else 10000)
    result={}
    for field in SCHEMA['types'][kind]:result[field['name']],offset=decode(field['type'],data,offset)
    return result,offset
