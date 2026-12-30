"""The relay: one public UDP port in front of many transceivers, holding no keys.

Like Pion's UDPMux on one machine, it looks up the source address first. A packet from an address with a flow, "this
client address goes to that transceiver", goes by the flow, checks included, and DTLS and SRTP stay opaque bytes. Only
for an address with no flow does it read further: the first byte (RFC 7983) says whether the packet is STUN, and the
first four characters of the USERNAME name the cluster and the transceiver (ufrag.py). The relay cannot check
MESSAGE-INTEGRITY, because the password lives only on the transceiver, so it forwards the check and waits: the flow is
made only when that transceiver answers. A forged check is dropped by the transceiver and makes no flow, and a check
that spoofs a client's address goes where that client's flow goes, so it cannot move the client's audio.

Between the relay and a transceiver each packet carries the client's address in front (inner.py), so the transceiver
answers checks with the client's real address and sees it change when the client moves.

The class does no I/O: each call takes a packet and returns the packets to send, so the same code runs in the
simulation (demo.py) and on real sockets (serve.py).
"""

from dataclasses import dataclass, field

import inner
import stun
import ufrag

Addr = tuple[str, int]


def kind(first_byte: int) -> str:
    """RFC 7983, section 7: what a packet on a WebRTC port is, from its first byte."""
    if first_byte <= 3:
        return "STUN"
    if 20 <= first_byte <= 63:
        return "DTLS"
    if 128 <= first_byte <= 191:
        return "RTP/RTCP"
    return "other"


@dataclass
class Flow:
    transceiver: str
    last_seen: float
    packets: int = 0


@dataclass
class Relay:
    cluster: str
    transceivers: dict[str, Addr]  # "t1" -> its internal address
    flow_timeout: float = 30.0
    pending_timeout: float = 5.0
    flows: dict[Addr, Flow] = field(default_factory=dict)  # answered: the transceiver accepted a check from here
    pending: dict[Addr, dict[str, float]] = field(default_factory=dict)  # checks sent on, by transceiver, not answered
    dropped: dict[str, int] = field(default_factory=dict)

    def from_client(self, data: bytes, src: Addr, now: float) -> list[tuple[Addr, bytes]]:
        flow = self.flows.get(src)
        if flow is not None and now - flow.last_seen > self.flow_timeout:
            del self.flows[src]
            flow = None
        if flow is not None:
            # A known address goes by its flow, checks included: a check can't move an address it didn't make.
            flow.last_seen, flow.packets = now, flow.packets + 1
            return [(self.transceivers[flow.transceiver], inner.wrap(src, data))]
        hint = self._hint(data) if data and kind(data[0]) == "STUN" else None
        if hint is None:
            return self._drop("no flow for this address, and not a check")
        cluster, name = hint
        if cluster != self.cluster or name not in self.transceivers:
            return self._drop(f"no transceiver {cluster}{name} in this cluster")
        # The relay can't check this check, so it makes no flow until the transceiver answers it.
        self.pending.setdefault(src, {})[name] = now
        return [(self.transceivers[name], inner.wrap(src, data))]

    @staticmethod
    def _hint(data: bytes) -> tuple[str, str] | None:
        """Cluster and transceiver from a STUN check's USERNAME, or None. Every check is routed by its ufrag, so a
        check from a new address, or after a restart, makes the flow again."""
        username = stun.username_of(data) if stun.is_stun(data) else None
        return ufrag.route(username) if username else None

    def from_transceiver(self, data: bytes, sender: str, now: float) -> list[tuple[Addr, bytes]]:
        """A transceiver's packet goes out of the public port to the client named in front of it, if the relay has a
        flow from that client to this transceiver: the relay is not an open forwarder to the internet. A Binding
        success from the transceiver a check is waiting on is what makes the flow."""
        dst, payload = inner.unwrap(data)
        asked = self.pending.get(dst, {}).get(sender)
        if asked is not None and now - asked <= self.pending_timeout and stun.is_success(payload):
            del self.pending[dst]
            self.flows[dst] = Flow(sender, now)
        flow = self.flows.get(dst)
        if flow is None:
            return self._drop("reply to an unknown client")
        if flow.transceiver != sender:
            # Only a client's own transceiver may send to it from the public port.
            return self._drop("reply to a client another transceiver owns")
        return [(dst, payload)]

    def sweep(self, now: float) -> None:
        """Forget flows that got no packet from their client for flow_timeout, and checks that got no answer in
        pending_timeout. A relay runs this every few seconds, so finished calls and floods of forged checks don't pile
        up."""
        for src in [s for s, f in self.flows.items() if now - f.last_seen > self.flow_timeout]:
            del self.flows[src]
        for src, asked in list(self.pending.items()):
            for name in [n for n, t in asked.items() if now - t > self.pending_timeout]:
                del asked[name]
            if not asked:
                del self.pending[src]

    def forget_everything(self) -> None:
        """What a restart does to the flow table."""
        self.flows.clear()
        self.pending.clear()

    def _drop(self, why: str) -> list:
        self.dropped[why] = self.dropped.get(why, 0) + 1
        return []
