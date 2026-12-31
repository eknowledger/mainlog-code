"""SO_REUSEPORT on one UDP port, measured on real sockets: how the kernel spreads flows over the sockets sharing it.

    python3 reuseport.py                       # 8 sockets, 2,000 client flows, 5 packets each
    python3 reuseport.py --sockets 4 --flows 500
    python3 reuseport.py --runs 11              # the range over 11 runs, as the post quotes
    docker run --rm -v "$PWD":/w -w /w python:3.12-slim python reuseport.py   # Linux, from a Mac

Each "worker" is a socket bound to the same 127.0.0.1 port with SO_REUSEPORT; each flow is a client socket with its
own source port. The script reports how many flows each socket got, whether every packet of a flow reached the same
socket, and what share of flows land on a different socket after one more socket joins and after one leaves. Linux
spreads flows by a hash of the addresses; other systems may not spread them at all, and the script says what it saw.
"""

import argparse
import platform
import selectors
import socket
import statistics


def workers(port, n):
    socks = []
    for _ in range(n):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        s.bind(("127.0.0.1", port))
        s.setblocking(False)
        socks.append(s)
    return socks


def deliver(socks, clients, port, packets):
    """Send `packets` datagrams from every client; return {client index: set of worker indexes that received it}.
    Reads as it goes, so no socket's receive buffer overflows."""
    sel = selectors.DefaultSelector()
    for i, s in enumerate(socks):
        sel.register(s, selectors.EVENT_READ, i)
    got, received = {}, 0

    def drain(timeout):
        nonlocal received
        for key, _ in sel.select(timeout):
            while True:
                try:
                    data = key.fileobj.recv(64)
                except BlockingIOError:
                    break
                got.setdefault(int(data.split(b":")[0]), set()).add(key.data)
                received += 1

    expected = len(clients) * packets
    for i, c in enumerate(clients):
        for k in range(packets):
            c.sendto(f"{i}:{k}".encode(), ("127.0.0.1", port))
        drain(0)
    while received < expected:
        before = received
        drain(0.5)
        if received == before:
            break
    sel.close()
    return got, received, expected


def placement(got):
    return {flow: next(iter(ws)) for flow, ws in got.items() if len(ws) == 1}


def run(args):
    """One measurement on fresh sockets. Prints it and returns its numbers."""
    # The sockets bind before the clients do, so no client can take the port first.
    first = workers(0, 1)[0]
    port = first.getsockname()[1]
    socks = [first] + workers(port, args.sockets - 1)

    clients = []
    for _ in range(args.flows):
        c = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        c.bind(("127.0.0.1", 0))
        clients.append(c)

    print(f"{platform.system()}: {args.sockets} sockets on port {port} with SO_REUSEPORT,"
          f" {args.flows:,} flows x {args.packets} packets")
    got, received, expected = deliver(socks, clients, port, args.packets)
    before = placement(got)
    per_socket = [sum(1 for w in before.values() if w == i) for i in range(len(socks))]
    split = sum(1 for ws in got.values() if len(ws) > 1)
    print(f"  received {received:,} of {expected:,} packets")
    print(f"  flows per socket: {' '.join(str(n) for n in per_socket)}"
          f"  (mean {statistics.mean(per_socket):.0f}, min {min(per_socket)}, max {max(per_socket)})")
    print(f"  flows whose packets reached more than one socket: {split}")

    socks += workers(port, 1)
    got, _, _ = deliver(socks, clients, port, args.packets)
    after = placement(got)
    joined = sum(1 for f, w in before.items() if f in after and after[f] != w) / len(before)
    print(f"  one more socket joins ({len(socks)}): {joined:.1%} of flows now reach a different socket,"
          f" {sum(1 for w in after.values() if w == len(socks) - 1)} reach the new one")

    gone = socks.pop(0)
    gone.close()
    got, _, _ = deliver(socks, clients, port, args.packets)
    later = {f: w + 1 for f, w in placement(got).items()}  # indexes shifted by the pop
    left = sum(1 for f, w in after.items() if f in later and later[f] != w) / len(after)
    print(f"  one socket leaves ({len(socks)}): {left:.1%} of flows now reach a different socket")
    for s in socks + clients:
        s.close()
    return per_socket, split, joined, left


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sockets", type=int, default=8)
    ap.add_argument("--flows", type=int, default=2000)
    ap.add_argument("--packets", type=int, default=5)
    ap.add_argument("--runs", type=int, default=1, help="repeat on fresh sockets and print the range over the runs")
    args = ap.parse_args()
    results = [run(args) for _ in range(args.runs)]
    if args.runs > 1:
        counts = [n for per, *_ in results for n in per]
        print(f"over {args.runs} runs: {min(counts)} to {max(counts)} flows per socket,"
              f" {sum(split for _, split, _, _ in results)} split flows,"
              f" {min(r[2] for r in results):.1%} to {max(r[2] for r in results):.1%} moved on a join,"
              f" {min(r[3] for r in results):.1%} to {max(r[3] for r in results):.1%} on a leave")


if __name__ == "__main__":
    main()
