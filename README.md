# RX 6600 with 32 CUs (2048 shaders)

A small UEFI program that re-enables the 4 disabled compute units on an RX 6600 before
Windows starts. Nothing is flashed to the card: powering off undoes it.

**1st place out of 22 on HWBOT** for the Radeon RX 6600 in Unigine Superposition 1080p
Xtreme: **5882 points** on stock air cooling (31 Dec 2026), submitted with the shaders
declared as unlocked. See [BENCHMARKS.md](BENCHMARKS.md).

> **Tested on ONE card only** (ASRock RX 6600, VBIOS 020.003.000.030.800301, Adrenalin
> 26.12.1). On yours, the 4 CUs may be fused off or defective. This can cause a black
> screen, crashes, wrong calculations or loss of unsaved work. Use at your own risk, with
> no warranty of any kind.

## How it works

On this card (Navi 23, `1002:73FF`) the 4 missing CUs are not disabled by the fuse
register. `CC_GC_SHADER_ARRAY_CONFIG` reports all 32 CUs as available. They are turned off
at power-on through `GC_USER_SHADER_ARRAY_CONFIG`, which the Linux amdgpu driver calls the
"vbios setting".

The program:

1. Checks that the card is an RX 6600 and that both registers hold the expected values.
2. Clears `GC_USER_SHADER_ARRAY_CONFIG`.
3. Boots Windows normally.

It does not modify the VBIOS, the Device ID, the AMD driver or Windows, and nothing stays
running afterwards. The code that touches the card is in [src/gpu.rs](src/gpu.rs).

## Will it work on my card?

- **Plain RX 6600 only** (`1002:73FF`). On any other card the programs stop without
  touching it.
- Even on an RX 6600, it depends on the chip. **Step 2** answers that without changing
  anything.
- **Do not** flash a 6600 XT VBIOS or an edited VBIOS because of this.
- How anti-cheats react is unknown. Do not use it on an account you cannot afford to lose.

# Installation guide

Follow the steps in order. Each one is only worth doing if the previous one worked.

## Step 1. Prepare

1. Back up anything important.
2. Set the card's overclock back to default.
3. Turn off **Secure Boot** in the motherboard firmware. If you use BitLocker, have your
   recovery key at hand first.
4. Prepare a USB drive with [Ventoy](https://www.ventoy.net). **This erases the drive.**
5. Copy the [SystemRescue](https://www.system-rescue.org/Download/) ISO and
   `rx6600_32cu.efi` to it.
6. Copy the files from the `linux` folder to the root of an **internal** NTFS partition
   that is not encrypted with BitLocker. The commands below assume its label is `Data`. If
   yours is different, change it in the commands.
7. Take a photo of this guide: you will not have this screen available.

## Step 2. Check whether the card qualifies (Linux, read-only)

1. **Restart** the PC (do not use Shut down) and open the motherboard's boot menu: F8 on
   ASUS, F11 or F12 on others.
2. Choose the USB drive, the SystemRescue ISO and `Boot in normal mode`.
3. At the `#` prompt, type one line at a time:

```
mount -o ro /dev/disk/by-label/Data /mnt
python3 /mnt/read_regs.py
```

4. Compare with the table. Continue only if you get **exactly** this:

| Group | CC | USER |
|---|---|---|
| SE0 SA0 and SE1 SA0 | `0xfff00001` | `0x00000000` |
| SE0 SA1 and SE1 SA1 | `0xfff00001` | `0x00080000` |

**Different `CC`** means the CUs are fused off: stop, nothing can be done.
**Only `USER` is different:** these programs will also stop, without changing anything.

## Step 3. Check that the 4 CUs work (Linux)

A defective CU can return wrong results without crashing. **Do not skip this step.**

1. Restart from the USB drive again. In the SystemRescue menu, press **E**.
2. Go to the end of the line starting with `linux`, add a space, type
   `modprobe.blacklist=amdgpu` and press **F10**.
3. At the `#` prompt:

```
mount -o ro /dev/disk/by-label/Data /mnt
python3 /mnt/enable_cus.py
```

4. Continue only if it shows `active_cu_number 32` and `Driver errors: 0`. Then run:

```
python3 /mnt/test_compute.py
```

5. It must end with **`PASSED`**. If there is any error, do not install.
6. Shut down with `poweroff` and wait about 10 seconds.

If it freezes or the screen goes black, hold the power button. The card returns to normal
on its own.

## Step 4. Test in Windows from the USB drive

1. Boot from the USB drive and choose `rx6600_32cu.efi` in the Ventoy menu.
2. When it shows `RX 6600 and Windows found`, press **Enter**. Press **Esc** to leave without changing anything.
3. In Windows, GPU-Z should show **2048 Unified**.
4. Run FurMark with the artifact scanner for about 10 minutes and play something offline.
   If you see artifacts, flickering or crashes, do not install.

## Step 5. Install to disk

The USB drive is no longer needed from here on. Extract the project to a folder, open
**PowerShell as administrator** in it and run:

    powershell -ExecutionPolicy Bypass -File .\boot32.ps1 -Action Install

It must end with `DONE`. `STOPPED` means it stopped because of a problem. It creates
a boot option called **"Windows 32 CUs"** and uses it **for the next boot only**. The
original Windows boot entry is not changed.

Restart and check GPU-Z. **If something goes wrong**, hold the power button: the following
boot is already the normal Windows one.

## Step 6. Make it permanent

Only after step 5 works:

    powershell -ExecutionPolicy Bypass -File .\boot32.ps1 -Action Update -NoFastStartup

This enables the 32 CUs on every boot and turns off Windows Fast Startup, so that shutting
down and powering on always goes through a full boot.

## Going back

| I want to | How |
|---|---|
| Boot **once** with 28 CUs | Motherboard boot menu > `Windows Boot Manager` |
| Make normal Windows the default again | `boot32.ps1 -Action Normal` |
| **Uninstall** | `boot32.ps1 -Action Remove` |
| Turn Fast Startup back on | Power Options > Choose what the power buttons do |

Other actions: `Default` (32 CUs on every boot) and `Status` (shows the boot order). Add
`-DryRun` to print the commands without running them.

## Common problems

| What happened | Likely cause |
|---|---|
| The `.efi` does not show up in Ventoy | It hides files smaller than 32 KB. Download the file again |
| "amdgpu is already loaded" | `modprobe.blacklist=amdgpu` is missing |
| "not in the expected state" | Your card's configuration does not match this one. Nothing was changed |
| Back to 28 CUs after sleep | Expected. Restart |
| Back to 28 CUs after a driver crash | Expected. Restart |

In the last two cases the driver still counts 32 CUs, and **GPU-Z may show 2048 even with
only 28 active**.

# What is known so far (on this single card)

- Compute, texture sampling, FurMark (almost 11 minutes), a few minutes of Minecraft and
  about 15 minutes of Forza Horizon 5, partly with ray tracing on Extreme: no errors.
- 10.6% (Linux) to 12.2% (Windows) faster in pure compute, under the same conditions.
- The `.efi` files here were rebuilt after the messages were translated to English. The
  logic is the same and they pass the simulated tests, but these exact builds have not
  been run on the card yet.
- **Not tested yet:** hibernation, Secure Boot with the `.efi` hash enrolled, anti-cheat
  and several days of use.

Measurements are in [BENCHMARKS.md](BENCHMARKS.md).

# Building

    rustup target add x86_64-unknown-uefi
    cargo test
    cargo build --release --target x86_64-unknown-uefi                   # rx6600_32cu.efi
    cargo build --release --target x86_64-unknown-uefi --features auto   # rx6600_32cu_auto.efi

Both builds produce the same file name; rename the second one to `rx6600_32cu_auto.efi`.

# License

[MIT](LICENSE).
