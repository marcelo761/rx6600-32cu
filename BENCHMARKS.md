# Medições

Uma placa só: ASRock RX 6600, Ryzen 7 5700X, Windows 11, Adrenalin 26.12.1,
31/12/2026. "Energia" é a do chip, não a da placa inteira.

## 28 contra 32 CUs nas mesmas condições

| Teste | 28 CUs | 32 CUs | Diferença |
|---|---|---|---|
| Cálculo no Linux (mediana de 12 rodadas, menor é melhor) | 86,7 ms | 78,4 ms | **+10,6%** |
| FP32 no Windows, stock, aos 5 s | 9,20 T/s | 10,32 T/s | **+12,2%** |
| Shader + memória no Windows, stock | 1,67 T/s | 1,66 a 1,68 T/s | **nenhuma** |

O máximo teórico é +14,3%. Quando a memória é o limite, os CUs a mais não ajudam.

Os 28 CUs do Windows foram medidos depois de suspender o PC: a placa volta com 28
ativos e o driver ainda conta 32. É uma amostra de 5 segundos por teste.

## 32 CUs em stock contra 28 CUs com overclock

| Teste | 28 CUs + OC | 32 CUs stock |
|---|---|---|
| FP32 | 10,08 a 9,89 T/s | 10,32 a 10,28 T/s |
| Clock no FP32 | 2854 a 2776 MHz | 2549 a 2541 MHz |
| Energia no FP32 | ~120 W | ~100 W |
| Hotspot no FP32 | 90 °C (40 s) | 71 °C (20 s) |
| Shader + memória | **1,83 T/s** | 1,68 T/s |
| Clock da memória | ~1890 MHz | ~1744 MHz |

## FurMark 2.12 (OpenGL), 32 CUs

| | |
|---|---|
| FPS | 134 de média (131 a 137) |
| Duração | 10 min 52 s |
| Artefatos | 0 |
| Resolução | 1920 x 1061 (janela, um pouco abaixo de 1080p) |
| Ajustes | limite de energia em 120 W, ventoinha a ~2500 RPM, memória 1740 MHz |
| Clock / hotspot | ~2010 MHz / 83 °C |

### Ajuste de tensão e memória, 32 CUs, 120 W

| Ajuste no Adrenalin | FPS (lido pelo dono) | Clock | Tensão medida |
|---|---|---|---|
| Núcleo padrão, memória 1750 | 134 | ~2010 MHz | ~890 mV |
| Mín. 2800, máx. 2900, 1150 mV, memória 1900 | 101 | não medido | 1000 a 1100 mV |
| 1075 mV, memória 1900 | **143 a 145** | ~2127 MHz | ~860 mV |
| 1050 mV, memória 1900 | artefatos | - | - |

O teste a 1075 mV rodou quase 14 min sem erro de vídeo, com hotspot de até 96 °C
(ventoinha no automático, ~1750 RPM).

Médias públicas do Geeks3D em 1080p: RX 6600 = 108 FPS, RX 6600 XT = 138 FPS.
**Não é comparação direta:** aqui o limite de energia estava maior, e falta medir
esta placa com 28 CUs nos mesmos ajustes.
https://geeks3d.com/20250113/furmark-2-benchmark-charts-for-p1080-scores/

## Minecraft com Complementary High, 32 CUs

| Limite de energia | Clock | Energia | Hotspot |
|---|---|---|---|
| padrão | 2268 MHz | 99 W | 73 °C |
| aumentado | ~2430 MHz | ~120 W | 86 a 92 °C |

FPS relatado pelo dono: ~90 em stock, igual ao que ele via com 28 CUs + OC. Não
foi medido no mesmo ponto do mapa. Foram 6,7 min com a GPU ocupada, sem erro de
vídeo, incluindo cerca de 2 min com o FurMark aberto junto.

## Melhores resultados, 32 CUs, limites aumentados

> Limites do MorePowerTool acima dos de fábrica, sala a 18 °C e ventilador direto na
> placa. **Não repita isto no dia a dia:** a rodada de 9899 chegou a 109 °C de hotspot.

| Teste | Resultado | Comparação |
|---|---|---|
| FurMark P1080 (OpenGL) | **9899** (164 FPS) | médias do Geeks3D: 6600 = 6511, 6600 XT = 8331, 6700 XT = 9783 a 10145 |
| Superposition 1080p Extreme | **5882** (44,0 FPS) | - |
| Superposition 1080p High | **13592** (101,7 FPS) | - |

Dados da rodada de 9899, publicados pelo FurMark: até 174 W no chip, até 2446 MHz e
hotspot de 109 °C. https://www.gpumagick.com/scores/3599550

É a melhor rodada desta placa contra a média das outras, não uma comparação direta.

## Conferência de erros, 32 CUs

| Teste | Grupos conferidos | Errados |
|---|---|---|
| Linux, um WGP por vez | 40.960 em cada um dos 16 | 0 |
| Linux, todos juntos, 45 s | 500 rodadas de 65.536 | 0 |
| Windows, cálculo (1.327.107 nos CUs novos) | 10.616.832 | 0 |
| Windows, textura (308.861 nos CUs novos) | 2.490.368 | 0 |

## O que falta medir

- FurMark e jogos com 28 e 32 CUs, nos mesmos ajustes e no mesmo ponto
- Ray tracing
- Overclock e undervolt com 32 CUs
- Uso por vários dias
