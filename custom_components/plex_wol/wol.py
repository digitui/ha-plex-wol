"""Send Wake-on-LAN magic packets."""

import socket


def send_magic_packet(mac: str, broadcast: str, port: int) -> None:
    """Broadcast a magic packet: 6 x 0xFF followed by the MAC 16 times."""
    payload = b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        # UDP has no delivery guarantee, so send a few.
        for _ in range(3):
            sock.sendto(payload, (broadcast, port))
