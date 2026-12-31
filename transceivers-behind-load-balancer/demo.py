"""Alice's call behind one public port, scenario by scenario, in a simulated network with a fixed seed.

    python3 demo.py            # every scenario
    python3 demo.py restart    # one: first, call, forged, move, restart, bytes, fleet

Each scenario sends real packets (stun.py, client.py) through the real relay and transceiver code. Only the network is
simulated, so the output is the same on every machine, and the clock is simulated, so a restart that waits for the
next consent check (4 to 6 s, RFC 7675) takes no time to run. serve.py runs the same relay on real sockets.
"""

import random
import statistics
import sys

import stun
import inner
from balancers import HashBalancer, five_tuple_hash, jump
from client import Alice
from relay import Relay, kind
from transceiver import Transceiver

PUBLIC = ("198.51.100.20", 3478)
WIFI = ("192.0.2.10", 54321)
MOBILE = ("203.0.113.7", 61003)
MALLORY = ("198.51.100.66", 40000)
INSIDE = {"t0": ("10.0.1.10", 4000), "t1": ("10.0.1.11", 4000), "t2": ("10.0.1.12", 4000)}
NAMES = {WIFI: "Alice (Wi-Fi)", MOBILE: "Alice (mobile)", MALLORY: "Mallory"}
PACKETS_PER_SECOND = 50


def fmt(addr):
    return f"{addr[0]}:{addr[1]}"


class Net:
    """The front (relay or hash balancer) and the transceivers behind it, delivering packets instantly."""

    def __init__(self, front, transceivers):
        self.front, self.by_address = front, {INSIDE[t.name]: t for t in transceivers}

    def send(self, src, data, now):
        """Returns (the transceiver the front chose, or None; the replies that reach the sender)."""
        chosen, replies = None, []
        for dst, packet in self.front.from_client(data, src, now):
            t = self.by_address[dst]
            chosen = t.name
            for back in t.from_relay(packet):
                for to, out in self.front.from_transceiver(back, t.name, now):
                    if to == src:
                        replies.append(out)
        return chosen, replies


def fleet(seed=7):
    rng = random.Random(seed)
    ts = [Transceiver(name, "c1", rng) for name in INSIDE]
    return rng, {t.name: t for t in ts}


def new_dropped(before, after):
    return [k for k in after if after[k] > before.get(k, 0)]


def first():
    print("== 1. The first packet: three copies of the server behind one public address")
    for front_name in ("hash", "relay"):
        rng, ts = fleet()
        call = ts["t1"].answer("alce")
        alice = Alice(call, rng)
        if front_name == "hash":
            front = HashBalancer(list(INSIDE), INSIDE)
            print(f"signalling: t1 answers Alice's offer with ufrag {call.ufrag}, candidate {fmt(PUBLIC)}")
            print("behind a load balancer that hashes the addresses")
        else:
            front = Relay("c1", INSIDE)
            print("behind the relay")
        net = Net(front, ts.values())
        for attempt in range(1, 4):
            before = {n: dict(t.dropped) for n, t in ts.items()}
            chosen, replies = net.send(WIFI, alice.check(), now=0.0)
            how = f"hash mod 3 = {five_tuple_hash(WIFI) % 3}" if front_name == "hash" else f"reads {call.ufrag[:2]} {call.ufrag[2:4]}"
            line = f"  check {attempt} from {fmt(WIFI)} -> {chosen} ({how})"
            if replies:
                ok = alice.answer_ok(replies[0])
                mapped = stun.xor_mapped(replies[0])
                print(f"{line} -> answered, XOR-MAPPED-ADDRESS {fmt(mapped)}, integrity {'verifies' if ok else 'FAILS'}")
                break
            why = new_dropped(before[chosen], ts[chosen].dropped)
            print(f"{line} -> no answer: {chosen} dropped it ({why[0]})")
    print()


def call_through_relay():
    print("== 2. One call through the relay: what it reads of each packet")
    rng, ts = fleet()
    call = ts["t1"].answer("alce")
    alice = Alice(call, rng)
    relay = Relay("c1", INSIDE)
    net = Net(relay, ts.values())
    _, replies = net.send(WIFI, alice.check(), 0.0)
    assert replies and alice.answer_ok(replies[0])
    dtls_hello = bytes([22, 0xFE, 0xFD]) + bytes(rng.randrange(256) for _ in range(120))  # a DTLS 1.2 record, opaque here
    rows = [("check", alice.check()), ("DTLS record", dtls_hello)] + [("RTP", alice.media()) for _ in range(PACKETS_PER_SECOND)]
    seen = {}
    for name, packet in rows:
        chosen, _ = net.send(WIFI, packet, 0.02)
        seen.setdefault(name, [kind(packet[0]), packet[0], 0, chosen])[2] += 1
    for name, (k, b, n, where) in seen.items():
        reads = "new address: reads byte 0, then the USERNAME" if k == "STUN" else "known address: reads no byte, goes by the flow"
        print(f"  {name:<12} first byte {b:>3} = {k:<9} x{n:<3} -> {where}   {reads}")
    print(f"  t1 verified and heard {call.heard} media packets; the relay holds {len(relay.flows)} flow and no key")
    print()


def forged():
    print("== 4. What the relay cannot check")
    rng, ts = fleet()
    call = ts["t1"].answer("alce")
    alice = Alice(call, rng)
    relay = Relay("c1", INSIDE)
    net = Net(relay, ts.values())
    net.send(WIFI, alice.check(), 0.0)
    guess = "a+guessed+password+24ch"
    fake = Alice(type(call)(call.ufrag, guess, bytes(16), "mllr"), random.Random(99), ufrag="mllr")
    chosen, replies = net.send(MALLORY, fake.check(), 0.0)
    print(f"  Mallory {fmt(MALLORY)} sends a check for {call.ufrag} with a guessed password")
    print(f"    relay forwards it to {chosen}: it can read the ufrag but not check the HMAC")
    print(f"    t1: {list(ts['t1'].dropped)[-1]}; replies to Mallory: {len(replies)}; relay flow for Mallory: {MALLORY in relay.flows}")
    chosen, _ = net.send(MALLORY, fake.media(), 0.02)
    print(f"  Mallory sends media: relay drops it ({list(relay.dropped)[-1]})")
    mallory = Alice(ts["t0"].answer("mllr"), random.Random(98), ufrag="mllr")
    chosen, _ = net.send(WIFI, mallory.check(), 1.0)
    heard = call.heard
    for i in range(5 * PACKETS_PER_SECOND):
        net.send(WIFI, alice.media(), 1.0 + i / PACKETS_PER_SECOND)
    print(f"  Mallory has a call of her own on t0, ufrag {mallory.call.ufrag}, and a check that t0 would accept")
    print(f"    she sends it spoofing Alice's address {fmt(WIFI)}: the relay sends it where Alice's flow goes, {chosen},"
          f" and {chosen} drops it ({list(ts[chosen].dropped)[-1]})")
    print(f"    Alice's flow still goes to {relay.flows[WIFI].transceiver}; next 5 s: t1 heard {call.heard - heard} of 250")
    unknown = Alice(type(call)("c1t9" + call.ufrag[4:], "x" * 24, bytes(16), "mllr"), random.Random(5), ufrag="mllr")
    chosen, _ = net.send(MALLORY, unknown.check(), 7.0)
    print(f"  a check naming c1t9: relay drops it ({list(relay.dropped)[-1]}), forwarded to {chosen or 'nobody'}")
    print()


def move():
    print("== 5. Alice moves from Wi-Fi to mobile")
    for front_name in ("hash", "relay"):
        rng, ts = fleet()
        call = ts["t1"].answer("alce")
        alice = Alice(call, rng)
        front = HashBalancer(list(INSIDE), INSIDE) if front_name == "hash" else Relay("c1", INSIDE)
        net = Net(front, ts.values())
        print(f"  {'behind the hash balancer' if front_name == 'hash' else 'behind the relay'}")
        for where, t0 in ((WIFI, 0.0), (MOBILE, 5.0)):
            chosen, replies = net.send(where, alice.check(), t0)
            heard = call.heard
            for i in range(5 * PACKETS_PER_SECOND):
                net.send(where, alice.media(), t0 + i / PACKETS_PER_SECOND)
            answer = f"answered by {chosen}" if replies else f"{chosen} drops it, no answer"
            print(f"    {NAMES[where]:<15} {fmt(where):<20} check -> {answer}; next 5 s: t1 heard {call.heard - heard} of 250")
    print()


def one_restart(rng, cached):
    """Alice sends 50 packets a second and a consent check every 4 to 6 s (RFC 7675). The relay restarts at a random
    moment; `cached` restores its flow table from a copy kept outside it, as OpenAI's Redis cache does. Returns the
    packets t1 did not hear between the restart and the next check."""
    _, ts = fleet()
    call = ts["t1"].answer("alce")
    alice = Alice(call, random.Random(rng.random()))
    relay = Relay("c1", INSIDE)
    net = Net(relay, ts.values())
    net.send(WIFI, alice.check(), 0.0)
    next_check, restart_at = rng.uniform(4.0, 6.0), rng.uniform(10.0, 20.0)
    sent = heard = None
    for i in range(1, 30 * PACKETS_PER_SECOND):
        t = i / PACKETS_PER_SECOND
        if sent is None and t >= restart_at:
            saved = dict(relay.flows)
            relay.forget_everything()
            if cached:
                relay.flows.update(saved)
            sent, heard = 0, call.heard
        if t >= next_check:
            net.send(WIFI, alice.check(), t)
            next_check = t + rng.uniform(4.0, 6.0)
            if sent is not None:
                return sent - (call.heard - heard)
        net.send(WIFI, alice.media(), t)
        if sent is not None:
            sent += 1
    raise AssertionError("no check after the restart")


def restart(trials=1000):
    print("== 6. The relay restarts in the middle of the call")
    print(f"  {trials} restarts at a random moment, consent checks every 4 to 6 s, {PACKETS_PER_SECOND} packets/s")
    for cached in (False, True):
        rng = random.Random(11)
        lost = [one_restart(rng, cached) for _ in range(trials)]
        label = "flow table restored from a cache" if cached else "flow table lost"
        print(f"  {label:<33} dropped until the next check: mean {statistics.mean(lost):.0f}"
              f" ({statistics.mean(lost) / PACKETS_PER_SECOND:.1f} s), median {statistics.median(lost):.0f},"
              f" max {max(lost)} ({max(lost) / PACKETS_PER_SECOND:.1f} s)")
    print()


class RelayFleet:
    """Several relays behind a load balancer that picks one by hashing the addresses (jump consistent hashing). Any
    relay can route any check, so the balancer needs to know nothing about calls. `shared` gives them one flow table
    that answers instantly, the best case for a table kept outside the relays.

    The way back is simplified: a real transceiver replies to the relay that forwarded the packet, and that relay sends
    from the shared public address. Here the reply is handed to the relay the client hashes to, the same one."""

    def __init__(self, n, shared=False):
        self.shared, self.relays = shared, []
        for _ in range(n):
            self.add()

    def add(self):
        relay = Relay("c1", INSIDE)
        if self.shared and self.relays:
            relay.flows, relay.pending = self.relays[0].flows, self.relays[0].pending
        self.relays.append(relay)

    def remove_last(self):
        self.relays.pop()

    def pick(self, addr):
        return self.relays[jump(five_tuple_hash(addr), len(self.relays))]

    def from_client(self, data, src, now):
        return self.pick(src).from_client(data, src, now)

    def from_transceiver(self, data, sender, now):
        return self.pick(inner.unwrap(data)[0]).from_transceiver(data, sender, now)


def relay_fleet(calls=100):
    print("== 7. Three relays behind an ordinary load balancer, then one dies")
    print(f"  {calls} calls on t0 to t2, {PACKETS_PER_SECOND} packets/s each, consent checks every 4 to 6 s;"
          " relay r2 dies at 10 s")
    for shared in (False, True):
        rng, ts = fleet()
        front = RelayFleet(3, shared)
        net = Net(front, ts.values())
        callers = []
        for _ in range(calls):
            owner = rng.choice(list(INSIDE))
            alice = Alice(ts[owner].answer("alce"), random.Random(rng.random()))
            addr = (f"203.0.113.{rng.randrange(1, 255)}", rng.randrange(1024, 65536))
            chosen, replies = net.send(addr, alice.check(), 0.0)
            callers.append([alice, addr, owner, rng.uniform(4.0, 6.0), chosen == owner and len(replies) == 1])
        reached = sum(c[4] for c in callers)
        before = {id(c[0]): front.pick(c[1]) for c in callers}
        lost = {id(c[0]): 0 for c in callers}
        for i in range(1, 17 * PACKETS_PER_SECOND):  # every call has checked again by 16 s
            t = i / PACKETS_PER_SECOND
            if i == 10 * PACKETS_PER_SECOND:
                front.remove_last()
            for c in callers:
                alice, addr, owner, next_check, _ = c
                if t >= next_check:
                    net.send(addr, alice.check(), t)
                    c[3] = t + rng.uniform(4.0, 6.0)
                heard = alice.call.heard
                net.send(addr, alice.media(), t)
                if t >= 10.0 and alice.call.heard == heard:
                    lost[id(alice)] += 1
        moved = [c for c in callers if all(before[id(c[0])] is not r for r in front.relays)]  # by identity
        per = [lost[id(c[0])] for c in moved]
        label = "one flow table shared by the relays" if shared else "each relay with its own flow table"
        print(f"  {label}")
        print(f"    first checks that reached their owner, through whichever relay: {reached} of {calls}")
        print(f"    calls that were on r2, moved to the other relays: {len(moved)} of {calls};"
              f" packets each lost until its next check: mean {statistics.mean(per):.0f}, max {max(per)}")
        others = sum(v for k, v in lost.items() if k not in {id(c[0]) for c in moved})
        print(f"    packets lost by the calls that stayed: {others}")
    print()


def show_bytes():
    print("== 3. The check, byte by byte (what the relay reads is marked >)")
    rng, ts = fleet()
    call = ts["t1"].answer("alce")
    check = Alice(call, rng).check()
    print(f"  {len(check)} B check, USERNAME {stun.username_of(check)}")
    for at, kind_, value in [(0, None, check[:20])] + stun.attributes(check):
        if kind_ is None:
            print(f"  > {at:>3}  header       {check[0:2].hex(' ')} | {check[2:4].hex(' ')} | {check[4:8].hex(' ')} | {check[8:20].hex(' ')}")
            continue
        name = stun.NAMES.get(kind_, hex(kind_))
        raw = check[at : at + 4 + len(value) + (-len(value)) % 4]
        mark = ">" if kind_ == stun.USERNAME else " "
        print(f"  {mark} {at:>3}  {name:<18} {raw.hex(' ')}")
    print(f"  hex for a STUN decoder: {check.hex()}")
    print(f"  t1's ice-pwd for this call, which only t1 and Alice know: {call.password}")
    print()


SCENARIOS = {
    "first": first,
    "call": call_through_relay,
    "bytes": show_bytes,
    "forged": forged,
    "move": move,
    "restart": restart,
    "fleet": relay_fleet,
}

if __name__ == "__main__":
    for name in sys.argv[1:] or SCENARIOS:
        SCENARIOS[name]()
