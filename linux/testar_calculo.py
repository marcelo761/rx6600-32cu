#!/usr/bin/env python3
"""Confere se os 32 CUs da RX 6600 calculam certo.

Rode DEPOIS do ligar_shaders.py, sem reiniciar, no console de texto:
    python3 /mnt/testar_calculo.py

Manda a mesma conta para cada bloco (WGP = 2 CUs), um por vez, e compara com a
resposta obtida no Windows com os 28 CUs originais. Depois mede 28 contra 32
CUs e roda tudo junto por 45 segundos. Nao mexe em clock, tensao nem energia.
"""
import base64
import ctypes as C
import glob
import os
import struct
import sys
import time

from ler_shaders import DEVICE_ID, GC_SEG0, NUM_SA, NUM_SE, WGP_POR_SA, achar_placa, ler

# Shader compilado pelo driver da AMD para gfx1032 (64 itens por grupo, wave32).
SHADER = base64.b64decode("gQAGSgAjAn7/A4C+CtcjPIADgb7/A4K+CASAPwMjCH4FACHMAQEAAgF9dtX/AAYCuXk3noIABDT/CAgQ93VgPAUAEdcF4QEA/wODvgA6ADj/A4e+DWYZAEAAgr8CCAhaldTpPgGCAYHQB4Gx/wgMEM3MzD0GSQx+/wwIVgAAIMHyCAwGBQkKOvQIFgb/DA4QAACAT/8MCHwAAIAPBg8OAgdnDH7BDBBKgQwSSgoAS9UIDR4kDABL1QkNHiQAAAbUgBQCAAgAAdUGEQIAAAAB1IAYAgAFfXbVBQ/8A1/zbjwLgQx+CAAB1QgTAgALfxJ+BlUMfgsATtUFC2YC/xAUEAAAgDeAEgpMCQBq1f8WAgDvvq3eCBUQAmoAiNQH/wEAYAIAAAYAYtcGCwIABUAOzAEH/BvNNJo5CA8OAgsTAkoGDwxKAQBF1wENFgSDAgwsAUAXzAENBhxOAIW/AggIWpXU6T7/CAwQzczMPQZJDH7/DAhWAAAgwfIIDAYBCQI69AgWBv8MDhAAAIBP/wwIfAAAgA8GDxACCGcMfsEMDkqBDBJKCgBL1QcNIiQMAEvVCQ0iJAAABtSAFAIACgAB1QYPAgAAAAHUgBgCAAZ9dtUBD/wDX/NuPAuBAn4HAAHVChMCAAt/En4BjgCHAVUCfgYATtUGDWYC/w4UEAAAgDeAEhJMAIAHvwcVDgJqAIjUCP8BAGACAAAKAGrV/wwCAO++rd4JAGLXARMCAAFADswFB/wbzTSaOQcRDgIGFQpKCQ8MSgUARdcFDQYEgwoMLAVAF8wFDRYcgP+FvwGEAJAAADTYAgUAAAAGDEp/wIy/AACKv78MDDaCDAw0AADY2AYAAAZ/wIy/AACKvwYLCjpy/4K/AgAI9AAAAPoCAG/XBgwBBIACBn6AA4e+BAD/1oIEAgB/wIy/BGoP1wAIAgABCgpQfgOAvgCAcNwEAX0AgACkfQcAiL8X+AS5BoKAjwQCAH4CAACAAwEBggCAcNwDAAAAAACBvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/AACfvwAAn78AAJ+/")
REF = base64.b64decode("OYDSCkf5WBOoZLv8jpMGX7S1fM1rnJIp7Omq+vCnp+K6guZBqrPAgLOAcbRhkiG4bpyw/ovDtiul2J4DYYqumzTXquKf5txzUPRJO56fee04x88YfMb2edQU17qAoU0KQo4RAsoCeY82/tq6NJTBQGd53P8/GxlvslnB3Ko91qfPlCwlCo6ZHL1vzAKQMQryxTQXdOjsnE6lXLchwynMOgLgJoaC/uiuasNElQ3nQndJE5ZlJ2/i6V7OHQTLHS4x/MEv121vFkIoB5RVakASYijWTLh6/8M2mKOct8OuoMR+XuIiG+t+ohg8jg5o8FTIR7P3j2ScZlxSchbedr3USg==")       # resposta certa de um grupo (256 bytes)
RSRC1, RSRC2 = 0x60AF0041, 0x8C | (1 << 15)     # 1 << 15: 512 bytes de LDS
NOVOS = {(0, 1, 3), (1, 1, 3)}          # (SE, SA, WGP) que vinham desligados
MAX_GRUPOS = 65536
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


def ok(r, nome):
    if r:
        sys.exit("%s falhou (%d). Tire foto desta mensagem." % (nome, r))


def pkt(op, *dados):
    return [(3 << 30) | ((len(dados) - 1) << 16) | (op << 8) | 2] + list(dados)


def sh(reg, *valores):
    return pkt(0x76, reg, *valores)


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
        self.dev, self.ctx, self.lista = C.c_void_p(), C.c_void_p(), C.c_void_p()
        ok(l.amdgpu_device_initialize(self.fd, C.byref(a), C.byref(b), C.byref(self.dev)), "abrir GPU")
        ok(l.amdgpu_cs_ctx_create(self.dev, C.byref(self.ctx)), "criar contexto")
        self.bos = []
        self.cmd, self.cmd_va = self.buffer(4096)
        cod, self.cod_va = self.buffer(8192)
        arg, self.arg_va = self.buffer(4096)
        self.saida, saida_va = self.buffer(MAX_GRUPOS * 256)
        self.ids, ids_va = self.buffer(MAX_GRUPOS * 4)
        C.memmove(cod, SHADER, len(SHADER))
        C.memmove(arg, struct.pack("<QQ", saida_va, ids_va), 16)
        bos = (C.c_void_p * len(self.bos))(*self.bos)
        ok(l.amdgpu_bo_list_create(self.dev, len(self.bos), bos, None, C.byref(self.lista)), "lista")

    def buffer(self, tam):
        bo, va, vh, cpu = C.c_void_p(), C.c_uint64(), C.c_void_p(), C.c_void_p()
        req = BoReq(tam, 4096, GTT, 0)
        ok(self.l.amdgpu_bo_alloc(self.dev, C.byref(req), C.byref(bo)), "reservar memoria")
        ok(self.l.amdgpu_va_range_alloc(self.dev, 0, tam, 4096, 0, C.byref(va), C.byref(vh), 0), "endereco")
        ok(self.l.amdgpu_bo_va_op(bo, 0, tam, va.value, 0, 1), "mapear na GPU")
        ok(self.l.amdgpu_bo_cpu_map(bo, C.byref(cpu)), "mapear na CPU")
        C.memset(cpu.value, 0, tam)
        self.bos.append(bo.value)
        return cpu.value, va.value

    def rodar(self, grupos, blocos):
        """Roda nos blocos (SE, SA, WGP) pedidos; devolve segundos e erros por bloco."""
        masc = [0, 0]
        for se, sa, w in blocos:
            masc[se] |= 3 << (w * 2 + sa * 16)
        C.memset(self.saida, 0xEE, grupos * 256)
        C.memset(self.ids, 0xEE, grupos * 4)
        p = pkt(0x58, 0, 0xFFFFFFFF, 0xFFFFFF, 0, 0, 0xA, 0xC3B1)       # limpa caches
        p += sh(0x204, 0, 0, 0) + sh(0x207, 64, 1, 1)
        p += sh(0x20C, (self.cod_va >> 8) & 0xFFFFFFFF, self.cod_va >> 40)
        p += sh(0x210, 0, 0) + sh(0x212, RSRC1, RSRC2) + sh(0x215, 0)
        p += sh(0x216, *masc) + sh(0x218, 0) + sh(0x219, 0, 0)
        p += sh(0x222, 0) + sh(0x224, 0, 0, 0, 0) + sh(0x228, 0)
        p += sh(0x240, 0, 0, 0, 0, self.arg_va & 0xFFFFFFFF, self.arg_va >> 32)
        p += pkt(0x15, grupos, 1, 1, 0x8045)
        while len(p) & 7:
            p.append(0xFFFF1000)
        C.memmove(self.cmd, struct.pack("<%dI" % len(p), *p), len(p) * 4)
        ib = Ib(0, self.cmd_va, len(p))
        req = Req(ip=IP_COMPUTE, bos=self.lista, nibs=1, ibs=C.pointer(ib))
        t = time.perf_counter()
        ok(self.l.amdgpu_cs_submit(self.ctx, 0, C.byref(req), 1), "enviar trabalho")
        f, fim = Fence(self.ctx, IP_COMPUTE, 0, 0, req.seq), C.c_uint32()
        r = self.l.amdgpu_cs_query_fence_status(C.byref(f), 8 * 10**9, 0, C.byref(fim))
        t = time.perf_counter() - t
        if r or not fim.value:
            print("\nTRAVOU em %s. Tire uma foto e desligue o PC no botao." % sorted(blocos)[:4], flush=True)
            os._exit(1)
        dados = C.string_at(self.saida, grupos * 256)
        ids = struct.unpack("<%dI" % grupos, C.string_at(self.ids, grupos * 4))
        usados = {((i >> 18) & 3, (i >> 16) & 1, (i >> 10) & 15) for i in set(ids)}
        erros = {}
        if dados != REF * grupos:
            for g in range(grupos):
                if dados[g * 256:g * 256 + 256] != REF:
                    i = ids[g]
                    b = ((i >> 18) & 3, (i >> 16) & 1, (i >> 10) & 15)
                    erros[b] = erros.get(b, 0) + 1
        return t, erros, usados


def sensor(pci, nome, div):
    try:
        with open(glob.glob(pci + "/hwmon/hwmon*/" + nome)[0]) as f:
            return int(f.read()) // div
    except (OSError, IndexError, ValueError):
        return -1


def main():
    if os.geteuid() != 0:
        sys.exit("Rode como root.")
    base = achar_placa()
    if not base:
        sys.exit("Driver amdgpu nao carregado. Rode antes o ligar_shaders.py.")
    pci = [d for d in glob.glob("/sys/bus/pci/devices/*")
           if open(d + "/device").read().strip() == DEVICE_ID][0]
    with open(base + "/amdgpu_gfxoff", "r+b", buffering=0) as g:
        g.write(b"\0\0\0\0")
        fd = os.open(base + "/amdgpu_regs", os.O_RDONLY)
        cortes = [ler(fd, GC_SEG0 + 0x1010, se, sa) for se in range(NUM_SE) for sa in range(NUM_SA)]
        os.close(fd)
        g.write(b"\1\0\0\0")
    if any(cortes):
        sys.exit("O corte ainda esta ativo. Rode antes o ligar_shaders.py.")

    gpu = Gpu(glob.glob(pci + "/drm/renderD*")[0].replace(pci + "/drm", "/dev/dri"))
    todos = {(se, sa, w) for se in range(NUM_SE) for sa in range(NUM_SA) for w in range(WGP_POR_SA)}
    ruins = set()

    print("1) Um bloco por vez (antigos primeiro)")
    for b in sorted(todos - NOVOS) + sorted(NOVOS):
        n = err = 0
        lugar = True
        for _ in range(10):
            _, e, usados = gpu.rodar(4096, {b})
            n, err, lugar = n + 4096, err + sum(e.values()), lugar and usados == {b}
        if err or not lugar:
            ruins.add(b)
        print("  SE%d SA%d WGP%d %s  %d grupos, %d errados%s" % (
            b + ("NOVO  " if b in NOVOS else "antigo", n, err,
                 "" if lugar else "  RODOU EM OUTRO BLOCO: %s" % sorted(usados))), flush=True)
    if ruins:
        sys.exit("\nTem bloco com problema: %s. Parei aqui. Tire uma foto." % sorted(ruins))

    print("2) Velocidade")
    tempos = {28: [], 32: []}
    for _ in range(12):
        for n, blocos in ((28, todos - NOVOS), (32, todos)):
            t, e, _ = gpu.rodar(MAX_GRUPOS, blocos)
            tempos[n].append(t)
            if e:
                sys.exit("Erro de calculo com %d CUs: %s. Tire uma foto." % (n, e))
    a, b = (sorted(tempos[n])[6] * 1000 for n in (28, 32))
    print("  28 CUs: %.1f ms   32 CUs: %.1f ms   ganho: %+.1f%%" % (a, b, (a / b - 1) * 100), flush=True)

    print("3) Tudo junto por 45 segundos")
    fim, n, total, quente = time.time() + 45, 0, {}, 0
    while time.time() < fim:
        _, e, _ = gpu.rodar(MAX_GRUPOS, todos)
        n += 1
        for k, v in e.items():
            total[k] = total.get(k, 0) + v
        quente = max(quente, sensor(pci, "temp2_input", 1000))
        if quente >= TEMP_MAX:
            print("  Parei: hotspot em %d C" % quente)
            break
    print("  %d rodadas, grupos errados: %s, hotspot max %d C, %d W" % (
        n, total or 0, quente, sensor(pci, "power1_average", 10**6)))
    print("\n%s\nTire uma foto desta tela." % (
        "TEVE ERRO DE CALCULO" if total else "PASSOU: os 32 CUs calcularam tudo certo"))


if __name__ == "__main__":
    main()
