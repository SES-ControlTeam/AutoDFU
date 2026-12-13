# AutoDFU

STM32CubeIDE で **F10 を押すだけで「保存 → ビルド → DFU 書き込み → 実行開始」** まで行うツールです。
ST-LINK を使わず、ボードの USB（DFU）だけで書き込めます。Windows と Linux に対応しています。

```
F10 ─→ 全ファイル保存 ─→ CubeIDE でビルド ─→ ボードを DFU モードへ ─→ 書き込み・ベリファイ ─→ 実行開始
```

---

## 1. 必要なもの

| もの | 必要なバージョン | 確認したバージョン | 備考 |
|---|---|---|---|
| OS | Windows 10 / 11、Linux | Windows 11（Linux は未確認） | |
| STM32CubeIDE | 同梱 Java が 17 以上で、ECJ を同梱していること（1.19.0 以上を推奨） | 1.19.0 | ビルドに使います |
| STM32CubeProgrammer | 2.24.0 以上を推奨 | 2.24.0 | 書き込みに使います。Windows の DFU 用 USB ドライバもこれで入ります |
| Python | 3.10 以上 | 3.12.10 | |
| pipx | 1.0 以上 | 1.21.3 | AutoDFU を入れるのに使います（下記） |
| ボード | USB DFU 対応のシステムブートローダを持つ STM32 | NUCLEO-F767ZI | ボードの USB（PA11/PA12）を PC につなぎます |

使ったソフトの詳しいバージョンと、各バージョン条件の理由は [docs/environment.md](docs/environment.md) にあります。

## 2. インストール

Windows と Linux で同じ手順です。

### 2.1 pipx を用意する（初回のみ）
pipx は、Python のコマンドを専用の環境に入れるツールです。入っていなければ入れます。

| OS | コマンド |
|---|---|
| Windows | `py -m pip install --user pipx` → `py -m pipx ensurepath` |
| Ubuntu / Debian | `sudo apt install pipx` → `pipx ensurepath` |

`ensurepath` の後は、ターミナルを開き直してください（`autodfu` コマンドが使えるようになります）。

### 2.2 AutoDFU を入れる
1. **STM32CubeIDE を閉じます。**
2. 次の2つを実行します。
   ```
   pipx install git+https://github.com/SES-ControlTeam/AutoDFU.git
   autodfu setup
   ```
   （リポジトリを clone 済みなら、1行目は `pipx install <clone したフォルダ>` でも同じです。）
3. 最後に `==> Done` と表示されれば完了です。

`autodfu setup` は、CubeIDE にプラグインを追加し、プラグインがこの AutoDFU を使うように自動で紐づけます（`~/.autodfu/command`）。CubeIDE 側での設定は不要です。
Linux では、DFU デバイスとシリアルポートを root なしで使うための設定（udev ルール、dialout グループ）を sudo で行うか尋ねます。

| オプション | 意味 |
|---|---|
| `--cubeide <フォルダ>` | CubeIDE が自動で見つからないときに場所を指定（`plugins` フォルダがある場所） |
| `-y` | 質問にすべて「はい」と答える |

最後の「Checking tools」で `not found` が出た場合は、STM32CubeIDE / STM32CubeProgrammer がインストールされているか確認してください。

### 2.3 更新・アンインストール
| したいこと | コマンド（CubeIDE を閉じてから） |
|---|---|
| 更新 | `pipx install --force git+https://github.com/SES-ControlTeam/AutoDFU.git` → `autodfu setup` |
| アンインストール | `autodfu setup --uninstall` → `pipx uninstall autodfu` |
| トレイアプリ（補助）も使う | `pipx inject autodfu pystray pynput Pillow` |

## 3. プロジェクトの準備（プロジェクトごとに1回）

### 3.1 ボードを DFU モードにする方法を決める

**A. 手動（設定不要）**
F10 を押すと AutoDFU が DFU デバイスを最大 30 秒待つので、その間に **BOOT0 を押したまま RESET を押して離します**。

**B. 自動（ボタン操作なし・おすすめ）**
ファームウェアに「シリアルで `DFU` を受け取ったらブートローダへ移る」処理を入れておくと、F10 だけで完結します。

1. [dfu_entry.h](examples/f767zi_hal_dfu/Core/Inc/dfu_entry.h) をプロジェクトの `Core/Inc` にコピーし、次を組み込みます。
   CubeMX（HAL）で作ったプロジェクトなら、すべて `USER CODE` の中に書けるので、コードを再生成しても消えません。
   完成形は [examples/f767zi_hal_dfu](examples/f767zi_hal_dfu)（NUCLEO-F767ZI、HAL）の `Core/Src/main.c` で、`AutoDFU` を検索すると見つかります。

   | 場所（`main.c`） | 書くこと |
   |---|---|
   | `USER CODE BEGIN Includes` | `#include "dfu_entry.h"` |
   | `USER CODE BEGIN PV` | `__attribute__((section(".noinit"))) volatile uint32_t dfu_request;`（リセットで消えない変数） |
   | `USER CODE BEGIN 1`（`HAL_Init()` より前） | `dfu_check_and_jump();` と、念のための「PLL で起動していたらリセット」（下記） |
   | UART / USB CDC の受信処理 | `DFU` という行を受け取ったら `dfu_request_and_reset();` |

   `USER CODE BEGIN 1` に書く内容:
   ```c
   dfu_check_and_jump();   /* DFU を頼まれてリセットした直後なら、ここでブートローダへ */
   if (__HAL_RCC_GET_SYSCLK_SOURCE() != RCC_SYSCLKSOURCE_STATUS_HSI)
   {
     NVIC_SystemReset();   /* 念のため: クロックが初期状態でなければ、やり直す */
   }
   ```
   2つ目の `if` は、ブートローダがクロックを PLL のまま残してアプリを起動した場合に、HAL の `SystemClock_Config()` が失敗して止まるのを防ぐためです。
   STM32F767 では、ブートローダがクロックを初期状態に戻してから起動することを実機で確認しており、この `if` は実際には働きません。他の系列のための保険です。

   - リンカスクリプト（`STM32xxxx_FLASH.ld`）の `SECTIONS { ... }` の中、`.bss` の後に次を追加します（CubeMX はリンカスクリプトを上書きしません）。
     ```
     .noinit (NOLOAD) : { *(.noinit*) } >RAM
     ```
   - `dfu_entry.h` の `DFU_SYSMEM_ADDR` を MCU の系列に合わせます（F7: `0x1FF00000`、F4/G4: `0x1FFF0000`、H743: `0x1FF09800` など。AN2606 参照）。
   - HAL を使わない場合は [examples/f767zi_dfu_test](examples/f767zi_dfu_test)（レジスタ直接操作）を参考に、`Reset_Handler` の先頭で `dfu_check_and_jump();` を呼びます。
2. プロジェクトのフォルダ（`.project` がある場所）に `autodfu.json` を作り、そのシリアルポートを書きます。
   ```json
   {
     "dfu": {
       "enter_serial": "COM5"
     }
   }
   ```
   Linux では `"/dev/ttyACM0"` のように書きます。

> 一度もこの処理が入っていないボードには、最初の1回だけ手動（A）か ST-LINK で書き込んでください。

### 3.2 一度ビルドしておく
CubeIDE で普段どおりプロジェクトを作成・ビルドできる状態にしておきます。

## 4. 操作方法

### 書き込む
1. CubeIDE で、対象プロジェクトのファイルを開く（または Project Explorer でプロジェクトを選ぶ）。
2. **F10** を押す。

同じ操作は、メニューの **AutoDFU > AutoDFU: Build and Flash**、またはツールバーの AutoDFU ボタンでもできます。

実行中は「**AutoDFU**」コンソールに経過が表示されます。

| 表示 | 意味 |
|---|---|
| `AutoDFU finished in 1.7s` | 成功。ボードで新しいプログラムが動いています |
| `AutoDFU FAILED ...`（ビープ音） | 失敗。直前の `FAILED:` の行に理由が出ます（下の「困ったとき」） |

### その他の操作
| 操作 | 方法 |
|---|---|
| ビルドせずに書き込みだけ | メニュー **AutoDFU > AutoDFU: Flash Only** |
| ビルド構成（Debug / Release）を変える | CubeIDE のアクティブな構成がそのまま使われます |
| キーを F10 以外にする | **Window > Preferences > General > Keys** で「AutoDFU: Build and Flash」を検索して変更 |
| AutoDFU の設定 | **Window > Preferences > AutoDFU**（保存するか、IDE でビルドするか、コンソールを出すか） |

## 5. 困ったとき

| 症状 | 対処 |
|---|---|
| メニューに「AutoDFU」が無い | CubeIDE を閉じて `autodfu setup` をもう一度実行し、CubeIDE を起動し直す |
| `autodfu` コマンドが見つからない | `pipx ensurepath` を実行してターミナルを開き直す |
| `Select a project ...` と出る | プロジェクトのファイルを開くか、Project Explorer でプロジェクトを選んでから F10 |
| `autodfu command was not found` | `autodfu setup` をもう一度実行する |
| `no DFU device found within 30s` | ボードが DFU モードになっていない。BOOT0+RESET で入れる／`enter_serial` のポート名を確認／USB ケーブルがボードの USB（ST-LINK 側ではない）につながっているか確認 |
| `Could not send the DFU request on COMx` | ポート名が違うか、他のソフト（シリアルモニタ等）がポートを使っている |
| `build has errors` | Problems ビューと CDT Build Console でビルドエラーを確認 |
| Windows で DFU デバイスが認識されない | STM32CubeProgrammer をインストールし直す（DFU ドライバが入る） |
| Linux で書き込みが権限エラーになる | `autodfu setup` を実行して udev ルールの質問に「y」と答え、ボードをつなぎ直す |

詳しいログはプロジェクトの `.autodfu/last.log` に残ります。

## 6. もっと詳しく
- [リファレンス](docs/reference.md) — コマンドラインでの使い方、`autodfu.json` の全項目、補助のトレイアプリ、開発者向け情報
- [動作環境とバージョン](docs/environment.md) — 確認したバージョン、必要な最低バージョンとその理由
- [要件定義書](docs/requirements.md) / [方式の比較と決定](docs/comparison.md)

## ライセンス
[MIT License](LICENSE)
