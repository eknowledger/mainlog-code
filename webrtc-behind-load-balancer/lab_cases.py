"""Writes lab-cases.json: what the post's in-browser labs must agree with, from this folder's own code.

The labs run in the reader's browser, in TypeScript, with their own random calls, so they can't replay these runs.
What they can do is pick the same server: for each address here, the five-tuple hash and the server it picks with
modulo N and jump consistent hashing for 1 to 10 servers, which the site's test suite compares with the labs' model.
Alice's two addresses come first, since the post and the labs tell her story with them.
"""

import json
import random
import sys

from balancers import PUBLIC, five_tuple_hash, jump, modulo

WIFI = ("192.0.2.10", 54321)
HOTSPOT = ("203.0.113.7", 61003)


def cases(n=40, seed=11):
    rng = random.Random(seed)
    addresses = [WIFI, HOTSPOT] + [
        (f"{rng.randrange(1, 224)}.{rng.randrange(256)}.{rng.randrange(256)}.{rng.randrange(1, 255)}",
         rng.randrange(1024, 65536)) for _ in range(n)
    ]
    out = []
    for ip, port in addresses:
        h = five_tuple_hash((ip, port), PUBLIC)
        out.append({
            "ip": ip,
            "port": port,
            "hash": f"{h:016x}",
            "modulo": [modulo(h, k) for k in range(1, 11)],
            "jump": [jump(h, k) for k in range(1, 11)],
        })
    return {"public": f"{PUBLIC[0]}:{PUBLIC[1]}", "servers": list(range(1, 11)), "addresses": out}


if __name__ == "__main__":
    json.dump(cases(), sys.stdout, indent=1)
    print()
