"""Alice's side: connectivity checks signed with the server's password, and 20 ms media packets tagged with the key.

The numbers are the series': ufrag `alce`, SSRC 0x1F2E3D4C, payload type 111 (Opus), 80 B of audio per packet.
"""

import random
import struct
from dataclasses import dataclass

import stun
from transceiver import Call, media_tag

SSRC = 0x1F2E3D4C
# RFC 8445 section 7.1.1: a check carries the priority its candidate would have as peer-reflexive, type preference 110.
PRFLX_PRIORITY = (110 << 24) | (65535 << 8) | (256 - 1)


@dataclass
class Alice:
    call: Call  # what the SDP answer told her: the server's ufrag and password, and (via DTLS, here given) the key
    rng: random.Random
    ufrag: str = "alce"
    seq: int = 1000

    def check(self) -> bytes:
        tid = bytes(self.rng.randrange(256) for _ in range(12))
        username = f"{self.call.ufrag}:{self.ufrag}"
        return stun.binding_request(username, self.call.password, tid, priority=PRFLX_PRIORITY, tiebreaker=0x1A2B3C4D5E6F7081)

    def answer_ok(self, reply: bytes) -> bool:
        return stun.integrity_ok(reply, self.call.password)

    def media(self) -> bytes:
        self.seq += 1
        header = struct.pack("!BBHII", 0x80, 111, self.seq & 0xFFFF, self.seq * 960, SSRC)
        audio = bytes(self.rng.randrange(256) for _ in range(80))
        return header + audio + media_tag(self.call.key, header + audio)
