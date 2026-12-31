#!/usr/bin/env python3
"""Le (sem alterar) os registradores que dizem quais WGPs da RX 6600 estao desligados.

Uso, como root, num Linux ao vivo com o driver amdgpu carregado:
    python3 ler_shaders.py

Nao escreve em nenhum registrador de configuracao de shader. A unica coisa que
muda, temporariamente, e pedir ao driver para nao desligar a GPU (GFXOFF)
durante a leitura, porque ler com ela apagada pode travar.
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
NUM_SE, NUM_SA, WGP_POR_SA = 2, 2, 4


def posicao(reg, se=None, sa=None):
    """Endereco no debugfs: byte do registrador + banco SE/SA (bit 62)."""
    pos = reg * 4
    if se is not None:
        pos |= (1 << 62) | (se << 24) | (sa << 34) | (0x3FF << 44)
    return pos


def ler(fd, reg, se=None, sa=None):
    return struct.unpack("<I", os.pread(fd, 4, posicao(reg, se, sa)))[0]


def wgps(mascara_ligados):
    return " ".join(str(i) if mascara_ligados >> i & 1 else "-" for i in range(WGP_POR_SA))


def achar_placa():
    for dev in glob.glob("/sys/class/drm/card[0-9]*/device/device"):
        if open(dev).read().strip().lower() == DEVICE_ID:
            pci = os.path.basename(os.path.realpath(os.path.dirname(dev)))
            for nome in glob.glob("/sys/kernel/debug/dri/*/name"):
                if pci in open(nome).read() and os.path.exists(os.path.dirname(nome) + "/amdgpu_regs"):
                    return os.path.dirname(nome)
    return None


def main():
    if os.geteuid() != 0:
        sys.exit("Rode como root.")
    base = achar_placa()
    if not base:
        sys.exit("Nao achei a RX 6600 com o driver amdgpu. Rode: dmesg | grep amdgpu")

    gfxoff = None
    try:
        gfxoff = os.open(base + "/amdgpu_gfxoff", os.O_RDWR)
        os.write(gfxoff, struct.pack("<I", 0))      # mantem a GPU acordada
    except OSError as erro:
        sys.exit("Nao consegui manter a GPU acordada (%s). Parei por seguranca." % erro)

    fd = os.open(base + "/amdgpu_regs", os.O_RDONLY)
    try:
        for se in range(NUM_SE):
            for sa in range(NUM_SA):
                cc, user, spi = (ler(fd, reg, se, sa) for _, reg in REGS)
                print("SE%d SA%d" % (se, sa))
                print("  CC   0x%08x  ligados: %s" % (cc, wgps(~(cc >> 16))))
                print("  USER 0x%08x  ligados: %s" % (user, wgps(~(user >> 16))))
                print("  SPI  0x%08x  ligados: %s" % (spi, wgps(spi)))
        for nome, reg in GLOBAL_REGS:
            print("%s 0x%08x" % (nome, ler(fd, reg)))
    finally:
        os.close(fd)
        os.write(gfxoff, struct.pack("<I", 1))      # devolve ao normal
        os.close(gfxoff)
    print("\nTire uma foto desta tela.")


if __name__ == "__main__":
    main()
