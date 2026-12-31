# Transceivers behind a load balancer

From the post [Transceivers behind a load balancer](https://mainlog.dev/posts/transceivers-behind-load-balancer/), the seventh in the
series *Real-time voice, from the packet up*.

A relay on one public UDP port in front of three WebRTC servers ("transceivers"), routing every packet to the server
that owns its call by reading the ICE username fragment the server chose, and holding no keys. Next to it, the
ordinary alternative, a load balancer that hashes the addresses, so the two can be compared on the same calls.

| File | What it does |
|---|---|
| `stun.py` | The STUN a connectivity check needs: USERNAME, PRIORITY, ICE-CONTROLLING, MESSAGE-INTEGRITY, FINGERPRINT. Checked against RFC 5769's sample request |
| `ufrag.py` | A server ufrag that names its cluster and transceiver in 4 characters and keeps 36 random bits, inside RFC 8839's grammar |
| `relay.py` | The relay: the first byte of every packet (RFC 7983), the USERNAME of every check, a table from client address to transceiver |
| `inner.py` | The 6 bytes in front of each packet between relay and transceiver: the client's address |
| `transceiver.py` | The owner of calls: answers a check only if it is for its ufrag and MESSAGE-INTEGRITY verifies, accepts media only from a checked address |
| `client.py` | Alice: checks signed with the server's password, 20 ms media packets |
| `balancers.py` | A load balancer that hashes the addresses, modulo N or with jump consistent hashing |
| `demo.py` | Seven scenarios in a simulated network with a fixed seed: the first packet, one call, the check byte by byte, forged and spoofed checks, a move from Wi-Fi to mobile, a relay restart, and three relays behind an ordinary load balancer when one dies. `demo-output.txt` is its output |
| `fleet.py` | 10,000 calls on 3 and on 10 transceivers: how often each way of spreading packets reaches the owner. `fleet-output.txt` is its output |
| `serve.py` | The same relay and transceivers on real UDP sockets on this machine |
| `reuseport.py` | SO_REUSEPORT measured on real sockets: how the kernel spreads flows over sockets sharing one port. `reuseport-linux.txt` is 11 runs with `--runs 11` and their range; `reuseport-macos.txt` is one run |
| `tests/` | The rules the post states, as unit tests |

## Run it

Standard library only, Python 3.12 or later.

```sh
cd mainlog-code/transceivers-behind-load-balancer
python3 demo.py                 # every scenario; or one: first, call, forged, move, restart, bytes, fleet
python3 fleet.py                # the comparison over 10,000 calls
python3 serve.py                # the relay on real sockets
python3 -m unittest discover -s tests -t .
docker run --rm -v "$PWD":/w -w /w python:3.12-slim python reuseport.py   # SO_REUSEPORT on Linux, from a Mac
```

## What is real and what is simulated

The packets are real: the checks are byte-exact STUN that verifies against RFC 5769's test vector, and the relay and
transceiver code is the same in the simulation and on real sockets. The network in `demo.py` and `fleet.py` is
simulated, so the output is reproducible, and so is the clock, so waiting for the next consent check takes no time.
The media is RTP with an HMAC tag standing in for SRTP, and the key is handed over at signalling instead of by a DTLS
handshake: post 4 of the series did those for real, and the relay never looks at either. The addresses are
from the documentation ranges (RFC 5737).
