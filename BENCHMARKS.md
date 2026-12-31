# Measurements

A single card: ASRock RX 6600, Ryzen 7 5700X, Windows 11, Adrenalin 26.12.1, 31 Dec 2026.
"Power" is chip power, not total board power.

## 28 vs 32 CUs under the same conditions

| Test | 28 CUs | 32 CUs | Difference |
|---|---|---|---|
| Compute on Linux (median of 12 runs, lower is better) | 86.7 ms | 78.4 ms | **+10.6%** |
| FP32 on Windows, stock, at 5 s | 9.20 T/s | 10.32 T/s | **+12.2%** |
| Shader + memory on Windows, stock | 1.67 T/s | 1.66 to 1.68 T/s | **none** |

The theoretical maximum is +14.3%. When memory is the limit, the extra CUs do not help.

The 28 CU figures on Windows were taken after putting the PC to sleep: the card wakes up
with 28 active CUs while the driver still counts 32. Each one is a single 5-second sample.

## 32 CUs at stock vs 28 CUs overclocked

| Test | 28 CUs + OC | 32 CUs stock |
|---|---|---|
| FP32 | 10.08 to 9.89 T/s | 10.32 to 10.28 T/s |
| Clock during FP32 | 2854 to 2776 MHz | 2549 to 2541 MHz |
| Power during FP32 | ~120 W | ~100 W |
| Hotspot during FP32 | 90 °C (40 s) | 71 °C (20 s) |
| Shader + memory | **1.83 T/s** | 1.68 T/s |
| Memory clock | ~1890 MHz | ~1744 MHz |

## FurMark 2.12 (OpenGL), 32 CUs

| | |
|---|---|
| FPS | 134 average (131 to 137) |
| Duration | 10 min 52 s |
| Artifacts | 0 |
| Resolution | 1920 x 1061 (windowed, slightly below 1080p) |
| Settings | 120 W power limit, fan at ~2500 RPM, memory at 1740 MHz |
| Clock / hotspot | ~2010 MHz / 83 °C |

### Voltage and memory tuning, 32 CUs, 120 W

| Adrenalin settings | FPS (read by the owner) | Clock | Measured voltage |
|---|---|---|---|
| Default core, 1750 memory | 134 | ~2010 MHz | ~890 mV |
| Min 2800, max 2900, 1150 mV, 1900 memory | 101 | not measured | 1000 to 1100 mV |
| 1075 mV, 1900 memory | **143 to 145** | ~2127 MHz | ~860 mV |
| 1050 mV, 1900 memory | artifacts | - | - |

The 1075 mV test ran for almost 14 minutes without display errors, with a hotspot of up to
96 °C (automatic fan, ~1750 RPM).

Geeks3D public averages at 1080p: RX 6600 = 108 FPS, RX 6600 XT = 138 FPS. **This is not a
direct comparison:** the power limit here was higher, and this card has not been measured
with 28 CUs at the same settings.
https://geeks3d.com/20250113/furmark-2-benchmark-charts-for-p1080-scores/

## Minecraft with Complementary High, 32 CUs

| Power limit | Clock | Power | Hotspot |
|---|---|---|---|
| default | 2268 MHz | 99 W | 73 °C |
| raised | ~2430 MHz | ~120 W | 86 to 92 °C |

FPS reported by the owner: ~90 at stock, the same they used to see with 28 CUs + OC. It was
not measured at the same spot on the map. The GPU was busy for 6.7 minutes without display
errors, including about 2 minutes with FurMark open at the same time.

## Forza Horizon 5 at 1080p, 32 CUs

Free roam, with stock MorePowerTool limits, +20% power limit and 1900 MHz memory. FPS as
shown by the Adrenalin overlay.

| | ~2620 MHz | ~2725 MHz | ~2730 MHz, ray tracing on Extreme |
|---|---|---|---|
| FPS | 122 | 125 | 103 |
| 99% FPS | not recorded | 115 | 97 |
| Power | ~102 W | 116 W | 113 W |
| Hotspot | 69 to 73 °C | 80 °C | 82 °C |

The three columns come from different places on the map, so they do not show the cost of
ray tracing. Video memory was almost full in the last one (8108 of 8192 MB).

Whole session: 14.7 minutes under load, average 2683 MHz and 108 W, hotspot up to 84 °C, no
display errors, no crashes and no visible defects in reflections, according to the owner.

Before the unlock, with 28 CUs overclocked to 2865 MHz, the owner had recorded 116 FPS in
the desert. The graphics settings may not have been identical.

## Best results, 32 CUs, raised limits

> MorePowerTool limits above stock, room at 18 °C and a fan blowing directly at the card.
> **Do not use this daily:** the 9899 run reached a 109 °C hotspot.

| Test | Result | Reference |
|---|---|---|
| FurMark P1080 (OpenGL) | **9899** (164 FPS) | Geeks3D averages: 6600 = 6511, 6600 XT = 8331, 6700 XT = 9783 to 10145 |
| Superposition 1080p Extreme | **5882** (44.0 FPS) | 1st of 22 on HWBOT, RX 6600 category |
| Superposition 1080p High | **13592** (101.7 FPS) | - |

Data of the 9899 run, as published by FurMark: up to 174 W chip power, up to 2446 MHz and a
109 °C hotspot. https://www.gpumagick.com/scores/3599550

This is the best run of this card against the average of the others, not a direct comparison.

### HWBOT submission

| | |
|---|---|
| Benchmark | Unigine Superposition 1080p Xtreme |
| Score | 5882 |
| Rank on 31 Dec 2026 | **1st of 22** in the Radeon RX 6600 category |
| Clocks as submitted | 2900 MHz core / 1944 MHz memory |
| Cooling | Air (stock) |
| Declared | cores/shaders unlocked, stock VBIOS, MorePowerTool |

It was submitted in the category of the original hardware. The rank can change as others
submit, and the result is subject to HWBOT moderation.

## Error checking, 32 CUs

| Test | Groups checked | Wrong |
|---|---|---|
| Linux, one WGP at a time | 40,960 on each of the 16 | 0 |
| Linux, all together, 45 s | 500 runs of 65,536 | 0 |
| Windows, compute (1,327,107 on the new CUs) | 10,616,832 | 0 |
| Windows, texture (308,861 on the new CUs) | 2,490,368 | 0 |

## Still to be measured

- FurMark and games with 28 and 32 CUs, at the same settings and the same spot
- The cost of ray tracing, at the same spot
- Several days of use
