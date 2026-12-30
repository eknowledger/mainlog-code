"""STUN, as much of it as an ICE connectivity check needs (RFC 8489, RFC 8445 section 7).

A check is a Binding request carrying USERNAME ("their ufrag:my ufrag"), PRIORITY, ICE-CONTROLLING,
MESSAGE-INTEGRITY (an HMAC-SHA1 keyed with the receiver's ICE password) and FINGERPRINT. Standard library only.
"""

import hashlib
import hmac
import ipaddress
import struct
import zlib

MAGIC = 0x2112A442
BINDING_REQUEST = 0x0001
BINDING_SUCCESS = 0x0101

USERNAME = 0x0006
MESSAGE_INTEGRITY = 0x0008
XOR_MAPPED_ADDRESS = 0x0020
PRIORITY = 0x0024
ICE_CONTROLLING = 0x802A
FINGERPRINT = 0x8028

NAMES = {
    USERNAME: "USERNAME",
    MESSAGE_INTEGRITY: "MESSAGE-INTEGRITY",
    XOR_MAPPED_ADDRESS: "XOR-MAPPED-ADDRESS",
    PRIORITY: "PRIORITY",
    ICE_CONTROLLING: "ICE-CONTROLLING",
    FINGERPRINT: "FINGERPRINT",
}


def _attr(kind: int, value: bytes) -> bytes:
    pad = (-len(value)) % 4
    return struct.pack("!HH", kind, len(value)) + value + b"\x00" * pad


def _finish(msg_type: int, tid: bytes, attrs: bytes, password: str) -> bytes:
    """Append MESSAGE-INTEGRITY and FINGERPRINT. Each covers the message before it, with the length field already
    counting the attribute being added, as RFC 8489 sections 14.5 and 14.7 require."""
    head = struct.pack("!HHI", msg_type, len(attrs) + 24, MAGIC) + tid
    mac = hmac.new(password.encode(), head + attrs, hashlib.sha1).digest()
    attrs += _attr(MESSAGE_INTEGRITY, mac)
    head = struct.pack("!HHI", msg_type, len(attrs) + 8, MAGIC) + tid
    crc = (zlib.crc32(head + attrs) ^ 0x5354554E) & 0xFFFFFFFF
    attrs += _attr(FINGERPRINT, struct.pack("!I", crc))
    return struct.pack("!HHI", msg_type, len(attrs), MAGIC) + tid + attrs


def binding_request(username: str, password: str, tid: bytes, priority: int, tiebreaker: int) -> bytes:
    """A connectivity check from the controlling side (the browser), signed with the receiver's password."""
    attrs = _attr(USERNAME, username.encode())
    attrs += _attr(PRIORITY, struct.pack("!I", priority))
    attrs += _attr(ICE_CONTROLLING, struct.pack("!Q", tiebreaker))
    return _finish(BINDING_REQUEST, tid, attrs, password)


def binding_success(tid: bytes, mapped: tuple[str, int], password: str) -> bytes:
    """The answer to a check: the address the request came from, XORed, signed with the same password."""
    ip, port = mapped
    xip = int(ipaddress.IPv4Address(ip)) ^ MAGIC
    value = struct.pack("!BBHI", 0, 1, port ^ (MAGIC >> 16), xip)
    return _finish(BINDING_SUCCESS, tid, _attr(XOR_MAPPED_ADDRESS, value), password)


def attributes(buf: bytes) -> list[tuple[int, int, bytes]]:
    """Every attribute as (offset, type, value). Offsets count from the start of the message. Anything from the
    network may be cut short or lie about its lengths, so parsing stops at the first attribute that does not fit."""
    if len(buf) < 20:
        return []
    end = min(20 + struct.unpack_from("!H", buf, 2)[0], len(buf))
    out, at = [], 20
    while at + 4 <= end:
        kind, size = struct.unpack_from("!HH", buf, at)
        if at + 4 + size > end:
            break
        out.append((at, kind, buf[at + 4 : at + 4 + size]))
        at += 4 + size + (-size) % 4
    return out


def is_stun(buf: bytes) -> bool:
    return len(buf) >= 20 and buf[0] < 4 and struct.unpack_from("!I", buf, 4)[0] == MAGIC


def is_success(buf: bytes) -> bool:
    return is_stun(buf) and struct.unpack_from("!H", buf, 0)[0] == BINDING_SUCCESS


def username_of(buf: bytes) -> str | None:
    for _, kind, value in attributes(buf):
        if kind == USERNAME:
            try:
                return value.decode()
            except UnicodeDecodeError:
                return None
    return None


def integrity_ok(buf: bytes, password: str) -> bool:
    """Recompute MESSAGE-INTEGRITY with `password`. Only whoever holds the password can do this."""
    for at, kind, value in attributes(buf):
        if kind == MESSAGE_INTEGRITY:
            head = bytearray(buf[:at])
            struct.pack_into("!H", head, 2, at - 20 + 24)
            want = hmac.new(password.encode(), bytes(head), hashlib.sha1).digest()
            return hmac.compare_digest(want, value)
    return False


def xor_mapped(buf: bytes) -> tuple[str, int] | None:
    for _, kind, value in attributes(buf):
        if kind == XOR_MAPPED_ADDRESS:
            _, _, xport, xip = struct.unpack("!BBHI", value[:8])
            return str(ipaddress.IPv4Address(xip ^ MAGIC)), xport ^ (MAGIC >> 16)
    return None
