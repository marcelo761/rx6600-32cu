//! Parte UEFI: acha a placa, mostra o resultado e abre o iniciador do Windows.
use crate::gpu::{self, Erro, Regs};
use core::ffi::c_void;
use core::fmt::{self, Write};
use core::ptr::{null, null_mut, read_unaligned, read_volatile, write_volatile};

type Handle = *mut c_void;
type Status = usize;
#[repr(C)]
struct Guid(u32, u16, u16, [u8; 8]);

const PCI_IO: Guid = Guid(0x4cf5b200, 0x68b8, 0x4ca5, [0x9e, 0xec, 0xb2, 0x3e, 0x3f, 0x50, 0x02, 0x9a]);
const FS: Guid = Guid(0x964e5b22, 0x6459, 0x11d2, [0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b]);
const DEV_PATH: Guid = Guid(0x09576e91, 0x6d3f, 0x11d2, [0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b]);

const VENDOR_DEVICE: u32 = 0x73FF_1002;
const WINDOWS: &str = "\\EFI\\Microsoft\\Boot\\bootmgfw.efi";
const ESC: u16 = 0x17;
#[cfg(not(feature = "auto"))]
const ENTER: u16 = 0x0D;

/// Deslocamentos das funcoes nas tabelas (UEFI 2.x, 64 bits).
mod desl {
    pub const ST_CONIN: usize = 48;
    pub const ST_CONOUT: usize = 64;
    pub const ST_BOOT: usize = 96;
    pub const BS_ALLOCATE_POOL: usize = 64;
    pub const BS_HANDLE_PROTOCOL: usize = 152;
    pub const BS_LOAD_IMAGE: usize = 200;
    pub const BS_START_IMAGE: usize = 208;
    pub const BS_STALL: usize = 248;
    pub const BS_SET_WATCHDOG: usize = 256;
    pub const BS_CONNECT_CONTROLLER: usize = 264;
    pub const BS_LOCATE_HANDLE_BUFFER: usize = 312;
    pub const IN_READ_KEY: usize = 8;
    pub const OUT_STRING: usize = 8;
    pub const PCI_CFG_READ: usize = 48;
    pub const FS_OPEN_VOLUME: usize = 8;
    pub const FILE_OPEN: usize = 8;
    pub const FILE_CLOSE: usize = 16;
}

/// Le o campo de uma tabela UEFI e o converte para o tipo pedido.
unsafe fn campo<T: Copy>(tabela: *const c_void, desl: usize) -> T {
    ((tabela as *const u8).add(desl) as *const T).read()
}

struct Efi {
    entrada: *const c_void,
    saida: *const c_void,
    boot: *const c_void,
}

impl Write for Efi {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        let f: extern "efiapi" fn(*const c_void, *const u16) -> Status =
            unsafe { campo(self.saida, desl::OUT_STRING) };
        for c in s.encode_utf16() {
            if c == b'\n' as u16 {
                f(self.saida, [b'\r' as u16, 0].as_ptr());
            }
            f(self.saida, [c, 0].as_ptr());
        }
        Ok(())
    }
}

impl Efi {
    fn esperar(&self, micros: usize) {
        let f: extern "efiapi" fn(usize) -> Status = unsafe { campo(self.boot, desl::BS_STALL) };
        f(micros);
    }

    #[cfg(not(feature = "auto"))]
    /// Espera uma tecla e devolve (codigo especial, caractere).
    fn tecla(&self) -> (u16, u16) {
        let f: extern "efiapi" fn(*const c_void, *mut [u16; 2]) -> Status =
            unsafe { campo(self.entrada, desl::IN_READ_KEY) };
        loop {
            let mut t = [0u16; 2];
            if f(self.entrada, &mut t) == 0 {
                return (t[0], t[1]);
            }
            self.esperar(20_000);
        }
    }

    #[cfg(not(feature = "auto"))]
    fn descartar_teclas(&self) {
        let f: extern "efiapi" fn(*const c_void, *mut [u16; 2]) -> Status =
            unsafe { campo(self.entrada, desl::IN_READ_KEY) };
        let mut t = [0u16; 2];
        for _ in 0..64 {
            if f(self.entrada, &mut t) != 0 {
                break;
            }
        }
    }

    /// ESC ja estava no teclado? Nao espera.
    #[cfg(feature = "auto")]
    fn esc_apertado(&self) -> bool {
        let f: extern "efiapi" fn(*const c_void, *mut [u16; 2]) -> Status =
            unsafe { campo(self.entrada, desl::IN_READ_KEY) };
        let (mut t, mut achou) = ([0u16; 2], false);
        for _ in 0..64 {
            if f(self.entrada, &mut t) != 0 {
                break;
            }
            achou |= t[0] == ESC;
        }
        achou
    }

    /// Lista os handles; `None` lista todos os do sistema.
    fn handles(&self, proto: Option<&Guid>) -> &'static [Handle] {
        let f: extern "efiapi" fn(u32, *const Guid, *const c_void, *mut usize, *mut *const Handle) -> Status =
            unsafe { campo(self.boot, desl::BS_LOCATE_HANDLE_BUFFER) };
        let (mut n, mut p) = (0usize, null());
        let (tipo, guid) = match proto {
            Some(g) => (2, g as *const Guid),
            None => (0, null()),
        };
        if f(tipo, guid, null(), &mut n, &mut p) != 0 || p.is_null() {
            return &[];
        }
        unsafe { core::slice::from_raw_parts(p, n) }
    }

    fn protocolo(&self, h: Handle, g: &Guid) -> Option<*const c_void> {
        let f: extern "efiapi" fn(Handle, *const Guid, *mut *const c_void) -> Status =
            unsafe { campo(self.boot, desl::BS_HANDLE_PROTOCOL) };
        let mut p = null();
        (f(h, g, &mut p) == 0 && !p.is_null()).then_some(p)
    }

    /// Acha a RX 6600 e devolve o endereco da BAR5 (registradores).
    fn placa(&self) -> Result<Mmio, &'static str> {
        let mut achada = None;
        for &h in self.handles(Some(&PCI_IO)) {
            let Some(pci) = self.protocolo(h, &PCI_IO) else { continue };
            let ler: extern "efiapi" fn(*const c_void, u32, u32, usize, *mut u32) -> Status =
                unsafe { campo(pci, desl::PCI_CFG_READ) };
            let cfg = |off: u32| {
                let mut v = 0u32;
                (ler(pci, 2, off, 1, &mut v) == 0).then_some(v)
            };
            if cfg(0) != Some(VENDOR_DEVICE) {
                continue;
            }
            if achada.is_some() {
                return Err("Achei mais de uma RX 6600.");
            }
            let (Some(cmd), Some(bar)) = (cfg(4), cfg(0x24)) else {
                return Err("Nao consegui ler a configuracao da placa.");
            };
            // Memoria ligada, BAR de memoria de 32 bits e com endereco valido.
            if cmd & 2 == 0 || bar & 7 != 0 || bar & !0xF == 0 || bar == u32::MAX {
                return Err("A area de registradores da placa nao esta acessivel.");
            }
            achada = Some(Mmio((bar & !0xF) as usize as *mut u32));
        }
        achada.ok_or("Nao achei a RX 6600.")
    }

    fn tem_windows(&self, h: Handle) -> bool {
        let Some(fs) = self.protocolo(h, &FS) else { return false };
        let abrir_vol: extern "efiapi" fn(*const c_void, *mut *const c_void) -> Status =
            unsafe { campo(fs, desl::FS_OPEN_VOLUME) };
        let mut raiz = null();
        if abrir_vol(fs, &mut raiz) != 0 || raiz.is_null() {
            return false;
        }
        let abrir: extern "efiapi" fn(*const c_void, *mut *const c_void, *const u16, u64, u64) -> Status =
            unsafe { campo(raiz, desl::FILE_OPEN) };
        let mut arq = null();
        let ok = abrir(raiz, &mut arq, utf16(WINDOWS).as_ptr(), 1, 0) == 0; // so leitura
        for f in [arq, raiz] {
            if !f.is_null() && (ok || f == raiz) {
                let fechar: extern "efiapi" fn(*const c_void) -> Status =
                    unsafe { campo(f, desl::FILE_CLOSE) };
                fechar(f);
            }
        }
        ok
    }

    /// Devolve a unica particao com o iniciador do Windows.
    fn achar_windows(&self) -> Result<Handle, &'static str> {
        for tentativa in 0..2 {
            let mut achada: Handle = null_mut();
            for &h in self.handles(Some(&FS)) {
                if self.tem_windows(h) {
                    if !achada.is_null() {
                        return Err("Achei mais de um Windows; nao sei qual abrir.");
                    }
                    achada = h;
                }
            }
            if !achada.is_null() {
                return Ok(achada);
            }
            if tentativa == 0 {
                // O firmware pode nao ter ligado todos os discos (RAID): liga agora.
                let ligar: extern "efiapi" fn(Handle, *const c_void, *const c_void, u8) -> Status =
                    unsafe { campo(self.boot, desl::BS_CONNECT_CONTROLLER) };
                for &h in self.handles(None) {
                    ligar(h, null(), null(), 1);
                }
            }
        }
        Err("Nao achei o iniciador do Windows.")
    }

    /// Carrega (sem executar) o iniciador do Windows.
    fn carregar_windows(&self, eu: Handle, particao: Handle) -> Result<Handle, &'static str> {
        let base = self.protocolo(particao, &DEV_PATH).ok_or("Particao sem caminho.")? as *const u8;
        let nome = utf16(WINDOWS);
        let tam_nome = (WINDOWS.len() + 1) * 2;
        unsafe {
            let mut n = 0; // tamanho do caminho da particao, sem o no final
            while *base.add(n) & 0x7F != 0x7F {
                let passo = read_unaligned(base.add(n + 2) as *const u16) as usize;
                if passo < 4 || n > 4096 {
                    return Err("Caminho da particao invalido.");
                }
                n += passo;
            }
            let alocar: extern "efiapi" fn(u32, usize, *mut *mut u8) -> Status =
                campo(self.boot, desl::BS_ALLOCATE_POOL);
            let mut p = null_mut();
            if alocar(2, n + 4 + tam_nome + 4, &mut p) != 0 || p.is_null() {
                return Err("Sem memoria.");
            }
            p.copy_from_nonoverlapping(base, n);
            let tam = ((4 + tam_nome) as u16).to_le_bytes();
            let no = p.add(n);
            no.copy_from_nonoverlapping([4, 4, tam[0], tam[1]].as_ptr(), 4); // no de arquivo
            no.add(4).copy_from_nonoverlapping(nome.as_ptr() as *const u8, tam_nome);
            no.add(4 + tam_nome).copy_from_nonoverlapping([0x7F, 0xFF, 4, 0].as_ptr(), 4); // fim

            let carregar: extern "efiapi" fn(u8, Handle, *const u8, *const c_void, usize, *mut Handle) -> Status =
                campo(self.boot, desl::BS_LOAD_IMAGE);
            let mut img = null_mut();
            if carregar(0, eu, p, null(), 0, &mut img) != 0 || img.is_null() {
                return Err("O firmware nao deixou carregar o iniciador do Windows.");
            }
            Ok(img)
        }
    }
}

fn utf16(s: &str) -> [u16; 64] {
    let mut v = [0u16; 64];
    for (d, c) in v[..63].iter_mut().zip(s.encode_utf16()) {
        *d = c;
    }
    v
}

struct Mmio(*mut u32);

impl Regs for Mmio {
    fn ler(&self, reg: usize) -> u32 {
        unsafe { read_volatile(self.0.add(reg)) }
    }
    fn escrever(&self, reg: usize, valor: u32) {
        unsafe { write_volatile(self.0.add(reg), valor) }
    }
}

#[cfg(not(feature = "auto"))]
fn executar(e: &mut Efi, eu: Handle) -> Result<(), &'static str> {
    // Prepara o Windows antes de tocar na placa.
    let particao = e.achar_windows()?;
    let windows = e.carregar_windows(eu, particao)?;
    let placa = e.placa()?;
    let _ = writeln!(e, "RX 6600 e Windows encontrados.\n");
    let _ = writeln!(e, "ENTER = ligar os 32 CUs e abrir o Windows");
    let _ = writeln!(e, "ESC   = sair sem mexer em nada\n");
    e.descartar_teclas();
    loop {
        match e.tecla() {
            (ESC, _) => return Err("Cancelado. Nada foi alterado."),
            (_, ENTER) => break,
            _ => {}
        }
    }
    match gpu::limpar(&placa) {
        Ok(()) => {}
        Err(Erro::Diferente { se, sa, cc, user }) => {
            let _ = writeln!(e, "SE{se} SA{sa}: CC {cc:#010x} USER {user:#010x}");
            return Err("A placa esta diferente do esperado. Nada foi alterado.");
        }
        Err(Erro::Bloqueado { se, sa, user }) => {
            let _ = writeln!(e, "SE{se} SA{sa}: USER ficou em {user:#010x}");
            return Err("A placa nao aceitou limpar o corte.");
        }
    }
    if !gpu::liberado(&placa) {
        gpu::restaurar(&placa);
        return Err("O corte voltou sozinho.");
    }
    let _ = writeln!(e, "32 CUs liberados. Abrindo o Windows...");
    e.esperar(2_000_000);
    let iniciar: extern "efiapi" fn(Handle, *mut usize, *mut *mut u16) -> Status =
        unsafe { campo(e.boot, desl::BS_START_IMAGE) };
    iniciar(windows, null_mut(), null_mut());
    gpu::restaurar(&placa);
    Err("O Windows nao abriu. O corte de fabrica foi devolvido.")
}

/// Versao instalada no disco: nao pergunta nem espera. Qualquer problema com a
/// placa abre o Windows normal, com 28 CUs. ESC ja apertado faz o mesmo.
#[cfg(feature = "auto")]
fn automatico(e: &mut Efi, eu: Handle) -> Status {
    // Erro devolvido ao firmware, que segue para a proxima opcao de boot.
    const FALHA: Status = 1 << 63 | 1;
    let windows = match e.achar_windows().and_then(|p| e.carregar_windows(eu, p)) {
        Ok(w) => w,
        Err(msg) => {
            let _ = writeln!(e, "RX 6600 32 CUs: {msg}");
            e.esperar(4_000_000);
            return FALHA;
        }
    };
    let mut alterada = None;
    if !e.esc_apertado() {
        let res = e.placa().and_then(|p| match gpu::limpar(&p) {
            Ok(()) if gpu::liberado(&p) => Ok(p),
            Ok(()) => {
                gpu::restaurar(&p);
                Err("o corte voltou sozinho.")
            }
            Err(Erro::Diferente { .. }) => Err("placa diferente do esperado."),
            Err(Erro::Bloqueado { .. }) => Err("a placa nao aceitou limpar o corte."),
        });
        match res {
            Ok(p) => alterada = Some(p),
            Err(msg) => {
                let _ = writeln!(e, "RX 6600 32 CUs: {msg} Abrindo o Windows normal.");
                e.esperar(3_000_000);
            }
        }
    }
    let iniciar: extern "efiapi" fn(Handle, *mut usize, *mut *mut u16) -> Status =
        unsafe { campo(e.boot, desl::BS_START_IMAGE) };
    iniciar(windows, null_mut(), null_mut());
    if let Some(p) = alterada {
        gpu::restaurar(&p);
    }
    FALHA
}

#[no_mangle]
extern "efiapi" fn efi_main(eu: Handle, st: *const c_void) -> Status {
    // Uma leitura qualquer, para o compilador nao descartar o enchimento.
    unsafe { read_volatile(&ENCHIMENTO[st as usize % ENCHIMENTO.len()]) };
    let mut e = unsafe {
        Efi {
            entrada: campo(st, desl::ST_CONIN),
            saida: campo(st, desl::ST_CONOUT),
            boot: campo(st, desl::ST_BOOT),
        }
    };
    // Sem isto o firmware reinicia o PC sozinho depois de 5 minutos parado.
    let vigia: extern "efiapi" fn(usize, u64, usize, *const u16) -> Status =
        unsafe { campo(e.boot, desl::BS_SET_WATCHDOG) };
    vigia(0, 0, 0, null());

    #[cfg(feature = "auto")]
    return automatico(&mut e, eu);
    #[cfg(not(feature = "auto"))]
    {
        let _ = writeln!(e, "\n=== RX 6600: 32 CUs (nada e gravado) ===\n");
        if let Err(msg) = executar(&mut e, eu) {
            let _ = writeln!(e, "\n{msg}\nAperte uma tecla para voltar.");
            e.descartar_teclas();
            e.tecla();
        }
        0
    }
}

#[panic_handler]
fn panico(_: &core::panic::PanicInfo) -> ! {
    loop {
        unsafe { core::arch::asm!("hlt") }
    }
}

// Guid precisa ter o formato C de 16 bytes: 4 + 2 + 2 + 8.
const _: () = assert!(core::mem::size_of::<Guid>() == 16);

/// O Ventoy esconde do menu arquivos menores que 32 KB; isto so aumenta o tamanho.
static ENCHIMENTO: [u8; 64 * 1024] = [0xAA; 64 * 1024];
