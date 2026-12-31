"""The relay routes on the ufrag and nothing else, and the transceiver is the only one that can check anything."""

import random
import unittest

import inner
from client import Alice
from relay import Relay, kind
from transceiver import Transceiver

INSIDE = {"t0": ("10.0.1.10", 4000), "t1": ("10.0.1.11", 4000)}
ALICE = ("192.0.2.10", 54321)


def setup():
    rng = random.Random(3)
    ts = {n: Transceiver(n, "c1", rng) for n in INSIDE}
    call = ts["t1"].answer("alce")
    return Relay("c1", INSIDE), ts, call, Alice(call, rng)


def send(relay, ts, data, src, now):
    """One packet from a client through the relay to a transceiver and any answer back. Returns (the transceiver it
    went to or None, the packets that reach the client)."""
    by_addr = {a: n for n, a in INSIDE.items()}
    out = relay.from_client(data, src, now)
    if not out:
        return None, []
    [(dst, packet)] = out
    name = by_addr[dst]
    back = [r for reply in ts[name].from_relay(packet) for r in relay.from_transceiver(reply, name, now)]
    return name, [p for to, p in back if to == src]


class Relaying(unittest.TestCase):
    def test_first_byte_kinds(self):
        self.assertEqual([kind(b) for b in (0, 1, 3, 22, 63, 128, 191, 200)],
                         ["STUN", "STUN", "STUN", "DTLS", "DTLS", "RTP/RTCP", "RTP/RTCP", "other"])

    def test_check_goes_to_the_transceiver_its_ufrag_names_and_the_answer_comes_back(self):
        relay, ts, call, alice = setup()
        [(dst, data)] = relay.from_client(alice.check(), ALICE, 0.0)
        self.assertEqual(dst, INSIDE["t1"])
        self.assertEqual(inner.unwrap(data)[0], ALICE)
        self.assertNotIn(ALICE, relay.flows)  # not until t1 answers
        [reply] = ts["t1"].from_relay(data)
        [(to, out)] = relay.from_transceiver(reply, "t1", 0.0)
        self.assertEqual(to, ALICE)
        self.assertTrue(alice.answer_ok(out))
        self.assertEqual(relay.flows[ALICE].transceiver, "t1")

    def test_only_the_flows_transceiver_can_send_to_its_client(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        self.assertEqual(relay.from_transceiver(inner.wrap(ALICE, b"\x80" + bytes(20)), "t0", 0.1), [])
        self.assertEqual(relay.dropped["reply to a client another transceiver owns"], 1)
        self.assertEqual(len(relay.from_transceiver(inner.wrap(ALICE, b"\x80" + bytes(20)), "t1", 0.1)), 1)

    def test_media_needs_a_flow(self):
        relay, ts, call, alice = setup()
        self.assertEqual(send(relay, ts, alice.media(), ALICE, 0.0), (None, []))
        send(relay, ts, alice.check(), ALICE, 0.0)
        self.assertEqual(send(relay, ts, alice.media(), ALICE, 0.1)[0], "t1")
        self.assertEqual(call.heard, 1)

    def test_flow_expires_and_a_check_renews_it(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        self.assertEqual(send(relay, ts, alice.media(), ALICE, 31.0), (None, []))
        self.assertEqual(len(send(relay, ts, alice.check(), ALICE, 32.0)[1]), 1)
        self.assertEqual(send(relay, ts, alice.media(), ALICE, 32.1)[0], "t1")

    def test_a_new_address_is_routed_by_its_check(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        name, replies = send(relay, ts, alice.check(), ("203.0.113.7", 61003), 5.0)
        self.assertEqual((name, len(replies)), ("t1", 1))

    def test_restart_forgets_and_the_next_check_rebuilds(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        relay.forget_everything()
        self.assertEqual(send(relay, ts, alice.media(), ALICE, 1.0), (None, []))
        send(relay, ts, alice.check(), ALICE, 5.0)
        self.assertEqual(send(relay, ts, alice.media(), ALICE, 5.1)[0], "t1")

    def test_unknown_transceiver_and_unknown_client(self):
        relay, ts, call, alice = setup()
        call.ufrag = "c1t9" + call.ufrag[4:]
        self.assertEqual(relay.from_client(alice.check(), ALICE, 0.0), [])
        self.assertEqual(relay.from_transceiver(inner.wrap(("198.51.100.99", 9), b"x"), "t1", 0.0), [])

    def test_truncated_or_garbled_stun_is_dropped_not_raised(self):
        relay, ts, call, alice = setup()
        check = alice.check()
        for junk in (check[:25], check[:20] + b"\x00\x06\x00\x40" + check[24:], check[:24] + b"\xff" + check[25:]):
            self.assertEqual(relay.from_client(junk, ALICE, 0.0), [])


class OnlyTheOwnerChecks(unittest.TestCase):
    def test_forged_check_is_forwarded_then_dropped_and_makes_no_flow(self):
        relay, ts, call, alice = setup()
        mallory = ("198.51.100.66", 40000)
        forged = Alice(type(call)(call.ufrag, "w" * 24, bytes(16), "mllr"), random.Random(9), ufrag="mllr")
        name, replies = send(relay, ts, forged.check(), mallory, 0.0)
        self.assertEqual((name, replies), ("t1", []))
        self.assertIn("check whose MESSAGE-INTEGRITY fails", ts["t1"].dropped)
        self.assertNotIn(mallory, relay.flows)
        self.assertEqual(send(relay, ts, forged.media(), mallory, 0.1), (None, []))

    def test_a_check_spoofing_alices_address_cannot_move_her_flow(self):
        # The strongest version: Mallory has a call of her own on t0, so t0 would accept her check from anywhere.
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        mallory = Alice(ts["t0"].answer("mllr"), random.Random(9), ufrag="mllr")
        name, _ = send(relay, ts, mallory.check(), ALICE, 1.0)
        self.assertEqual(name, "t1")  # it follows Alice's flow, and t1 drops a check for a ufrag that isn't its own
        self.assertIn("check for a ufrag that is not ours", ts["t1"].dropped)
        self.assertEqual(relay.flows[ALICE].transceiver, "t1")
        for i in range(50):
            send(relay, ts, alice.media(), ALICE, 1.0 + i / 50)
        self.assertEqual(call.heard, 50)

    def test_a_spoofed_check_cannot_block_a_new_address(self):
        relay, ts, call, alice = setup()
        new = ("203.0.113.7", 61003)
        relay.from_client(alice.check(), new, 0.0)  # Alice's check goes to t1; its answer is not back yet
        forged = Alice(type(call)("c1t0" + call.ufrag[4:], "w" * 24, bytes(16), "mllr"), random.Random(9), ufrag="mllr")
        relay.from_client(forged.check(), new, 0.01)  # a spoofed check for the same address, naming t0
        [reply] = ts["t1"].from_relay(inner.wrap(new, alice.check()))
        self.assertEqual(len(relay.from_transceiver(reply, "t1", 0.02)), 1)
        self.assertEqual(relay.flows[new].transceiver, "t1")

    def test_known_gap_an_address_with_no_flow_belongs_to_the_first_valid_check(self):
        # The limit the post states: after a restart, Alice's own address has no flow, and a spoofed check that is
        # valid on another transceiver, answered before Alice's next consent check, takes it. Alice's packets then
        # keep it alive. A flow table restored from a copy closes this window; a new address can't be protected.
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        relay.forget_everything()
        mallory = Alice(ts["t0"].answer("mllr"), random.Random(9), ufrag="mllr")
        self.assertEqual(send(relay, ts, mallory.check(), ALICE, 1.0)[0], "t0")
        self.assertEqual(relay.flows[ALICE].transceiver, "t0")
        self.assertEqual(send(relay, ts, alice.check(), ALICE, 5.0), ("t0", []))  # t0 drops Alice's own check
        for i in range(50):
            send(relay, ts, alice.media(), ALICE, 5.0 + i / 50)
        self.assertEqual(call.heard, 0)

    def test_sweep_forgets_unanswered_checks_and_idle_flows(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        forged = Alice(type(call)(call.ufrag, "w" * 24, bytes(16), "mllr"), random.Random(9), ufrag="mllr")
        for port in range(1000, 1100):
            relay.from_client(forged.check(), ("198.51.100.66", port), 0.0)
        self.assertEqual(len(relay.pending), 100)
        relay.sweep(6.0)
        self.assertEqual((len(relay.pending), len(relay.flows)), (0, 1))
        relay.sweep(31.0)
        self.assertEqual(len(relay.flows), 0)

    def test_another_call_on_the_same_transceiver_cannot_take_alices_address(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        mallory = Alice(ts["t1"].answer("mllr"), random.Random(9), ufrag="mllr")  # a valid call of her own on t1
        name, replies = send(relay, ts, mallory.check(), ALICE, 1.0)
        self.assertEqual((name, replies), ("t1", []))
        self.assertIn("check from an address another call uses", ts["t1"].dropped)
        for i in range(50):
            send(relay, ts, alice.media(), ALICE, 1.0 + i / 50)
        self.assertEqual(call.heard, 50)

    def test_media_with_a_bad_tag_is_dropped(self):
        relay, ts, call, alice = setup()
        send(relay, ts, alice.check(), ALICE, 0.0)
        packet = bytearray(alice.media())
        packet[20] ^= 1
        send(relay, ts, bytes(packet), ALICE, 0.1)
        self.assertEqual(call.heard, 0)
        self.assertIn("media tag does not verify", ts["t1"].dropped)


if __name__ == "__main__":
    unittest.main()
