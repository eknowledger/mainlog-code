"""A transceiver: the server that owns calls. It holds each call's ICE password and media key, and nothing else does.

A toy of post 4's server (ICE-lite, so it answers checks and never sends its own): it answers a check only if the
USERNAME names one of its own calls and MESSAGE-INTEGRITY verifies with that call's password, and it accepts media only
from an address a valid check came from. The media is RTP with an HMAC tag in place of real SRTP, which is enough to
show who can verify a packet; post 4 did the real thing.

No I/O, like relay.py: packets in, packets out, each with the client's address in front (inner.py).
"""

import hashlib
import hmac
import random
from dataclasses import dataclass, field

import inner
import stun
import ufrag
from relay import kind

Addr = tuple[str, int]
TAG = 10


@dataclass
class Call:
    ufrag: str
    password: str
    key: bytes
    client_ufrag: str
    addresses: set[Addr] = field(default_factory=set)
    heard: int = 0


def media_tag(key: bytes, packet: bytes) -> bytes:
    return hmac.new(key, packet, hashlib.sha1).digest()[:TAG]


@dataclass
class Transceiver:
    name: str
    cluster: str
    rng: random.Random
    calls: dict[str, Call] = field(default_factory=dict)
    by_address: dict[Addr, Call] = field(default_factory=dict)
    dropped: dict[str, int] = field(default_factory=dict)

    def answer(self, client_ufrag: str) -> Call:
        """Signalling: make a call and the credentials its SDP answer carries. The ufrag names this transceiver."""
        password = "".join(self.rng.choice(ufrag.ICE_CHARS) for _ in range(24))
        key = bytes(self.rng.randrange(256) for _ in range(16))
        call = Call(ufrag.make(self.cluster, self.name, self.rng), password, key, client_ufrag)
        self.calls[call.ufrag] = call
        return call

    def from_relay(self, data: bytes) -> list[bytes]:
        src, packet = inner.unwrap(data)
        what = kind(packet[0]) if packet else "other"
        if what == "STUN":
            return self._check(src, packet)
        call = self.by_address.get(src)
        if call is None:
            return self._drop(f"{what} from an address no check came from")
        if what == "RTP/RTCP":
            if not hmac.compare_digest(media_tag(call.key, packet[:-TAG]), packet[-TAG:]):
                return self._drop("media tag does not verify")
            call.heard += 1
        return []

    def _check(self, src: Addr, packet: bytes) -> list[bytes]:
        mine, _, theirs = (stun.username_of(packet) or "").partition(":")
        call = self.calls.get(mine)
        if call is None:
            return self._drop("check for a ufrag that is not ours")
        if not stun.integrity_ok(packet, call.password):
            return self._drop("check whose MESSAGE-INTEGRITY fails")
        if theirs != call.client_ufrag:
            return self._drop("check from a client ufrag that is not the call's")
        # One address, one call: a valid check for another call can't take over an address a live call uses.
        if self.by_address.get(src, call) is not call:
            return self._drop("check from an address another call uses")
        call.addresses.add(src)
        self.by_address[src] = call
        reply = stun.binding_success(packet[8:20], src, call.password)
        return [inner.wrap(src, reply)]

    def _drop(self, why: str) -> list[bytes]:
        self.dropped[why] = self.dropped.get(why, 0) + 1
        return []
