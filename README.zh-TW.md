# NVIDIA Laptop TGP Tuner

[English](README.md)

這是一個 Windows 小工具，不用燒錄 VBIOS，就能把 RTX 50 系列筆電 GPU 的功耗上限（TGP）拉到出廠值以上。用法：選好瓦數，按「套用」，再重新啟動 Windows。

本工具只是一個操作介面，實際工作都交給 [Panchovix](https://github.com/Panchovix) 的兩個開源工具：

- [nvidia-vbios-vix-editor](https://github.com/Panchovix/nvidia-vbios-vix-editor)：離線編輯 VBIOS 的副本。以 git submodule 收錄，固定在 v0.1.51。
- [nvidia-windows-vbios-vix-loader](https://github.com/Panchovix/nvidia-windows-vbios-vix-loader)：把編輯後的映像存成 NVIDIA 驅動的登錄檔覆寫。
  - 重新啟動後驅動才會使用這個映像。移除覆寫就回到原廠。
  - 不會寫入實體的 VBIOS 晶片。
  - `setup.ps1` 會下載 v0.5.0 正式版，並用本 Repo 寫死的 SHA256 驗證。

> **風險自負。** 讓 GPU 超過出廠功耗上限運作，可能造成過熱或損壞、縮短壽命，也可能失去保固。筆電的供電模組、散熱和變壓器都是照原廠上限設計的。本專案不提供任何保證（見 [LICENSE](LICENSE)）。

![screenshot](docs/screenshot.png)

## 為什麼要改三個欄位

這類筆電的實際功耗上限由 Dynamic Boost 在執行時決定，監控軟體顯示的「最大值」只是天花板：

```
實際上限 ≈ min(開機預設 + cTGP, 基礎 TGP) + Dynamic Boost，且不超過天花板
```

只提高天花板不會有任何效果。所以本工具會把以下三個欄位一起往上加同樣的瓦數，並保留你自己原廠 ROM 裡三者之間的差距：

- 天花板：`power_max_w`
- 開機預設：`power_default_w`
- 筆電基礎 TGP：`notebook_base_tgp_w`

例如原廠是 175 / 95 / 150 W，選 213 W 會變成 213 / 133 / 188 W。上游已經在 RTX 5090 Laptop GPU 上用實機驗證過這個行為。

## 單機實測

測試環境：

- **硬體：** RTX 5090 Laptop GPU（10de:2c18），VBIOS 98.03.5C.00.72，驅動 616.92，原廠上限 175 W。
- **負載：** 只跑 GPU 的 FP32 運算壓力測試，先暖機 30 秒，再測 120 秒。

以下只是一台機器的結果，你的機器可能不同。

| 上限 | 平均功耗 | SM 時脈 | 算力 | 相對原廠 | 溫度 |
|---|---|---|---|---|---|
| 175 W（原廠） | 174.7 W | 2580 MHz | 38.5 TFLOPS | — | 76 °C |
| 185 W | 184.7 W | 2647 MHz | 39.5 TFLOPS | +2.7 % | 71 °C |
| 195 W | 194.6 W | 2685 MHz | 40.1 TFLOPS | +4.1 % | 74 °C |
| 205 W | 204.5 W | 2730 MHz | 40.7 TFLOPS | +5.8 % | 75 °C |
| 220 W | 約 212 W | 2743 MHz | 40.9 TFLOPS | +6.3 % | 76 °C |

這台機器在約 212 W 就已經碰到電壓／時脈上限，再往上只會增加發熱。吃記憶體頻寬的負載增益更小，因為會先撞到另一條電流限制。

## 需求

- **系統與 GPU：** Windows 10/11，加上 RTX 50 系列**筆電** GPU（`blackwell-gb20x` 筆電 VBIOS）。
  - 已測試的機型是 RTX 5090 Laptop GPU（10de:2c18）。
  - 其他機型要先勾選「未經測試，我自行承擔風險」，才能按套用。
- **驅動：** vbios-loader 支援的 NVIDIA 驅動版本（見其 README）。
- **Python：** 3.11 以上，含 tkinter（python.org 的安裝程式預設就有）。
- **原廠 VBIOS：** 你**自己這台**的原廠 VBIOS 備份。請在**沒有覆寫生效時**用 [GPU-Z](https://www.techpowerup.com/gpuz/) 存檔（BIOS 版本旁的箭頭 → Save to file）。

## 安裝

```powershell
git clone --recurse-submodules https://github.com/workingyuanyuan/nvidia-laptop-tgp-tuner
cd nvidia-laptop-tgp-tuner
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1` 不需要管理員權限，它會做兩件事：

- 下載固定 commit 的編輯器。直接下載本 Repo 的 ZIP 也適用。
- 下載 v0.5.0 的 `vbios-loader.exe`，並比對寫死的雜湊值。

如果要改用你自己編譯的 loader，請建立 `config.json`：

```json
{ "loader": "C:/path/to/vbios-loader.exe" }
```

其他可選的設定：

| 設定 | 用途 |
|---|---|
| `editor`、`python` | 指定編輯器或 Python 的路徑 |
| `gpu` | `vbios-loader status` 顯示的 GPU 編號 |
| `language` | 介面語言，`en` 或 `zh-TW` |
| `max_extra_w` | 可高於原廠的最大瓦數，預設是 min(45 W, 25 %) |

## 使用方式

1. 執行 `TGP-Tuner.cmd`。視窗本身不需要管理員權限，平常只做讀取。
2. 按「匯入 GPU-Z 備份...」。程式會驗證 ROM 的完整性，確認它屬於這顆 GPU（比對 PCI ID 和 VBIOS 版本），再把副本存到 `data\`。
3. 用滑桿或 +10/+20/+30 W 按鈕選目標，預覽會顯示三個欄位的值。
4. 按「套用」，會跳出 UAC 提示。程式依序執行以下步驟，任何一步失敗就停下：
   1. 檢查原廠 ROM 的雜湊值。
   2. 先試跑編輯，必須剛好只改動預期的三個欄位。
   3. 產生驅動用的映像，再讀回欄位值確認。
   4. 讓 loader 先試跑一次。
   5. 第一次套用時備份登錄檔。
   6. 存入覆寫。
5. 按「重新啟動 Windows」。請用「重新啟動」，不要用「關機」，因為快速啟動會沿用舊映像。重開後狀態列應該顯示「已生效」。

「還原原廠」會移除覆寫，重新啟動後回到原廠上限。

### 狀態列

| 狀態 | 意思 |
|---|---|
| 原廠 | 沒有存入任何覆寫 |
| 已生效：N W | 驅動正在使用本程式存入的映像（`vbios-loader verify` 逐位元組比對過） |
| 已存入，重新啟動後生效 | 覆寫已存入，但驅動還沒載入 |
| 已移除，重新啟動後回到原廠 | 覆寫已移除，但重開前仍在使用改過的映像 |
| 已存入但沒有在執行 | 驅動沒有載入存入的映像，請還原原廠並回報上游 |
| N W 的覆寫不見了 | 通常是驅動更新或乾淨重灌重建了登錄機碼，需要的話請重新套用 |
| 生效中的覆寫不是本程式建立的 | 目前執行中的映像是其他工具存入的 |

**每次更新驅動後**，都請打開程式看一下狀態列。未來的驅動也可能完全拿掉這種覆寫機制。

請留意溫度和電池。插著變壓器時電池卻在掉電，代表變壓器供不了新的上限，請還原原廠。

## 命令列

```powershell
python tgp_tuner.pyw status
python tgp_tuner.pyw import C:\path\to\GB203.rom
python tgp_tuner.pyw plan 195
python tgp_tuner.pyw apply --target 195     # 需在管理員視窗執行
python tgp_tuner.pyw revert                 # 需在管理員視窗執行
```

## 如果重開後黑畫面

1. 進入安全模式：按住 Shift 點「重新啟動」，再選「疑難排解 → 進階選項 → 啟動設定 → 4」。安全模式不會載入 NVIDIA 驅動，所以畫面會正常。
2. 在管理員視窗執行以下其中一個指令，再正常重新啟動：
   - `python tgp_tuner.pyw revert`
   - `vendor\bin\vbios-loader.exe unload --gpu 0`

如果要手動修改登錄檔，請見 loader 的 [If the GPU does not start](https://github.com/Panchovix/nvidia-windows-vbios-vix-loader#if-the-gpu-does-not-start)。

## 絕對不要燒錄這些映像

編輯後的映像沒有簽章，只能當作驅動覆寫使用。不要用 nvflash 或任何工具寫進 VBIOS 晶片。

## 本 Repo 不包含的東西

本 Repo 不包含任何 VBIOS、韌體、驅動或 loader 執行檔。ROM 備份、產生的映像、登錄檔備份、記錄和狀態都存在 `data\`，git 會忽略這個資料夾。

分享記錄或截圖前，請先刪掉裝置執行個體 ID，也就是 `PCI\VEN_10DE&...` 最後一個 `\` 後面的字串，那是你這台機器獨有的。

## 致謝與授權

- [Panchovix](https://github.com/Panchovix) 撰寫了 nvidia-vbios-vix-editor 和 nvidia-windows-vbios-vix-loader（皆為 GPL-3.0）。兩者都感謝 **@pantsoftime**（overclock.net）原始的 `vbios_override` 與 GB202 VBIOS 研究。
- 本工具採用 GPL-3.0-or-later。

NVIDIA 與 GeForce 是 NVIDIA Corporation 的商標。本專案與 NVIDIA、任何筆電製造商及上游作者都沒有關聯，也未獲其背書。
