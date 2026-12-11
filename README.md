# NVIDIA Laptop TGP Tuner

[繁體中文](README.zh-TW.md)

A small Windows app that raises the power limit (TGP) of an RTX 50 series laptop GPU above the factory
value, without flashing anything. Pick a wattage, click **Apply**, restart Windows.

It is a front end for two open-source tools by [Panchovix](https://github.com/Panchovix), which do all
the real work:

- [nvidia-vbios-vix-editor](https://github.com/Panchovix/nvidia-vbios-vix-editor) edits a copy of your
  VBIOS offline (included as a git submodule, pinned to v0.1.51).
- [nvidia-windows-vbios-vix-loader](https://github.com/Panchovix/nvidia-windows-vbios-vix-loader) stores
  the edited image as the NVIDIA driver's registry override. The driver uses it after a restart, and
  removing the override restores stock. The physical VBIOS chip is never written. `setup.ps1` downloads
  release v0.5.0 and checks it against a SHA256 that is pinned in this repository.

> **Use at your own risk.** Running a GPU above its factory power limit can overheat or damage the laptop,
> shorten its life and void the warranty. The VRM, cooling and power adapter were sized for the stock
> limit. There is no warranty of any kind (see [LICENSE](LICENSE)).

![screenshot](docs/screenshot.png)

## Why three fields

On these laptops, Dynamic Boost requests the running limit at runtime. The value that monitoring tools
show as the maximum is only a ceiling:

```
running limit ≈ min(boot default + cTGP, base TGP) + Dynamic Boost, capped by the ceiling
```

Raising the ceiling alone changes nothing. The app therefore raises the ceiling (`power_max_w`), the
boot default (`power_default_w`) and the notebook base TGP (`notebook_base_tgp_w`) together, by the same
number of watts, keeping the gaps of your own stock ROM. For a 175 / 95 / 150 W stock ROM, 213 W becomes
213 / 133 / 188 W. This behaviour is documented and hardware-tested upstream for the RTX 5090 Laptop GPU.

## Measured on one machine

RTX 5090 Laptop GPU (10de:2c18), VBIOS 98.03.5C.00.72, driver 616.92, stock limit 175 W. The load was a
GPU-only FP32 compute stress test, 120 s after a 30 s warm-up. The results come from one unit; yours may
differ.

| Limit | Avg. power | SM clock | Throughput | vs. stock | Temp |
|---|---|---|---|---|---|
| 175 W (stock) | 174.7 W | 2580 MHz | 38.5 TFLOPS | — | 76 °C |
| 185 W | 184.7 W | 2647 MHz | 39.5 TFLOPS | +2.7 % | 71 °C |
| 195 W | 194.6 W | 2685 MHz | 40.1 TFLOPS | +4.1 % | 74 °C |
| 205 W | 204.5 W | 2730 MHz | 40.7 TFLOPS | +5.8 % | 75 °C |
| 220 W | ~212 W | 2743 MHz | 40.9 TFLOPS | +6.3 % | 76 °C |

On this unit, about 212 W already reaches the voltage/clock ceiling, so a higher limit only adds heat.
Gains on memory-bound workloads are smaller, because they hit a separate current limit first.

## Requirements

- Windows 10/11 and an RTX 50 series **laptop** GPU (`blackwell-gb20x` notebook VBIOS). The RTX 5090 Laptop
  GPU (10de:2c18) is tested. On any other model, Apply stays disabled until you tick an "untested, I accept
  the risk" box.
- An NVIDIA driver that vbios-loader supports (see its README).
- Python 3.11 or newer with tkinter (the python.org installer includes it).
- A dump of **your own** stock VBIOS. Save it with [GPU-Z](https://www.techpowerup.com/gpuz/) (the arrow
  next to the BIOS version → Save to file) **while no override is active**.

## Install

```powershell
git clone --recurse-submodules https://github.com/workingyuanyuan/nvidia-laptop-tgp-tuner
cd nvidia-laptop-tgp-tuner
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1` needs no Administrator rights. It fetches the editor at its pinned commit (also from a ZIP
download of this repository) and `vbios-loader.exe` v0.5.0, which is checked against the pinned hash. To
use your own build of the loader instead, create `config.json`:

```json
{ "loader": "C:/path/to/vbios-loader.exe" }
```

Other optional keys are `editor`, `python`, `gpu` (the index shown by `vbios-loader status`), `language`
(`en` or `zh-TW`) and `max_extra_w`, which sets the highest target above stock. The default is
min(45 W, 25 %).

## Use

1. Start `TGP-Tuner.cmd`. The window runs without Administrator rights and only reads.
2. **Import GPU-Z dump…**: the app verifies the ROM's integrity, checks that it belongs to this GPU (PCI ID
   and VBIOS version), and keeps a copy in `data\`.
3. Pick a target with the slider or the +10/+20/+30 W buttons. The preview shows the three values.
4. **Apply** (UAC prompt). The app runs these steps and stops at the first one that fails:
   - checks the stock ROM's hash;
   - does a dry-run edit and requires exactly the three expected changes;
   - builds the driver payload and reads its fields back;
   - runs the loader's dry run;
   - the first time only, exports a registry backup;
   - stores the override.
5. **Restart Windows**. Use *Restart*, not *Shut down*, because Fast Startup would keep the old image.
   After the restart the status line should read **Active**.

**Revert to stock** removes the override. Stock limits return after a restart.

### Status line

| State | Meaning |
|---|---|
| Stock | No override is stored. |
| Active: N W | The driver is running the image this app stored (byte-for-byte check by `vbios-loader verify`). |
| N W stored, restart Windows | The override is stored but not yet loaded. |
| Removed, restart Windows | The override was removed, but the edited image runs until the restart. |
| Stored but not running | The driver did not load the stored image. Revert, and report it upstream. |
| Override for N W is gone | Usually a driver update or clean install recreated the registry key. Apply again if you want it back. |
| Active override not made by this app | Another tool stored the running image. |

**After every driver update**, open the app and check the status line. A future driver could also remove the
override mechanism entirely.

Watch the temperatures and the battery. If the battery drains while the adapter is plugged in, the adapter
cannot supply the new limit, so revert.

## Command line

```powershell
python tgp_tuner.pyw status
python tgp_tuner.pyw import C:\path\to\GB203.rom
python tgp_tuner.pyw plan 195
python tgp_tuner.pyw apply --target 195     # elevated prompt
python tgp_tuner.pyw revert                 # elevated prompt
```

## If the screen stays black

Boot into Safe Mode: hold Shift while clicking Restart, then choose Troubleshoot → Advanced options →
Startup Settings → 4. The NVIDIA driver does not load in Safe Mode. In an elevated prompt, run
`python tgp_tuner.pyw revert` or `vendor\bin\vbios-loader.exe unload --gpu 0`, then restart normally.
For manual registry steps, see the loader's
[If the GPU does not start](https://github.com/Panchovix/nvidia-windows-vbios-vix-loader#if-the-gpu-does-not-start).

## Never flash these images

The edited images are unsigned and work only as a driver override. Do not write them to the VBIOS chip
with nvflash or any other tool.

## What is not in this repository

The repository contains no VBIOS, firmware, driver or loader binary. ROM dumps, built images, registry
backups, logs and state stay in `data\`, which git ignores. If you share logs or screenshots, remove the
device instance ID (the string after the last `\` in `PCI\VEN_10DE&...`), because it is unique to your
machine.

## Credits and license

- [Panchovix](https://github.com/Panchovix) wrote nvidia-vbios-vix-editor and
  nvidia-windows-vbios-vix-loader (both GPL-3.0). Both credit **@pantsoftime** (overclock.net) for the
  original `vbios_override` and GB202 VBIOS work.
- This app is GPL-3.0-or-later.

NVIDIA and GeForce are trademarks of NVIDIA Corporation. This project is not affiliated with or endorsed
by NVIDIA, any laptop manufacturer, or the upstream authors.
