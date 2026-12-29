"""Draws windows/icon.ico, the one sign the helper has: a small green dial with a flash in it, readable at 16 pixels on a dark and a light bar.
    python3 windows/icon.py        writes the file again (it's kept in the repository, so building needs nothing)"""
import struct
from pathlib import Path

FLASH = [(.56, .17), (.29, .55), (.47, .55), (.42, .83), (.71, .43), (.52, .43)]


def inside(x, y, p):
    odd = False
    for (ax, ay), (bx, by) in zip(p, p[1:] + p[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            odd = not odd
    return odd


def picture(n, fine=6):
    """One size as Windows keeps it: 32 bits a point, the lowest line first, then a mask that nobody uses any more."""
    out = b""
    for y in reversed(range(n)):
        for x in range(n):
            disc = flash = 0
            for i in range(fine * fine):
                u, v = (x + (i % fine + .5) / fine) / n, (y + (i // fine + .5) / fine) / n
                if (u - .5) ** 2 + (v - .5) ** 2 < .235:
                    disc += 1
                    flash += inside(u, v, FLASH)
            a = disc / fine ** 2
            w = flash / disc if disc else 0
            r, g, b = (round(c + (255 - c) * w) for c in (15, 138, 95))
            out += bytes((b, g, r, round(255 * a)))
    return struct.pack("<IiiHHIIiiII", 40, n, 2 * n, 1, 32, 0, len(out), 0, 0, 0, 0) + out + b"\0" * ((n + 31) // 32 * 4 * n)


if __name__ == "__main__":
    P = [(n, picture(n)) for n in (16, 20, 24, 32, 48, 64)]
    at, head = 6 + 16 * len(P), struct.pack("<HHH", 0, 1, len(P))
    for n, b in P:
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(b), at)
        at += len(b)
    Path(__file__).with_name("icon.ico").write_bytes(head + b"".join(b for _, b in P))
