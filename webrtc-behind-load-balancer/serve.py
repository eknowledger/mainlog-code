"""The same relay and transceivers on real UDP sockets on this machine: one public port, three transceivers behind it.

    python3 serve.py

Alice's call is set up on t1. She sends a check and a second of media from one socket, then "moves": a new socket, so
a new source port, sends a check and another second of media. The relay never holds a key; the script prints what each
side counted. The addresses are 127.0.0.1 with ports the system picks, so only the counts are compared in CI.
"""

import asyncio
import random

from client import Alice
from relay import Relay
from transceiver import Transceiver

PACKETS = 50


class Endpoint(asyncio.DatagramProtocol):
    def __init__(self, on_packet):
        self.on_packet, self.transport = on_packet, None

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        self.on_packet(data, addr)


async def main():
    loop = asyncio.get_running_loop()
    rng = random.Random(7)
    names = ["t0", "t1", "t2"]
    ts = {n: Transceiver(n, "c1", rng) for n in names}

    # The relay's two sockets: the public port, and one inside socket it uses to reach the transceivers.
    public, _ = await loop.create_datagram_endpoint(lambda: Endpoint(None), local_addr=("127.0.0.1", 0))
    inside, _ = await loop.create_datagram_endpoint(lambda: Endpoint(None), local_addr=("127.0.0.1", 0))
    t_socks = {}
    for n in names:
        tr, _ = await loop.create_datagram_endpoint(lambda: Endpoint(None), local_addr=("127.0.0.1", 0))
        t_socks[n] = tr
    relay = Relay("c1", {n: t_socks[n].get_extra_info("sockname") for n in names})

    def to_public(data, src):
        for dst, out in relay.from_client(data, src, loop.time()):
            inside.sendto(out, dst)

    def to_inside(data, src):
        sender = next(n for n in names if t_socks[n].get_extra_info("sockname") == src)
        for dst, out in relay.from_transceiver(data, sender, loop.time()):
            public.sendto(out, dst)

    public.get_protocol().on_packet = to_public
    inside.get_protocol().on_packet = to_inside
    received = dict.fromkeys(names, 0)

    def at_transceiver(n, data, src):
        received[n] += 1
        for reply in ts[n].from_relay(data):
            t_socks[n].sendto(reply, src)

    for n in names:
        t_socks[n].get_protocol().on_packet = lambda data, src, n=n: at_transceiver(n, data, src)

    call = ts["t1"].answer("alce")
    alice = Alice(call, rng)
    relay_addr = public.get_extra_info("sockname")
    answers = []
    for leg in ("first socket", "second socket"):
        sock, _ = await loop.create_datagram_endpoint(lambda: Endpoint(lambda d, a: answers.append(alice.answer_ok(d))), local_addr=("127.0.0.1", 0))
        sock.sendto(alice.check(), relay_addr)
        await asyncio.sleep(0.05)
        for _ in range(PACKETS):
            sock.sendto(alice.media(), relay_addr)
        await asyncio.sleep(0.2)
        print(f"{leg}: answers verified {sum(answers)}, t1 heard {call.heard} media packets so far")
        sock.close()
    print(f"relay: {len(relay.flows)} flows, both to {sorted({f.transceiver for f in relay.flows.values()})}, no key")
    print("packets received: " + ", ".join(f"{n} {received[n]}" for n in names))
    for tr in [public, inside, *t_socks.values()]:
        tr.close()


if __name__ == "__main__":
    asyncio.run(main())
