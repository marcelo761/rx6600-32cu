#!/usr/bin/env python3
"""Tests whether the RX 6600 ACCEPTS clearing the WGP3 cut, and undoes it right away.

WARNING: this script WRITES to the GC_USER_SHADER_ARRAY_CONFIG register. The write is
volatile (nothing is flashed), lasts a fraction of a second and the original value is put
back at the end. It can hang the PC; if so, hold the power button and turn it on again.

Run it on the text console (no startx), as root:
    python3 test_write.py
"""
import os
import struct
import sys

from read_regs import GC_SEG0, find_card, position, read_reg

CC, USER = GC_SEG0 + 0x100F, GC_SEG0 + 0x1010
TARGETS = [(0, 1), (1, 1)]          # (SE, SA) where WGP3 is off
CC_EXPECTED, USER_EXPECTED = 0xFFF00001, 0x00080000


def write_user(fd, value, se, sa):
    os.pwrite(fd, struct.pack("<I", value), position(USER, se, sa))


def main():
    if os.geteuid() != 0:
        sys.exit("Run this as root.")
    base = find_card()
    if not base:
        sys.exit("No RX 6600 with the amdgpu driver found.")

    gfxoff = os.open(base + "/amdgpu_gfxoff", os.O_RDWR)
    os.write(gfxoff, struct.pack("<I", 0))          # keep the GPU awake
    fd = os.open(base + "/amdgpu_regs", os.O_RDWR)
    try:
        # Only go on if the card is exactly in the expected state.
        for se, sa in TARGETS:
            cc, user = read_reg(fd, CC, se, sa), read_reg(fd, USER, se, sa)
            if (cc, user) != (CC_EXPECTED, USER_EXPECTED):
                sys.exit("SE%d SA%d not in the expected state (CC 0x%08x USER 0x%08x). "
                         "Nothing was written." % (se, sa, cc, user))

        for se, sa in TARGETS:
            try:
                write_user(fd, 0, se, sa)
                during = read_reg(fd, USER, se, sa)
            finally:
                write_user(fd, USER_EXPECTED, se, sa)
            after = read_reg(fd, USER, se, sa)
            print("SE%d SA%d  before 0x%08x  during 0x%08x  after 0x%08x  -> %s" % (
                se, sa, USER_EXPECTED, during, after,
                "ACCEPTED" if during == 0 else "BLOCKED"))
    finally:
        os.close(fd)
        os.write(gfxoff, struct.pack("<I", 1))      # back to normal
        os.close(gfxoff)
    print("\nTake a photo of this screen.")


if __name__ == "__main__":
    main()
