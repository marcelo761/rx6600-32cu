#!/usr/bin/env python3
"""Clears the WGP cut of the RX 6600 BEFORE amdgpu loads and counts the CUs.

WARNING: it WRITES to the GC_USER_SHADER_ARRAY_CONFIG register and then loads the driver
with all 32 CUs visible. Nothing is flashed: powering off undoes everything. It can hang
or give a black screen.

Linux must have been booted with:  modprobe.blacklist=amdgpu
Run it on the text console (no startx), as root:
    python3 enable_cus.py
"""
import ctypes
import glob
import mmap
import os
import subprocess
import sys
import time

from read_regs import (DEVICE_ID, GC_SEG0, GC_SEG1, NUM_SA, NUM_SE,
                       find_card, read_reg, wgps)

CC, USER = GC_SEG0 + 0x100F, GC_SEG0 + 0x1010
GRBM_GFX_INDEX = GC_SEG1 + 0x2200
BROADCAST = 0xE0000000              # all SEs, SAs and instances
# (SE, SA) -> (CC, USER) on a card this was made for
EXPECTED = {
    (0, 0): (0xFFF00001, 0x00000000), (0, 1): (0xFFF00001, 0x00080000),
    (1, 0): (0xFFF00001, 0x00000000), (1, 1): (0xFFF00001, 0x00080000),
}


def find_pci():
    for d in glob.glob("/sys/bus/pci/devices/*"):
        with open(d + "/vendor") as v, open(d + "/device") as p:
            if v.read().strip() == "0x1002" and p.read().strip() == DEVICE_ID:
                return d
    return None


class Mmio:
    """32-bit access to the registers through the card's BAR5."""

    def __init__(self, pci):
        fd = os.open(pci + "/resource5", os.O_RDWR | os.O_SYNC)
        self.map = mmap.mmap(fd, os.fstat(fd).st_size)
        os.close(fd)

    def _reg(self, reg):
        return ctypes.c_uint32.from_buffer(self.map, reg * 4)

    def read(self, reg):
        return self._reg(reg).value

    def write(self, reg, value):
        self._reg(reg).value = value

    def select(self, se, sa):
        self.write(GRBM_GFX_INDEX, (1 << 30) | (se << 16) | (sa << 8))


def clear_cut(m):
    try:
        for (se, sa), expected in EXPECTED.items():
            m.select(se, sa)
            seen = (m.read(CC), m.read(USER))
            if seen != expected:
                sys.exit("SE%d SA%d not in the expected state: CC 0x%08x USER 0x%08x. "
                         "Nothing was cleared." % ((se, sa) + seen))
        for (se, sa), (_, user) in EXPECTED.items():
            if user:
                m.select(se, sa)
                m.write(USER, 0)
                print("SE%d SA%d  USER is now 0x%08x" % (se, sa, m.read(USER)))
    finally:
        m.write(GRBM_GFX_INDEX, BROADCAST)


def main():
    if os.geteuid() != 0:
        sys.exit("Run this as root.")
    if os.path.exists("/sys/module/amdgpu"):
        sys.exit("amdgpu is already loaded. Restart and add modprobe.blacklist=amdgpu "
                 "to the boot line. Nothing was written.")
    pci = find_pci()
    if not pci:
        sys.exit("RX 6600 not found.")
    with open(pci + "/config", "rb") as f:
        if not f.read(6)[4] & 2:        # memory access is off
            with open(pci + "/enable", "w") as e:
                e.write("1")

    clear_cut(Mmio(pci))
    print("Loading the driver. The screen may flicker...", flush=True)
    time.sleep(2)
    subprocess.run(["modprobe", "amdgpu"], check=False)
    time.sleep(8)

    print("\n===== RESULT =====")
    log = subprocess.run(["dmesg"], capture_output=True, text=True).stdout.splitlines()
    for line in log:
        if "active_cu_number" in line:
            print(line)
    base = find_card()
    if base:
        with open(base + "/amdgpu_gfxoff", "r+b", buffering=0) as g:
            g.write(b"\0\0\0\0")        # keep the GPU awake
            fd = os.open(base + "/amdgpu_regs", os.O_RDONLY)
            try:
                for se in range(NUM_SE):
                    for sa in range(NUM_SA):
                        off = (read_reg(fd, CC, se, sa) | read_reg(fd, USER, se, sa)) >> 16
                        print("SE%d SA%d  enabled: %s" % (se, sa, wgps(~off)))
            finally:
                os.close(fd)
                g.write(b"\1\0\0\0")
    else:
        print("The driver did not come up properly.")
    errors = [l for l in log if "amdgpu" in l and
              any(p in l.lower() for p in ("error", "fail", "timeout", "hang"))]
    print("Driver errors: %d" % len(errors))
    print("\n".join(errors[-8:]))
    print("\nTake a photo of this screen.")


if __name__ == "__main__":
    main()
