"""The two ordinary ways to spread UDP over servers, for comparison with the relay: hash the addresses, modulo N or with
jump consistent hashing (Lamping and Veach, 2014, https://arxiv.org/abs/1406.2294). Both pick a server from the
packet's addresses alone, which is all a load balancer that knows nothing about WebRTC can do.
"""

import hashlib
from dataclasses import dataclass

import inner

Addr = tuple[str, int]
PUBLIC = ("198.51.100.20", 3478)


def five_tuple_hash(src: Addr, dst: Addr = PUBLIC) -> int:
    key = f"{src[0]}:{src[1]}>{dst[0]}:{dst[1]}/udp".encode()
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big")


def modulo(h: int, n: int) -> int:
    return h % n


def jump(h: int, n: int) -> int:
    """Jump consistent hash: when n grows by one, only about 1/(n+1) of the keys move."""
    b, j = -1, 0
    while j < n:
        b = j
        h = (h * 2862933555777941757 + 1) & 0xFFFFFFFFFFFFFFFF
        j = int((b + 1) * (2**31) / ((h >> 33) + 1))
    return b


@dataclass
class HashBalancer:
    """Forwards each packet to transceivers[pick(hash(addresses), N)], keeping the client's address (as a cloud
    network load balancer that preserves the source does)."""

    names: list[str]
    addresses: dict[str, Addr]
    pick: object = modulo

    def choose(self, src: Addr) -> str:
        return self.names[self.pick(five_tuple_hash(src), len(self.names))]

    def from_client(self, data: bytes, src: Addr, now: float) -> list[tuple[Addr, bytes]]:
        return [(self.addresses[self.choose(src)], inner.wrap(src, data))]

    def from_transceiver(self, data: bytes, sender: str, now: float) -> list[tuple[Addr, bytes]]:
        return [inner.unwrap(data)]
