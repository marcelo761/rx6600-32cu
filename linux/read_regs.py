#!/usr/bin/env python3
"""Reads (without changing) the registers that tell which WGPs of the RX 6600 are off.

Usage, as root, on a live Linux with the amdgpu driver loaded:
    python3 read_regs.py

It does not write to any shader configuration register. The only temporary change is
asking the driver not to power the GPU down (GFXOFF) while reading, because reading a
powered-down GPU can hang.
"""
import glob
import os
import struct
import sys

DEVICE_ID = "0x73ff"          # Navi 23
GC_SEG0, GC_SEG1 = 0x1260, 0xA000   # dimgrey_cavefish_ip_offset.h
REGS = [                      # gc_10_3_0_offset.h
    ("CC_GC_SHADER_ARRAY_CONFIG", GC_SEG0 + 0x100F),
    ("GC_USER_SHADER_ARRAY_CONFIG", GC_SEG0 + 0x1010),
    ("SPI_PG_ENABLE_STATIC_WGP_MASK", GC_SEG0 + 0x1277),
]
GLOBAL_REGS = [("RLC_PG_ALWAYS_ON_WGP_MASK", GC_SEG1 + 0x4C53)]
NUM_SE, NUM_SA, WGP_PER_SA = 2, 2, 4


def position(reg, se=None, sa=None):
    """Address in debugfs: register byte offset + SE/SA bank (bit 62)."""
    pos = reg * 4
    if se is not None:
        pos |= (1 << 62) | (se << 24) | (sa << 34) | (0x3FF << 44)
    return pos


def read_reg(fd, reg, se=None, sa=None):
    return struct.unpack("<I", os.pread(fd, 4, position(reg, se, sa)))[0]


def wgps(enabled_mask):
    return " ".join(str(i) if enabled_mask >> i & 1 else "-" for i in range(WGP_PER_SA))


def find_card():
    for dev in glob.glob("/sys/class/drm/card[0-9]*/device/device"):
        if open(dev).read().strip().lower() == DEVICE_ID:
            pci = os.path.basename(os.path.realpath(os.path.dirname(dev)))
            for name in glob.glob("/sys/kernel/debug/dri/*/name"):
                if pci in open(name).read() and os.path.exists(os.path.dirname(name) + "/amdgpu_regs"):
                    return os.path.dirname(name)
    return None


def main():
    if os.geteuid() != 0:
        sys.exit("Run this as root.")
    base = find_card()
    if not base:
        sys.exit("No RX 6600 with the amdgpu driver found. Try: dmesg | grep amdgpu")

    gfxoff = None
    try:
        gfxoff = os.open(base + "/amdgpu_gfxoff", os.O_RDWR)
        os.write(gfxoff, struct.pack("<I", 0))      # keep the GPU awake
    except OSError as error:
        sys.exit("Could not keep the GPU awake (%s). Stopped to be safe." % error)

    fd = os.open(base + "/amdgpu_regs", os.O_RDONLY)
    try:
        for se in range(NUM_SE):
            for sa in range(NUM_SA):
                cc, user, spi = (read_reg(fd, reg, se, sa) for _, reg in REGS)
                print("SE%d SA%d" % (se, sa))
                print("  CC   0x%08x  enabled: %s" % (cc, wgps(~(cc >> 16))))
                print("  USER 0x%08x  enabled: %s" % (user, wgps(~(user >> 16))))
                print("  SPI  0x%08x  enabled: %s" % (spi, wgps(spi)))
        for name, reg in GLOBAL_REGS:
            print("%s 0x%08x" % (name, read_reg(fd, reg)))
    finally:
        os.close(fd)
        os.write(gfxoff, struct.pack("<I", 1))      # back to normal
        os.close(gfxoff)
    print("\nTake a photo of this screen.")


if __name__ == "__main__":
    main()
