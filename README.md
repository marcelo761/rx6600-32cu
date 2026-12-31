# RX 6600 com 32 CUs (2048 shaders)

**English summary.** On one ASRock RX 6600 (Navi 23, `1002:73FF`), the 4 missing CUs
turned out not to be disabled by the fuse register: `CC_GC_SHADER_ARRAY_CONFIG` reports
all 32 CUs available, and they are turned off at power-on through
`GC_USER_SHADER_ARRAY_CONFIG`. This small UEFI program clears that register before Windows
starts, then boots Windows. Nothing is flashed; a power cycle undoes it. **Tested on a
single card. Your 4 CUs may be fused off or defective. Use at your own risk.** Start with
the read-only Linux check in step 2.

---

Limpa, antes de o Windows iniciar, o corte de 4 CUs que a BIOS da placa aplica nesta
RX 6600. Nada é gravado na BIOS da placa: desligar o PC desfaz.

> **Testado em UMA placa só** (ASRock RX 6600, BIOS 020.003.000.030.800301, driver
> Adrenalin 26.12.1). Na sua, os 4 CUs podem estar cortados de fábrica ou ter defeito.
> Pode dar tela preta, travamento, erro de cálculo ou perda do que não foi salvo.
> Use por sua conta e risco, sem garantia nenhuma.

## Serve para a minha placa?

- Só **RX 6600 comum** (`1002:73FF`). Em outra placa os programas param sem mexer nela.
- Mesmo numa RX 6600, depende do chip. O **passo 2** responde isso sem alterar nada.
- **Não** grave a BIOS da 6600 XT nem uma BIOS editada por causa disso.
- Não se sabe como os anti-cheats reagem. Não use em conta que não pode perder.

# Manual de instalação

Faça na ordem. Cada passo só vale a pena se o anterior deu certo.

## Passo 1. Preparar

1. Faça backup do que for importante.
2. Volte o overclock da placa para o padrão.
3. Desligue o **Secure Boot** na BIOS da placa-mãe. Se usa BitLocker, tenha a chave de
   recuperação em mãos antes.
4. Prepare um pendrive com o [Ventoy](https://www.ventoy.net). **Isso apaga o pendrive.**
5. Copie para ele a ISO do [SystemRescue](https://www.system-rescue.org/Download/) e o
   arquivo `rx6600_32cu.efi`.
6. Copie os arquivos da pasta `linux` para uma partição **interna** NTFS que não seja a
   do Windows com BitLocker. Os comandos abaixo supõem que ela se chama `Dados` e que os
   arquivos estão na raiz. Se o nome for outro, troque nos comandos.
7. Tire foto deste manual: você vai ficar sem esta tela.

## Passo 2. Ver se a placa serve (Linux, só leitura)

1. **Reinicie** (não use Desligar) e abra o menu de boot da placa-mãe: F8 na ASUS, F11 ou
   F12 em outras.
2. Escolha o pendrive, a ISO do SystemRescue e `Boot in normal mode`.
3. Quando aparecer o `#`, digite uma linha por vez:

```
loadkeys br-abnt2
mount -o ro /dev/disk/by-label/Dados /mnt
python3 /mnt/ler_shaders.py
```

4. Compare com a tabela. Só continue se der **exatamente** isto:

| Grupo | CC | USER |
|---|---|---|
| SE0 SA0 e SE1 SA0 | `0xfff00001` | `0x00000000` |
| SE0 SA1 e SE1 SA1 | `0xfff00001` | `0x00080000` |

**`CC` diferente** quer dizer corte gravado no chip: pare, não tem o que fazer.
**Só o `USER` diferente:** os programas daqui também param, sem alterar nada.

## Passo 3. Ver se os 4 CUs funcionam (Linux)

Um CU com defeito pode errar conta sem travar. **Não pule este passo.**

1. Reinicie pelo pendrive de novo. No menu do SystemRescue, aperte **E**.
2. Vá ao fim da linha que começa com `linux`, dê um espaço, digite
   `modprobe.blacklist=amdgpu` e aperte **F10**.
3. No `#`:

```
loadkeys br-abnt2
mount -o ro /dev/disk/by-label/Dados /mnt
python3 /mnt/ligar_shaders.py
```

4. Só siga se aparecer `active_cu_number 32` e `Erros do driver: 0`. Aí rode:

```
python3 /mnt/testar_calculo.py
```

5. Tem que terminar em **`PASSOU`**. Qualquer erro: não instale.
6. Desligue com `poweroff` e espere uns 10 segundos.

Se travar ou ficar tela preta, desligue no botão. A placa volta ao normal sozinha.

## Passo 4. Testar no Windows pelo pendrive

1. Ligue pelo pendrive e escolha `rx6600_32cu.efi` no menu do Ventoy.
2. Quando aparecer `RX 6600 e Windows encontrados`, aperte **Enter**.
3. No Windows, o GPU-Z deve mostrar **2048 Unified**.
4. Rode o FurMark com o *artifact scanner* por uns 10 minutos e jogue algo offline.
   Apareceu artefato, piscada ou queda: não instale.

## Passo 5. Instalar no disco

A partir daqui o pendrive não é mais necessário. Extraia o projeto numa pasta, abra o
**PowerShell como administrador** nela e rode:

    powershell -ExecutionPolicy Bypass -File .\boot32.ps1 -Acao Instalar

Tem que terminar em `PRONTO`. Ele cria a opção de boot **"Windows 32 CUs"** e usa **só no
próximo boot**. A entrada original do Windows não é alterada.

Reinicie e confira o GPU-Z. **Se der problema**, desligue no botão: o boot seguinte já é o
Windows normal.

## Passo 6. Deixar fixo

Só depois de o passo 5 funcionar:

    powershell -ExecutionPolicy Bypass -File .\boot32.ps1 -Acao Atualizar -SemInicioRapido

Isso põe os 32 CUs em todo boot e desliga a Inicialização Rápida do Windows, para que
Desligar e ligar passe sempre por um boot completo.

## Voltar atrás

| Quero | Como |
|---|---|
| Ligar **uma vez** com 28 CUs | Menu de boot da placa-mãe > `Windows Boot Manager` |
| Voltar o Windows normal a primeiro | `boot32.ps1 -Acao Normal` |
| **Desinstalar** | `boot32.ps1 -Acao Remover` |
| Religar a Inicialização Rápida | Opções de Energia > Escolher a função dos botões de energia |

Outras ações: `Padrao` (32 CUs em todo boot), `Estado` (mostra a ordem de boot). Com
`-Simular`, mostra os comandos sem executar.

## Problemas comuns

| O que aconteceu | Causa provável |
|---|---|
| O `.efi` não aparece no Ventoy | Ele esconde arquivos menores que 32 KB. Baixe o arquivo de novo |
| "O amdgpu já está carregado" | Faltou o `modprobe.blacklist=amdgpu` |
| "Placa diferente do esperado" | O corte da sua placa não é igual ao desta. Nada foi alterado |
| Voltou para 28 depois de suspender | Esperado. Reinicie |
| Voltou para 28 depois de o driver cair | Esperado. Reinicie |

Nos dois últimos casos o driver continua contando 32, e o **GPU-Z pode mostrar 2048 mesmo
com 28 ativos**.

# O que já se sabe (nessa única placa)

- Cálculo, textura, FurMark (quase 11 minutos) e alguns minutos de Minecraft: nenhum erro.
- Ganho de 10,6% (Linux) a 12,2% (Windows) em cálculo puro, nas mesmas condições.
- **Ainda não testados:** hibernar, Secure Boot com o hash do `.efi` cadastrado,
  anti-cheat, ray tracing e uso por vários dias.

Medições em [BENCHMARKS.md](BENCHMARKS.md).

# Compilar

    rustup target add x86_64-unknown-uefi
    cargo test
    cargo build --release --target x86_64-unknown-uefi                   # rx6600_32cu.efi
    cargo build --release --target x86_64-unknown-uefi --features auto   # rx6600_32cu_auto.efi

Os dois saem com o mesmo nome; renomeie o segundo para `rx6600_32cu_auto.efi`.

# Licença

[MIT](LICENSE).
