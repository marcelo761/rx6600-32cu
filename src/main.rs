//! Clears the WGP cut of the RX 6600 (Navi 23) and starts Windows.
//!
//! Runs as a UEFI program, before Windows. It only writes to the volatile register
//! GC_USER_SHADER_ARRAY_CONFIG: nothing goes to the card's VBIOS, to the motherboard's
//! NVRAM or to the disk. Powering off undoes it.
#![cfg_attr(target_os = "uefi", no_std, no_main)]
#![cfg_attr(not(target_os = "uefi"), allow(dead_code))]

mod gpu;
#[cfg(target_os = "uefi")]
mod uefi;

#[cfg(not(target_os = "uefi"))]
fn main() {
    println!("Build with --target x86_64-unknown-uefi");
}
