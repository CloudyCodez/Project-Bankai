import struct
import unittest
from protocol import encode_integer, decode_integer, login_request, checksum, packet, unpack_packet


class PayloadTests(unittest.TestCase):
    def test_native_packet_signed_checksum_and_stream_boundaries(self):
        self.assertEqual(checksum(bytes([0x80,0xff,1])),127)
        for body in (b'abc',bytes(range(256)),b'x'*5000):
            for encrypted in (False,True):
                raw=packet(body,encrypted)
                self.assertEqual(unpack_packet(raw+b'following'),(body,encrypted,len(raw)))
                with self.assertRaises(ValueError):unpack_packet(raw[:-1])
                with self.assertRaises(ValueError):unpack_packet(raw[:-1]+bytes([raw[-1]^1]))
    def test_native_integer_boundary_vectors(self):
        vectors = {0: '80', 1: '81', 63: 'bf', 64: '0081', 8191: '3fff',
                   8192: '000081', -1: 'c0', -2: 'c1', -64: 'ff', -65: '4081'}
        for value, hex_bytes in vectors.items():
            raw = bytes.fromhex(hex_bytes)
            self.assertEqual(encode_integer(value), raw)
            self.assertEqual(decode_integer(raw), (value, len(raw)))
        for value in (-(1 << 63), (1 << 63) - 1):
            self.assertEqual(decode_integer(encode_integer(value))[0], value)

    def test_bad_integer_packets(self):
        for packet in (b'', b'\0', b'\0\x80', b'\0' * 11, b'\x3f' * 9 + b'\xff'):
            with self.assertRaises(ValueError):
                decode_integer(packet)

    def test_login_payload_layout(self):
        packet = login_request(123, bytes(range(16)), b'k' * 16, 5, 'US', 'EN')
        self.assertEqual(packet[:10], struct.pack('<Hq', 0, 123))
        self.assertEqual(packet[10:26], bytes(range(16)))
        self.assertEqual(packet[26:42], b'k' * 16)
        self.assertEqual(packet[42:], b'\x05\0\x82US\x82EN')
        with self.assertRaises(ValueError):
            login_request(0, b'bad', b'k' * 16, 5, 'US', 'EN')


if __name__ == '__main__':
    unittest.main()
