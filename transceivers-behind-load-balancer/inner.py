"""The 6 bytes the relay and a transceiver put in front of each packet between them: the client's IPv4 address and port.

This is the "custom coordination between relay and transceiver" any design like this needs. Without it the
transceiver would see every packet as coming from the relay, answer checks with the relay's address, and could not
tell one client from another by address. A real deployment would also carry IPv6; this demo needs only IPv4.
"""

import ipaddress
import struct

Addr = tuple[str, int]
SIZE = 6


def wrap(addr: Addr, data: bytes) -> bytes:
    ip, port = addr
    return struct.pack("!IH", int(ipaddress.IPv4Address(ip)), port) + data


def unwrap(data: bytes) -> tuple[Addr, bytes]:
    ip, port = struct.unpack_from("!IH", data)
    return (str(ipaddress.IPv4Address(ip)), port), data[SIZE:]
