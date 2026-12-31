#!/usr/bin/env python3
"""Limpa o corte de WGPs da RX 6600 ANTES do amdgpu carregar e conta os CUs.

ATENCAO: ESCREVE no registrador GC_USER_SHADER_ARRAY_CONFIG e depois carrega o
driver com os 32 CUs visiveis. Nada e gravado na BIOS da placa: desligar o PC
desfaz tudo. Pode travar ou dar tela preta.

Precisa que o Linux tenha sido iniciado com:  modprobe.blacklist=amdgpu
Rode no console de texto (sem startx), como root:
    python3 ligar_shaders.py
"""
import ctypes
import glob
import mmap
import os
import subprocess
import sys
import time

from ler_shaders import (DEVICE_ID, GC_SEG0, GC_SEG1, NUM_SA, NUM_SE,
                         achar_placa, ler, wgps)

CC, USER = GC_SEG0 + 0x100F, GC_SEG0 + 0x1010
GRBM_GFX_INDEX = GC_SEG1 + 0x2200
TODOS = 0xE0000000                  # broadcast de SE, SA e instancia
# (SE, SA) -> (CC, USER) vistos na primeira leitura
ESPERADO = {
    (0, 0): (0xFFF00001, 0x00000000), (0, 1): (0xFFF00001, 0x00080000),
    (1, 0): (0xFFF00001, 0x00000000), (1, 1): (0xFFF00001, 0x00080000),
}


def achar_pci():
    for d in glob.glob("/sys/bus/pci/devices/*"):
        with open(d + "/vendor") as v, open(d + "/device") as p:
            if v.read().strip() == "0x1002" and p.read().strip() == DEVICE_ID:
                return d
    return None


class Mmio:
    """Acesso de 32 bits aos registradores pela BAR5 da placa."""

    def __init__(self, pci):
        fd = os.open(pci + "/resource5", os.O_RDWR | os.O_SYNC)
        self.mapa = mmap.mmap(fd, os.fstat(fd).st_size)
        os.close(fd)

    def _reg(self, reg):
        return ctypes.c_uint32.from_buffer(self.mapa, reg * 4)

    def ler(self, reg):
        return self._reg(reg).value

    def escrever(self, reg, valor):
        self._reg(reg).value = valor

    def escolher(self, se, sa):
        self.escrever(GRBM_GFX_INDEX, (1 << 30) | (se << 16) | (sa << 8))


def limpar_corte(m):
    try:
        for (se, sa), esperado in ESPERADO.items():
            m.escolher(se, sa)
            visto = (m.ler(CC), m.ler(USER))
            if visto != esperado:
                sys.exit("SE%d SA%d diferente do esperado: CC 0x%08x USER 0x%08x. "
                         "Nao limpei nada." % ((se, sa) + visto))
        for (se, sa), (_, user) in ESPERADO.items():
            if user:
                m.escolher(se, sa)
                m.escrever(USER, 0)
                print("SE%d SA%d  USER agora 0x%08x" % (se, sa, m.ler(USER)))
    finally:
        m.escrever(GRBM_GFX_INDEX, TODOS)


def main():
    if os.geteuid() != 0:
        sys.exit("Rode como root.")
    if os.path.exists("/sys/module/amdgpu"):
        sys.exit("O amdgpu ja esta carregado. Reinicie e acrescente "
                 "modprobe.blacklist=amdgpu na linha de boot. Nao escrevi nada.")
    pci = achar_pci()
    if not pci:
        sys.exit("Nao achei a RX 6600.")
    with open(pci + "/config", "rb") as f:
        if not f.read(6)[4] & 2:        # acesso a memoria desligado
            with open(pci + "/enable", "w") as e:
                e.write("1")

    limpar_corte(Mmio(pci))
    print("Carregando o driver. A tela pode piscar...", flush=True)
    time.sleep(2)
    subprocess.run(["modprobe", "amdgpu"], check=False)
    time.sleep(8)

    print("\n===== RESULTADO =====")
    log = subprocess.run(["dmesg"], capture_output=True, text=True).stdout.splitlines()
    for linha in log:
        if "active_cu_number" in linha:
            print(linha)
    base = achar_placa()
    if base:
        with open(base + "/amdgpu_gfxoff", "r+b", buffering=0) as g:
            g.write(b"\0\0\0\0")        # mantem a GPU acordada
            fd = os.open(base + "/amdgpu_regs", os.O_RDONLY)
            try:
                for se in range(NUM_SE):
                    for sa in range(NUM_SA):
                        off = (ler(fd, CC, se, sa) | ler(fd, USER, se, sa)) >> 16
                        print("SE%d SA%d  ligados: %s" % (se, sa, wgps(~off)))
            finally:
                os.close(fd)
                g.write(b"\1\0\0\0")
    else:
        print("O driver nao subiu direito.")
    erros = [l for l in log if "amdgpu" in l and
             any(p in l.lower() for p in ("error", "fail", "timeout", "hang"))]
    print("Erros do driver: %d" % len(erros))
    print("\n".join(erros[-8:]))
    print("\nTire uma foto desta tela.")


if __name__ == "__main__":
    main()
