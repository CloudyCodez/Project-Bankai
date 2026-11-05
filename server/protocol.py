"""Recovered ALMA message payload primitives; TCP/TLS framing is still unknown.

Native ARM64 evidence: 540ee78 signed integer, 540d528 uint16,
540d690 int64, 540f080 message header, 4ec902c login request.
Addresses refer to ELF virtual addresses, not the exported file offsets.
"""
import struct


def checksum(body: bytes) -> int:
    return (~sum(byte if byte < 128 else byte - 256 for byte in body)) & 0xffff


def packet(body: bytes, encrypted: bool = False) -> bytes:
    if not 0 < len(body) <= 5000:
        raise ValueError('Packet outside native length bounds')
    return encode_integer(-len(body) if encrypted else len(body)) + body + struct.pack('<H', checksum(body))


def unpack_packet(data: bytes) -> tuple[bytes, bool, int]:
    length, offset = decode_integer(data)
    if not 0 < abs(length) <= 5000:
        raise ValueError('Packet outside native length bounds')
    end = offset + abs(length)
    if len(data) < end + 2:
        raise ValueError('Truncated packet')
    body = data[offset:end]
    if checksum(body) != struct.unpack_from('<H', data, end)[0]:
        raise ValueError('Packet checksum mismatch')
    return body, length < 0, end + 2


def string(text: str) -> bytes:
    raw = text.encode('utf-8')
    return encode_integer(len(raw)) + raw


def read_string(data: bytes, offset: int, limit: int) -> tuple[str, int]:
    length, offset=decode_integer(data,offset)
    if not 0<=length<=limit*4 or offset+length>len(data):raise ValueError('Invalid string byte length')
    value=data[offset:offset+length].decode('utf8')
    if len(value)>limit:raise ValueError('String exceeds native character limit')
    return value,offset+length


def response(command: int, timestamp: int, payload: bytes = b'', status: int = 0) -> bytes:
    return struct.pack('<HqH', command, timestamp, status) + payload


def encode_integer(value: int) -> bytes:
    if not -(1 << 63) <= value < (1 << 63):
        raise ValueError('Integer outside signed 64-bit range')
    magnitude = value if value >= 0 else ~value
    output = bytearray([(magnitude & 0x3f) | (0x40 if value < 0 else 0)])
    magnitude >>= 6
    while magnitude:
        output.append(magnitude & 0x7f)
        magnitude >>= 7
    output[-1] |= 0x80
    return bytes(output)


def decode_integer(data: bytes, offset: int = 0) -> tuple[int, int]:
    start = offset
    if offset >= len(data):
        raise ValueError('Truncated integer')
    first = data[offset]
    offset += 1
    negative = bool(first & 0x40)
    magnitude = first & 0x3f
    current = first
    shift = 6
    while not current & 0x80:
        if offset >= len(data) or offset - start >= 10:
            raise ValueError('Truncated or oversized integer')
        current = data[offset]
        offset += 1
        magnitude |= (current & 0x7f) << shift
        shift += 7
    value = ~magnitude if negative else magnitude
    if not -(1 << 63) <= value < (1 << 63) or encode_integer(value) != data[start:offset]:
        raise ValueError('Noncanonical integer')
    return value, offset


def login_request(timestamp: int, guid: bytes, key: bytes, api_version: int,
                  region: str, language: str) -> bytes:
    if len(guid) != 16 or len(key) != 16:
        raise ValueError('Login identity and key must contain 16 bytes')
    # These two protocol fields have a recovered native String2 character limit.
    if len(region) > 2 or len(language) > 2 or not region.isascii() or not language.isascii():
        raise ValueError('Region/language must be at most two ASCII characters')
    output = struct.pack('<Hq', 0, timestamp) + guid + key + struct.pack('<H', api_version)
    for text in (region, language):
        raw = text.encode('ascii')
        output += encode_integer(len(raw)) + raw
    return output
