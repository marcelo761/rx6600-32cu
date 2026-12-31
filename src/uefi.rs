//! UEFI side: finds the card, shows the result and starts the Windows boot manager.
use crate::gpu::{self, Error, Regs};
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

/// Function offsets inside the UEFI tables (UEFI 2.x, 64-bit).
mod offs {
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

/// Reads a field of a UEFI table as the requested type.
unsafe fn field<T: Copy>(table: *const c_void, offset: usize) -> T {
    ((table as *const u8).add(offset) as *const T).read()
}

struct Efi {
    input: *const c_void,
    output: *const c_void,
    boot: *const c_void,
}

impl Write for Efi {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        let f: extern "efiapi" fn(*const c_void, *const u16) -> Status =
            unsafe { field(self.output, offs::OUT_STRING) };
        for c in s.encode_utf16() {
            if c == b'\n' as u16 {
                f(self.output, [b'\r' as u16, 0].as_ptr());
            }
            f(self.output, [c, 0].as_ptr());
        }
        Ok(())
    }
}

impl Efi {
    fn sleep(&self, micros: usize) {
        let f: extern "efiapi" fn(usize) -> Status = unsafe { field(self.boot, offs::BS_STALL) };
        f(micros);
    }

    /// Reads one key without waiting: (scan code, character).
    fn poll_key(&self) -> Option<(u16, u16)> {
        let f: extern "efiapi" fn(*const c_void, *mut [u16; 2]) -> Status =
            unsafe { field(self.input, offs::IN_READ_KEY) };
        let mut k = [0u16; 2];
        (f(self.input, &mut k) == 0).then_some((k[0], k[1]))
    }

    #[cfg(not(feature = "auto"))]
    fn wait_key(&self) -> (u16, u16) {
        loop {
            if let Some(k) = self.poll_key() {
                return k;
            }
            self.sleep(20_000);
        }
    }

    /// Empties the keyboard buffer and tells whether ESC was in it.
    fn drain_keys(&self) -> bool {
        let mut esc = false;
        for _ in 0..64 {
            match self.poll_key() {
                Some((scan, _)) => esc |= scan == ESC,
                None => break,
            }
        }
        esc
    }

    /// Lists handles; `None` lists every handle in the system.
    fn handles(&self, proto: Option<&Guid>) -> &'static [Handle] {
        let f: extern "efiapi" fn(u32, *const Guid, *const c_void, *mut usize, *mut *const Handle) -> Status =
            unsafe { field(self.boot, offs::BS_LOCATE_HANDLE_BUFFER) };
        let (mut n, mut p) = (0usize, null());
        let (kind, guid) = match proto {
            Some(g) => (2, g as *const Guid),
            None => (0, null()),
        };
        if f(kind, guid, null(), &mut n, &mut p) != 0 || p.is_null() {
            return &[];
        }
        unsafe { core::slice::from_raw_parts(p, n) }
    }

    fn protocol(&self, h: Handle, g: &Guid) -> Option<*const c_void> {
        let f: extern "efiapi" fn(Handle, *const Guid, *mut *const c_void) -> Status =
            unsafe { field(self.boot, offs::BS_HANDLE_PROTOCOL) };
        let mut p = null();
        (f(h, g, &mut p) == 0 && !p.is_null()).then_some(p)
    }

    /// Finds the RX 6600 and returns the address of BAR5 (registers).
    fn card(&self) -> Result<Mmio, &'static str> {
        let mut found = None;
        for &h in self.handles(Some(&PCI_IO)) {
            let Some(pci) = self.protocol(h, &PCI_IO) else { continue };
            let read: extern "efiapi" fn(*const c_void, u32, u32, usize, *mut u32) -> Status =
                unsafe { field(pci, offs::PCI_CFG_READ) };
            let cfg = |off: u32| {
                let mut v = 0u32;
                (read(pci, 2, off, 1, &mut v) == 0).then_some(v)
            };
            if cfg(0) != Some(VENDOR_DEVICE) {
                continue;
            }
            if found.is_some() {
                return Err("More than one RX 6600 found.");
            }
            let (Some(cmd), Some(bar)) = (cfg(4), cfg(0x24)) else {
                return Err("Could not read the card's configuration.");
            };
            // Memory decoding on, 32-bit memory BAR and a valid address.
            if cmd & 2 == 0 || bar & 7 != 0 || bar & !0xF == 0 || bar == u32::MAX {
                return Err("The card's registers are not accessible.");
            }
            found = Some(Mmio((bar & !0xF) as usize as *mut u32));
        }
        found.ok_or("RX 6600 not found.")
    }

    fn has_windows(&self, h: Handle) -> bool {
        let Some(fs) = self.protocol(h, &FS) else { return false };
        let open_volume: extern "efiapi" fn(*const c_void, *mut *const c_void) -> Status =
            unsafe { field(fs, offs::FS_OPEN_VOLUME) };
        let mut root = null();
        if open_volume(fs, &mut root) != 0 || root.is_null() {
            return false;
        }
        let open: extern "efiapi" fn(*const c_void, *mut *const c_void, *const u16, u64, u64) -> Status =
            unsafe { field(root, offs::FILE_OPEN) };
        let mut file = null();
        let ok = open(root, &mut file, utf16(WINDOWS).as_ptr(), 1, 0) == 0; // read-only
        for f in [file, root] {
            if !f.is_null() && (ok || f == root) {
                let close: extern "efiapi" fn(*const c_void) -> Status =
                    unsafe { field(f, offs::FILE_CLOSE) };
                close(f);
            }
        }
        ok
    }

    /// Returns the only partition that holds the Windows boot manager.
    fn find_windows(&self) -> Result<Handle, &'static str> {
        for attempt in 0..2 {
            let mut found: Handle = null_mut();
            for &h in self.handles(Some(&FS)) {
                if self.has_windows(h) {
                    if !found.is_null() {
                        return Err("More than one Windows found; not sure which one to start.");
                    }
                    found = h;
                }
            }
            if !found.is_null() {
                return Ok(found);
            }
            if attempt == 0 {
                // The firmware may not have connected every disk (RAID): do it now.
                let connect: extern "efiapi" fn(Handle, *const c_void, *const c_void, u8) -> Status =
                    unsafe { field(self.boot, offs::BS_CONNECT_CONTROLLER) };
                for &h in self.handles(None) {
                    connect(h, null(), null(), 1);
                }
            }
        }
        Err("Windows boot manager not found.")
    }

    /// Loads (without running) the Windows boot manager.
    fn load_windows(&self, me: Handle, partition: Handle) -> Result<Handle, &'static str> {
        let base = self.protocol(partition, &DEV_PATH).ok_or("Partition without a device path.")? as *const u8;
        let name = utf16(WINDOWS);
        let name_size = (WINDOWS.len() + 1) * 2;
        unsafe {
            let mut n = 0; // size of the partition's path, without the end node
            while *base.add(n) & 0x7F != 0x7F {
                let step = read_unaligned(base.add(n + 2) as *const u16) as usize;
                if step < 4 || n > 4096 {
                    return Err("Invalid partition device path.");
                }
                n += step;
            }
            let allocate: extern "efiapi" fn(u32, usize, *mut *mut u8) -> Status =
                field(self.boot, offs::BS_ALLOCATE_POOL);
            let mut p = null_mut();
            if allocate(2, n + 4 + name_size + 4, &mut p) != 0 || p.is_null() {
                return Err("Out of memory.");
            }
            p.copy_from_nonoverlapping(base, n);
            let size = ((4 + name_size) as u16).to_le_bytes();
            let node = p.add(n);
            node.copy_from_nonoverlapping([4, 4, size[0], size[1]].as_ptr(), 4); // file path node
            node.add(4).copy_from_nonoverlapping(name.as_ptr() as *const u8, name_size);
            node.add(4 + name_size).copy_from_nonoverlapping([0x7F, 0xFF, 4, 0].as_ptr(), 4); // end

            let load: extern "efiapi" fn(u8, Handle, *const u8, *const c_void, usize, *mut Handle) -> Status =
                field(self.boot, offs::BS_LOAD_IMAGE);
            let mut img = null_mut();
            if load(0, me, p, null(), 0, &mut img) != 0 || img.is_null() {
                return Err("The firmware refused to load the Windows boot manager.");
            }
            Ok(img)
        }
    }

    /// Runs an already loaded image. Only returns if it fails.
    fn start(&self, image: Handle) {
        let f: extern "efiapi" fn(Handle, *mut usize, *mut *mut u16) -> Status =
            unsafe { field(self.boot, offs::BS_START_IMAGE) };
        f(image, null_mut(), null_mut());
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
    fn read(&self, reg: usize) -> u32 {
        unsafe { read_volatile(self.0.add(reg)) }
    }
    fn write(&self, reg: usize, value: u32) {
        unsafe { write_volatile(self.0.add(reg), value) }
    }
}

/// Interactive version, for the USB drive.
#[cfg(not(feature = "auto"))]
fn interactive(e: &mut Efi, me: Handle) -> Result<(), &'static str> {
    // Get Windows ready before touching the card.
    let partition = e.find_windows()?;
    let windows = e.load_windows(me, partition)?;
    let card = e.card()?;
    let _ = writeln!(e, "RX 6600 and Windows found.\n");
    let _ = writeln!(e, "ENTER = enable the 32 CUs and start Windows");
    let _ = writeln!(e, "ESC   = quit without changing anything\n");
    e.drain_keys();
    loop {
        match e.wait_key() {
            (ESC, _) => return Err("Cancelled. Nothing was changed."),
            (_, ENTER) => break,
            _ => {}
        }
    }
    match gpu::unlock(&card) {
        Ok(()) => {}
        Err(Error::Unexpected { se, sa, cc, user }) => {
            let _ = writeln!(e, "SE{se} SA{sa}: CC {cc:#010x} USER {user:#010x}");
            return Err("The card is not in the expected state. Nothing was changed.");
        }
        Err(Error::Blocked { se, sa, user }) => {
            let _ = writeln!(e, "SE{se} SA{sa}: USER stayed at {user:#010x}");
            return Err("The card did not accept the change.");
        }
    }
    if !gpu::unlocked(&card) {
        gpu::restore(&card);
        return Err("The cut came back on its own.");
    }
    let _ = writeln!(e, "32 CUs enabled. Starting Windows...");
    e.sleep(2_000_000);
    e.start(windows);
    gpu::restore(&card);
    Err("Windows did not start. The stock configuration was restored.")
}

/// Version installed to disk: it does not ask or wait. Any problem with the card starts
/// normal Windows, with 28 CUs. ESC already pressed does the same.
#[cfg(feature = "auto")]
fn automatic(e: &mut Efi, me: Handle) -> Status {
    // Error returned to the firmware, which moves on to the next boot option.
    const FAILED: Status = 1 << 63 | 1;
    let windows = match e.find_windows().and_then(|p| e.load_windows(me, p)) {
        Ok(w) => w,
        Err(msg) => {
            let _ = writeln!(e, "RX 6600 32 CUs: {msg}");
            e.sleep(4_000_000);
            return FAILED;
        }
    };
    let mut changed = None;
    if !e.drain_keys() {
        let res = e.card().and_then(|c| match gpu::unlock(&c) {
            Ok(()) if gpu::unlocked(&c) => Ok(c),
            Ok(()) => {
                gpu::restore(&c);
                Err("the cut came back on its own.")
            }
            Err(Error::Unexpected { .. }) => Err("the card is not in the expected state."),
            Err(Error::Blocked { .. }) => Err("the card did not accept the change."),
        });
        match res {
            Ok(c) => changed = Some(c),
            Err(msg) => {
                let _ = writeln!(e, "RX 6600 32 CUs: {msg} Starting normal Windows.");
                e.sleep(3_000_000);
            }
        }
    }
    e.start(windows);
    if let Some(c) = changed {
        gpu::restore(&c);
    }
    FAILED
}

#[no_mangle]
extern "efiapi" fn efi_main(me: Handle, st: *const c_void) -> Status {
    // Any read will do, so that the compiler does not drop the padding.
    unsafe { read_volatile(&PADDING[st as usize % PADDING.len()]) };
    let mut e = unsafe {
        Efi {
            input: field(st, offs::ST_CONIN),
            output: field(st, offs::ST_CONOUT),
            boot: field(st, offs::ST_BOOT),
        }
    };
    // Without this the firmware reboots the PC by itself after 5 idle minutes.
    let watchdog: extern "efiapi" fn(usize, u64, usize, *const u16) -> Status =
        unsafe { field(e.boot, offs::BS_SET_WATCHDOG) };
    watchdog(0, 0, 0, null());

    #[cfg(feature = "auto")]
    return automatic(&mut e, me);
    #[cfg(not(feature = "auto"))]
    {
        let _ = writeln!(e, "\n=== RX 6600: 32 CUs (nothing is flashed) ===\n");
        if let Err(msg) = interactive(&mut e, me) {
            let _ = writeln!(e, "\n{msg}\nPress any key to go back.");
            e.drain_keys();
            e.wait_key();
        }
        0
    }
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {
        unsafe { core::arch::asm!("hlt") }
    }
}

// Guid must have the 16-byte C layout: 4 + 2 + 2 + 8.
const _: () = assert!(core::mem::size_of::<Guid>() == 16);

/// Ventoy hides files smaller than 32 KB from its menu; this only makes the file bigger.
static PADDING: [u8; 64 * 1024] = [0xAA; 64 * 1024];
