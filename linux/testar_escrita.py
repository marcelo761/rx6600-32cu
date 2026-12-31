#!/usr/bin/env python3
"""Testa se a RX 6600 ACEITA limpar o corte do WGP3, e desfaz em seguida.

ATENCAO: este script ESCREVE no registrador GC_USER_SHADER_ARRAY_CONFIG.
A escrita e volatil (nada e gravado na BIOS da placa), dura uma fracao de
segundo e o valor original e devolvido no final. Pode travar o PC; nesse caso,
desligue no botao e ligue de novo.

Rode no console de texto (sem startx), como root:
    python3 testar_escrita.py
"""
import os
import struct
import sys

from ler_shaders import GC_SEG0, achar_placa, ler, posicao

CC, USER = GC_SEG0 + 0x100F, GC_SEG0 + 0x1010
ALVOS = [(0, 1), (1, 1)]            # (SE, SA) onde o WGP3 aparece desligado
CC_ESPERADO, USER_ESPERADO = 0xFFF00001, 0x00080000


def escrever(fd, valor, se, sa):
    os.pwrite(fd, struct.pack("<I", valor), posicao(USER, se, sa))


def main():
    if os.geteuid() != 0:
        sys.exit("Rode como root.")
    base = achar_placa()
    if not base:
        sys.exit("Nao achei a RX 6600 com o driver amdgpu.")

    gfxoff = os.open(base + "/amdgpu_gfxoff", os.O_RDWR)
    os.write(gfxoff, struct.pack("<I", 0))          # mantem a GPU acordada
    fd = os.open(base + "/amdgpu_regs", os.O_RDWR)
    try:
        # So continua se a placa estiver exatamente como na primeira leitura.
        for se, sa in ALVOS:
            cc, user = ler(fd, CC, se, sa), ler(fd, USER, se, sa)
            if (cc, user) != (CC_ESPERADO, USER_ESPERADO):
                sys.exit("SE%d SA%d diferente do esperado (CC 0x%08x USER 0x%08x). "
                         "Nao escrevi nada." % (se, sa, cc, user))

        for se, sa in ALVOS:
            try:
                escrever(fd, 0, se, sa)
                durante = ler(fd, USER, se, sa)
            finally:
                escrever(fd, USER_ESPERADO, se, sa)
            depois = ler(fd, USER, se, sa)
            print("SE%d SA%d  antes 0x%08x  durante 0x%08x  depois 0x%08x  -> %s" % (
                se, sa, USER_ESPERADO, durante, depois,
                "ACEITOU" if durante == 0 else "BLOQUEADO"))
    finally:
        os.close(fd)
        os.write(gfxoff, struct.pack("<I", 1))      # devolve ao normal
        os.close(gfxoff)
    print("\nTire uma foto desta tela.")


if __name__ == "__main__":
    main()
