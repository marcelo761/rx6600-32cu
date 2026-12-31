#!/usr/bin/env python3
"""Checks that the 32 CUs of the RX 6600 calculate correctly.

Run it AFTER enable_cus.py, without restarting, on the text console:
    python3 /mnt/test_compute.py

It sends the same calculation to each block (WGP = 2 CUs), one at a time, and compares it
with the result obtained on Windows with the original 28 CUs. Then it measures 28 against
32 CUs and runs everything together for 45 seconds. It does not change clocks, voltage or
power.
"""
import base64
import ctypes as C
import glob
import os
import struct
import sys
import time

from read_regs import DEVICE_ID, GC_SEG0, NUM_SA, NUM_SE, WGP_PER_SA, find_card, read_reg

# Shader compiled by AMD's driver for gfx1032 (64 items per group, wave32).
SHADER = base64.b64decode("gQAGSgAjAn7/A4C+CtcjPIADgb7/A4K+CASAPwMjCH4FACHMAQEAAgF9dtX/AAYCuXk3noIABDT/CAgQ93VgPAUAEdcF4QEA/wODvgA6ADj/A4e+DWYZAEAAgr8CCAhaldTpPgGCAYHQB4Gx/wgMEM3MzD0GSQx+/wwIVgAAIMHyCAwGBQkKOvQIFgb/DA4QAACAT/8MCHwAAIAPBg8OAgdnDH7BDBBKgQwSSgoAS9UIDR4kDABL1QkNHiQAAAbUgBQCAAgAAdUGEQIAAAAB1IAYAgAFfXbVBQ/8A1/zbjwLgQx+CAAB1QgTAgALfxJ+BlUMfgsATtUFC2YC/xAUEAAAgDeAEgpMCQBq1f8WAgDvvq3eCBUQAmoAiNQH/wEAYAIAAAYAYtcGCwIABUAOzAEH/BvNNJo5CA8OAgsTAkoGDwxKAQBF1wENFgSDAgwsAUAXzAENBhxOAIW/AggIWpXU6T7/CAwQzczMPQZJDH7/DAhWAAAgwfIIDAYBCQI69AgWBv8MDhAAAIBP/wwIfAAAgA8GDxACCGcMfsEMDkqBDBJKCgBL1QcNIiQMAEvVCQ0iJAAABtSAFAIACgAB1QYPAgAAAAHUgBgCAAZ9dtUBD/wDX/NuPAuBAn4HAAHVChMCAAt/En4BjgCHAVUCfgYATtUGDWYC/w4UEAAAgDeAEhJMAIAHvwcVDgJqAIjUCP8BAGACAAAKAGrV/wwCAO++rd4JAGLXARMCAAFADswFB/wbzTSaOQcRDgIGFQpKCQ8MSgUARdcFDQYEgwoMLAVAF8wFDRYcgP+FvwGEAJAAADTYAgUAAAAGDEp/wIy/AACKv78MDDaCDAw0AADY2AYAAAZ/wIy/AACKvwYLCjpy/4K/AgAI9AAAAPoCAG/XBgwBBIACBn6AA4e+BAD/1oIEAgB/wIy/BGoP1wAIAgABCgpQfgOAvgCAcNwEAX0AgACkfQcAiL8X+AS5BoKAjwQCAH4CAACAAwEBggCAcNwDAAAAAACBvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/")
REF = base64.b64decode("OYDSCkf5WBOoZLv8jpMGX7S1fM1rnJIp7Omq+vCnp+K6guZBqrPAgLOAcbRhkiG4bpyw/ovDtiul2J4DYYqumzTXquKf5txzUPRJO56fee04x88YfMb2edQU17qAoU0KQo4RAsoCeY82/tq6NJTBQGd53P8/GxlvslnB3Ko91qfPlCwlCo6ZHL1vzAKQMQryxTQXdOjsnE6lXLchwynMOgLgJoaC/uiuasNElQ3nQndJE5ZlJ2/i6V7OHQTLHS4x/MEv121vFkIoB5RVakASYijWTLh6/8M2mKOct8OuoMR+XuIiG+t+ohg8jg5o8FTIR7P3j2ScZlxSchbedr3USg==")       # correct result of one group (256 bytes)
RSRC1, RSRC2 = 0x60AF0041, 0x8C | (1 << 15)     # 1 << 15: 512 bytes of LDS
NEW = {(0, 1, 3), (1, 1, 3)}            # (SE, SA, WGP) that were off
MAX_GROUPS = 65536
TEMP_MAX = 100
GTT, IP_COMPUTE = 2, 1


class BoReq(C.Structure):
    _fields_ = [("size", C.c_uint64), ("align", C.c_uint64),
                ("heap", C.c_uint32), ("flags", C.c_uint64)]


class Fence(C.Structure):
    _fields_ = [("ctx", C.c_void_p), ("ip", C.c_uint32), ("inst", C.c_uint32),
                ("ring", C.c_uint32), ("fence", C.c_uint64)]


class Ib(C.Structure):
    _fields_ = [("flags", C.c_uint64), ("va", C.c_uint64), ("size", C.c_uint32)]


class Req(C.Structure):
    _fields_ = [("flags", C.c_uint64), ("ip", C.c_uint32), ("inst", C.c_uint32),
                ("ring", C.c_uint32), ("bos", C.c_void_p), ("ndeps", C.c_uint32),
                ("deps", C.c_void_p), ("nibs", C.c_uint32), ("ibs", C.POINTER(Ib)),
                ("seq", C.c_uint64), ("fbo", C.c_void_p), ("foff", C.c_uint64)]


def ok(r, what):
    if r:
        sys.exit("%s failed (%d). Take a photo of this message." % (what, r))


def pkt(op, *data):
    return [(3 << 30) | ((len(data) - 1) << 16) | (op << 8) | 2] + list(data)


def sh(reg, *values):
    return pkt(0x76, reg, *values)


class Gpu:
    def __init__(self, render):
        self.l = l = C.CDLL("libdrm_amdgpu.so.1")
        l.amdgpu_bo_va_op.argtypes = [C.c_void_p] + [C.c_uint64] * 4 + [C.c_uint32]
        l.amdgpu_va_range_alloc.argtypes = [C.c_void_p, C.c_uint32] + [C.c_uint64] * 3 + [
            C.c_void_p, C.c_void_p, C.c_uint64]
        l.amdgpu_cs_submit.argtypes = [C.c_void_p, C.c_uint64, C.c_void_p, C.c_uint32]
        l.amdgpu_cs_query_fence_status.argtypes = [C.c_void_p, C.c_uint64, C.c_uint64, C.c_void_p]
        self.fd = os.open(render, os.O_RDWR)
        a, b = C.c_uint32(), C.c_uint32()
        self.dev, self.ctx, self.bo_list = C.c_void_p(), C.c_void_p(), C.c_void_p()
        ok(l.amdgpu_device_initialize(self.fd, C.byref(a), C.byref(b), C.byref(self.dev)), "opening the GPU")
        ok(l.amdgpu_cs_ctx_create(self.dev, C.byref(self.ctx)), "creating the context")
        self.bos = []
        self.cmd, self.cmd_va = self.buffer(4096)
        code, self.code_va = self.buffer(8192)
        args, self.args_va = self.buffer(4096)
        self.out, out_va = self.buffer(MAX_GROUPS * 256)
        self.ids, ids_va = self.buffer(MAX_GROUPS * 4)
        C.memmove(code, SHADER, len(SHADER))
        C.memmove(args, struct.pack("<QQ", out_va, ids_va), 16)
        bos = (C.c_void_p * len(self.bos))(*self.bos)
        ok(l.amdgpu_bo_list_create(self.dev, len(self.bos), bos, None, C.byref(self.bo_list)), "buffer list")

    def buffer(self, size):
        bo, va, vh, cpu = C.c_void_p(), C.c_uint64(), C.c_void_p(), C.c_void_p()
        req = BoReq(size, 4096, GTT, 0)
        ok(self.l.amdgpu_bo_alloc(self.dev, C.byref(req), C.byref(bo)), "allocating memory")
        ok(self.l.amdgpu_va_range_alloc(self.dev, 0, size, 4096, 0, C.byref(va), C.byref(vh), 0), "address range")
        ok(self.l.amdgpu_bo_va_op(bo, 0, size, va.value, 0, 1), "mapping on the GPU")
        ok(self.l.amdgpu_bo_cpu_map(bo, C.byref(cpu)), "mapping on the CPU")
        C.memset(cpu.value, 0, size)
        self.bos.append(bo.value)
        return cpu.value, va.value

    def run(self, groups, blocks):
        """Runs on the given (SE, SA, WGP) blocks; returns seconds and errors per block."""
        mask = [0, 0]
        for se, sa, w in blocks:
            mask[se] |= 3 << (w * 2 + sa * 16)
        C.memset(self.out, 0xEE, groups * 256)
        C.memset(self.ids, 0xEE, groups * 4)
        p = pkt(0x58, 0, 0xFFFFFFFF, 0xFFFFFF, 0, 0, 0xA, 0xC3B1)       # flush caches
        p += sh(0x204, 0, 0, 0) + sh(0x207, 64, 1, 1)
        p += sh(0x20C, (self.code_va >> 8) & 0xFFFFFFFF, self.code_va >> 40)
        p += sh(0x210, 0, 0) + sh(0x212, RSRC1, RSRC2) + sh(0x215, 0)
        p += sh(0x216, *mask) + sh(0x218, 0) + sh(0x219, 0, 0)
        p += sh(0x222, 0) + sh(0x224, 0, 0, 0, 0) + sh(0x228, 0)
        p += sh(0x240, 0, 0, 0, 0, self.args_va & 0xFFFFFFFF, self.args_va >> 32)
        p += pkt(0x15, groups, 1, 1, 0x8045)
        while len(p) & 7:
            p.append(0xFFFF1000)
        C.memmove(self.cmd, struct.pack("<%dI" % len(p), *p), len(p) * 4)
        ib = Ib(0, self.cmd_va, len(p))
        req = Req(ip=IP_COMPUTE, bos=self.bo_list, nibs=1, ibs=C.pointer(ib))
        t = time.perf_counter()
        ok(self.l.amdgpu_cs_submit(self.ctx, 0, C.byref(req), 1), "submitting work")
        f, done = Fence(self.ctx, IP_COMPUTE, 0, 0, req.seq), C.c_uint32()
        r = self.l.amdgpu_cs_query_fence_status(C.byref(f), 8 * 10**9, 0, C.byref(done))
        t = time.perf_counter() - t
        if r or not done.value:
            print("\nHUNG on %s. Take a photo and hold the power button." % sorted(blocks)[:4], flush=True)
            os._exit(1)
        data = C.string_at(self.out, groups * 256)
        ids = struct.unpack("<%dI" % groups, C.string_at(self.ids, groups * 4))
        used = {((i >> 18) & 3, (i >> 16) & 1, (i >> 10) & 15) for i in set(ids)}
        errors = {}
        if data != REF * groups:
            for g in range(groups):
                if data[g * 256:g * 256 + 256] != REF:
                    i = ids[g]
                    b = ((i >> 18) & 3, (i >> 16) & 1, (i >> 10) & 15)
                    errors[b] = errors.get(b, 0) + 1
        return t, errors, used


def sensor(pci, name, div):
    try:
        with open(glob.glob(pci + "/hwmon/hwmon*/" + name)[0]) as f:
            return int(f.read()) // div
    except (OSError, IndexError, ValueError):
        return -1


def main():
    if os.geteuid() != 0:
        sys.exit("Run this as root.")
    base = find_card()
    if not base:
        sys.exit("The amdgpu driver is not loaded. Run enable_cus.py first.")
    pci = [d for d in glob.glob("/sys/bus/pci/devices/*")
           if open(d + "/device").read().strip() == DEVICE_ID][0]
    with open(base + "/amdgpu_gfxoff", "r+b", buffering=0) as g:
        g.write(b"\0\0\0\0")
        fd = os.open(base + "/amdgpu_regs", os.O_RDONLY)
        cuts = [read_reg(fd, GC_SEG0 + 0x1010, se, sa) for se in range(NUM_SE) for sa in range(NUM_SA)]
        os.close(fd)
        g.write(b"\1\0\0\0")
    if any(cuts):
        sys.exit("The cut is still active. Run enable_cus.py first.")

    gpu = Gpu(glob.glob(pci + "/drm/renderD*")[0].replace(pci + "/drm", "/dev/dri"))
    everything = {(se, sa, w) for se in range(NUM_SE) for sa in range(NUM_SA) for w in range(WGP_PER_SA)}
    bad = set()

    print("1) One block at a time (original ones first)")
    for b in sorted(everything - NEW) + sorted(NEW):
        n = err = 0
        in_place = True
        for _ in range(10):
            _, e, used = gpu.run(4096, {b})
            n, err, in_place = n + 4096, err + sum(e.values()), in_place and used == {b}
        if err or not in_place:
            bad.add(b)
        print("  SE%d SA%d WGP%d %s  %d groups, %d wrong%s" % (
            b + ("NEW     " if b in NEW else "original", n, err,
                 "" if in_place else "  RAN ON ANOTHER BLOCK: %s" % sorted(used))), flush=True)
    if bad:
        sys.exit("\nFaulty block(s): %s. Stopped here. Take a photo." % sorted(bad))

    print("2) Speed")
    times = {28: [], 32: []}
    for _ in range(12):
        for n, blocks in ((28, everything - NEW), (32, everything)):
            t, e, _ = gpu.run(MAX_GROUPS, blocks)
            times[n].append(t)
            if e:
                sys.exit("Wrong results with %d CUs: %s. Take a photo." % (n, e))
    a, b = (sorted(times[n])[6] * 1000 for n in (28, 32))
    print("  28 CUs: %.1f ms   32 CUs: %.1f ms   gain: %+.1f%%" % (a, b, (a / b - 1) * 100), flush=True)

    print("3) Everything together for 45 seconds")
    end, n, total, hottest = time.time() + 45, 0, {}, 0
    while time.time() < end:
        _, e, _ = gpu.run(MAX_GROUPS, everything)
        n += 1
        for k, v in e.items():
            total[k] = total.get(k, 0) + v
        hottest = max(hottest, sensor(pci, "temp2_input", 1000))
        if hottest >= TEMP_MAX:
            print("  Stopped: hotspot at %d C" % hottest)
            break
    print("  %d runs, wrong groups: %s, max hotspot %d C, %d W" % (
        n, total or 0, hottest, sensor(pci, "power1_average", 10**6)))
    print("\n%s\nTake a photo of this screen." % (
        "FAILED: there were wrong results" if total else "PASSED: all 32 CUs calculated correctly"))


if __name__ == "__main__":
    main()
