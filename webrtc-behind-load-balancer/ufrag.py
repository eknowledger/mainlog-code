"""A server ufrag that says which server it belongs to.

RFC 8839 allows 4 to 256 characters from A-Z, a-z, 0-9, "+" and "/" (no hyphens, no dots), and RFC 8445 asks for
at least 24 bits of randomness in it. Each character carries 6 bits, so 4 random characters is the minimum; this
layout spends 4 characters on the route and 6 on randomness (36 bits):

    c1 t1 x7KqP2
    |  |  `------ random, 6 characters
    |  `--------- transceiver, 2 characters
    `------------ cluster, 2 characters
"""

import random
import re

ICE_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
GRAMMAR = re.compile(r"[A-Za-z0-9+/]{4,256}")
ROUTE = 4
RANDOM = 6


def make(cluster: str, transceiver: str, rng: random.Random) -> str:
    """The ufrag a transceiver writes into its SDP answer."""
    assert len(cluster) == 2 and len(transceiver) == 2, (cluster, transceiver)
    tail = "".join(rng.choice(ICE_CHARS) for _ in range(RANDOM))
    ufrag = cluster + transceiver + tail
    assert valid(ufrag), ufrag
    return ufrag


def valid(ufrag: str) -> bool:
    return GRAMMAR.fullmatch(ufrag) is not None


def random_bits(ufrag: str) -> int:
    return 6 * (len(ufrag) - ROUTE)


def route(username: str) -> tuple[str, str] | None:
    """Cluster and transceiver from a check's USERNAME, "server ufrag:client ufrag". No key needed, nothing checked."""
    server_ufrag = username.split(":", 1)[0]
    if len(server_ufrag) < ROUTE + 4 or not valid(server_ufrag):
        return None
    return server_ufrag[0:2], server_ufrag[2:4]
