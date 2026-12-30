"""How often each way of spreading packets sends a call's packets to the server that owns it, over many calls.

    python3 fleet.py             # 10,000 calls, 3 and 10 transceivers
    python3 fleet.py --calls 1000

For each call a random client address (seeded) and a random owner (whichever server signalling picked). Then three
questions, for a balancer hashing the addresses (modulo N, and jump consistent hashing) and for the relay:
  1. Does the first check land on the owner?
  2. After the client moves to a new address, does its first check land on the owner?
  3. One transceiver is added: what share of the calls that were landing correctly now land somewhere else?
The relay's answers come from running relay.Relay on each call's real check, not from assuming them.
"""

import argparse
import random

from balancers import five_tuple_hash, jump, modulo
from relay import Relay
from transceiver import Transceiver
from client import Alice


def addr(rng):
    return (f"203.0.113.{rng.randrange(1, 255)}", rng.randrange(1024, 65536))


def relay_rows(n, calls, rng):
    """Run the relay itself on each call's real check, from the first address, from a second one, and once more after
    a transceiver is added to the relay's table."""
    names = [f"t{i}" for i in range(n)]
    inside = {name: ("10.0.1.1", 4000 + i) for i, name in enumerate(names)}
    ts = {name: Transceiver(name, "c1", rng) for name in names}
    relay = Relay("c1", inside)
    checks = []
    first = moved = 0
    for _ in range(calls):
        owner = rng.choice(names)
        alice = Alice(ts[owner].answer("alce"), rng)
        check = alice.check()
        [(dst, _)] = relay.from_client(check, addr(rng), 0.0)
        first += dst == inside[owner]
        [(dst, _)] = relay.from_client(check, addr(rng), 0.0)
        moved += dst == inside[owner]
        checks.append((owner, check))
    inside[f"t{n}"] = ("10.0.1.1", 4000 + n)
    changed = 0
    for owner, check in checks:
        [(dst, _)] = relay.from_client(check, addr(rng), 0.0)
        changed += dst != inside[owner]
    return first / calls, moved / calls, changed / calls


def run(n, calls, seed=1):
    rng = random.Random(seed)
    rows = {}
    for name, pick in (("hash, modulo N", modulo), ("hash, jump consistent", jump)):
        first = moved = changed = landing = 0
        for _ in range(calls):
            owner = rng.randrange(n)
            a, b = addr(rng), addr(rng)
            ha = five_tuple_hash(a)
            if pick(ha, n) == owner:
                first += 1
                landing += 1
                changed += pick(ha, n + 1) != owner
            moved += pick(five_tuple_hash(b), n) == owner
        rows[name] = (first / calls, moved / calls, changed / max(landing, 1))
    rows["relay, reads the ufrag"] = relay_rows(n, calls, rng)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calls", type=int, default=10_000)
    args = ap.parse_args()
    print(f"{args.calls:,} calls, each owned by one transceiver chosen at signalling\n")
    print(f"  {'':<24} {'first check':>12} {'after a move':>13} {'moved by +1 server':>19}")
    for n in (3, 10):
        print(f"  {n} transceivers")
        for name, (first, moved, changed) in run(n, args.calls).items():
            print(f"    {name:<22} {first:>11.1%} {moved:>13.1%} {changed:>19.1%}")
    print("\n  first check, after a move: the share that reaches the owner. moved by +1 server: of the calls that were")
    print("  reaching their owner, the share sent somewhere else once one transceiver is added.")


if __name__ == "__main__":
    main()
