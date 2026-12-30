"""STUN and ufrag rules, checked against the RFCs' own examples where they have them."""

import random
import struct
import unittest
import zlib

import stun
import ufrag

# RFC 5769 section 2.1: a sample connectivity check, username "evtj:h6vY", password "VOkJxbRl1RmTxUk/WvJxBt".
RFC5769_REQUEST = bytes.fromhex(
    "000100582112a442b7e7a701bc34d686fa87dfae802200105354554e20746573"
    "7420636c69656e74002400046e0001ff80290008932ff9b151263b3600060009"
    "6576746a3a68367659202020000800149aeaa70cbfd8cb56781ef2b5b2d3f249"
    "c1b571a280280004e57a3bcf"
)


class Stun(unittest.TestCase):
    def test_rfc5769_sample_reads_and_verifies(self):
        self.assertTrue(stun.is_stun(RFC5769_REQUEST))
        self.assertEqual(stun.username_of(RFC5769_REQUEST), "evtj:h6vY")
        self.assertTrue(stun.integrity_ok(RFC5769_REQUEST, "VOkJxbRl1RmTxUk/WvJxBt"))
        self.assertFalse(stun.integrity_ok(RFC5769_REQUEST, "VOkJxbRl1RmTxUk/WvJxBu"))

    def test_rfc5769_sample_is_rebuilt_byte_for_byte(self):
        # Everything before MESSAGE-INTEGRITY, then the module's own MESSAGE-INTEGRITY and FINGERPRINT.
        mi_at = next(at for at, kind, _ in stun.attributes(RFC5769_REQUEST) if kind == stun.MESSAGE_INTEGRITY)
        rebuilt = stun._finish(stun.BINDING_REQUEST, RFC5769_REQUEST[8:20], RFC5769_REQUEST[20:mi_at], "VOkJxbRl1RmTxUk/WvJxBt")
        self.assertEqual(rebuilt, RFC5769_REQUEST)

    def test_our_check_verifies_and_has_a_correct_fingerprint(self):
        check = stun.binding_request("c1t1x7KqP2:alce", "p" * 24, bytes(12), 2130706431, 1)
        self.assertTrue(stun.integrity_ok(check, "p" * 24))
        self.assertFalse(stun.integrity_ok(check, "q" * 24))
        *_, (at, kind, value) = stun.attributes(check)
        self.assertEqual(kind, stun.FINGERPRINT)
        self.assertEqual(struct.unpack("!I", value)[0], (zlib.crc32(check[:at]) ^ 0x5354554E) & 0xFFFFFFFF)

    def test_success_carries_the_address(self):
        reply = stun.binding_success(bytes(12), ("192.0.2.10", 54321), "p" * 24)
        self.assertEqual(stun.xor_mapped(reply), ("192.0.2.10", 54321))
        self.assertTrue(stun.integrity_ok(reply, "p" * 24))


class Ufrag(unittest.TestCase):
    def test_made_ufrags_follow_the_grammar_and_carry_36_random_bits(self):
        rng = random.Random(1)
        for _ in range(1000):
            u = ufrag.make("c1", "t7", rng)
            self.assertTrue(ufrag.valid(u))
            self.assertEqual(ufrag.random_bits(u), 36)
            self.assertGreaterEqual(ufrag.random_bits(u), 24)  # RFC 8445 section 5.3
            self.assertEqual(ufrag.route(u + ":alce"), ("c1", "t7"))

    def test_grammar(self):
        self.assertTrue(ufrag.valid("alce"))
        self.assertFalse(ufrag.valid("abc"))  # under 4 characters
        self.assertFalse(ufrag.valid("A42-useast-x7Kq"))  # a hyphen is not an ice-char
        self.assertIsNone(ufrag.route("srv7:alce"))  # too short to carry a route and 24 random bits


if __name__ == "__main__":
    unittest.main()
