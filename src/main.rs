//! Limpa o corte de WGPs da RX 6600 (Navi 23) e abre o Windows.
//!
//! Roda como programa UEFI, antes do Windows. So escreve no registrador
//! GC_USER_SHADER_ARRAY_CONFIG (volatil): nada vai para a BIOS da placa, para a
//! NVRAM da placa-mae ou para o disco. Desligar o PC desfaz.
#![cfg_attr(target_os = "uefi", no_std, no_main)]
#![cfg_attr(not(target_os = "uefi"), allow(dead_code))]

mod gpu;
#[cfg(target_os = "uefi")]
mod uefi;

#[cfg(not(target_os = "uefi"))]
fn main() {
    println!("Compile com --target x86_64-unknown-uefi");
}
