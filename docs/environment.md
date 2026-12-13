# 動作環境とバージョン

## 1. 動作を確認した環境（2026-12-12）

| 種類 | ソフト / ハード | バージョン |
|---|---|---|
| OS | Windows 11 Home | 10.0.26300 |
| インストール | pipx | 1.21.3 |
| IDE | STM32CubeIDE | 1.19.0（Eclipse 4.33 / 2024-09） |
| ├ 同梱 Java | Eclipse Temurin（CubeIDE 同梱 JRE） | 21.0.3 |
| ├ 同梱 make | GNU Make（CubeIDE プラグイン） | 4.4.1_st_20231030 |
| ├ 同梱コンパイラ | GNU Tools for STM32（arm-none-eabi-gcc） | 13.3.rel1（gcc 13.3.1） |
| ├ CDT | org.eclipse.cdt.core | 8.4.201 |
| └ ECJ | org.eclipse.jdt.core.compiler.batch | 3.39.0 |
| 書き込み | STM32CubeProgrammer（STM32_Programmer_CLI） | 2.24.0 |
| DFU ドライバ | STMicroelectronics（WinUSB、CubeProgrammer が導入） | 1.3.0.0 |
| Python | CPython | 3.12.10 |
| Python パッケージ | pyserial | 3.5 |
| | pystray（トレイアプリのみ） | 0.19.5 |
| | pynput（トレイアプリのみ） | 1.8.2 |
| | Pillow（トレイアプリのみ） | 13.0.0 |
| ボード | NUCLEO-F767ZI（STM32F767ZI、User USB = USB OTG FS） | — |

確認した操作:
- `pipx install` → `autodfu setup`（紐づけ、プラグインのビルドとインストール、ツール確認）が最後まで成功（2026-12-13）。
- CubeIDE で F10 → シリアル（ST-LINK 仮想COMポート）で DFU 移行 → USB DFU で書き込み・ベリファイ・起動（2026-12-12、当時のインストーラで確認。プラグインと書き込み処理は pipx 版でも同じ）。

**Linux では未確認です**（`autodfu setup` の udev / dialout 処理も含む）。

## 2. 必要なバージョン（これ未満では動かない）

コードが使っている機能から決まる下限です。

| ソフト | 必要なバージョン | 理由 |
|---|---|---|
| Python | **3.10 以上** | `pyproject.toml` の `requires-python`（pipx がこれより古い Python では入れない） |
| pipx | **1.0 以上** | `pipx install` / `pipx inject` / `--force` を使う（1.21.3 で確認） |
| STM32CubeIDE 同梱の Java | **17 以上** | プラグインを Java 17 向けにコンパイルしている（`Bundle-RequiredExecutionEnvironment: JavaSE-17`、Java 16 以降の構文を使用）。`autodfu setup` がビルド前に確認する |
| STM32CubeIDE 同梱の ECJ | **`org.eclipse.jdt.core.compiler.batch` があること** | プラグインのビルドに使う。無い場合は `autodfu setup` が止まる |
| Eclipse プラットフォーム | **4.7 以上** | `org.eclipse.core.runtime.Adapters` を使用（実際は上の Java / ECJ の条件の方が厳しい） |
| Windows | **Windows 10 / 11** | 確認は Windows 11 のみ |
| pyserial | 3.5 以上 | `pyproject.toml` の指定（pipx が自動で入れる） |
| pystray / pynput / Pillow | 0.19 / 1.7 / 9 以上 | `pyproject.toml` の指定（トレイアプリのみ） |

## 3. 推奨（確認済みのバージョン以上）

下限の条件を満たしていても、次より古いものでは確認していません。古い版で動かない場合は、まずこのバージョン以上にしてください。

| ソフト | 推奨 |
|---|---|
| STM32CubeIDE | **1.19.0 以上** |
| STM32CubeProgrammer | **2.24.0 以上**（DFU デバイス一覧の出力 `Device Index : USB1` を読み取っているため、出力形式が異なる古い版では動かない可能性がある） |
| Python | 3.12 以上 |

## 4. ボード側の条件
- ST のシステムブートローダが USB DFU に対応した STM32（F2/F4/F7/G4/H7/L4 の多く。型番ごとに AN2606 で「USB DFU」があるか確認してください）。
- ボードの USB（多くは PA11/PA12 の USB FS）が PC につながっていること。ST-LINK の USB だけでは DFU 書き込みはできない。
- シリアル経由で DFU に移行させる場合は、ファームウェアに `dfu_entry.h` 相当の処理が入っていること（[README](../README.md) の 3.1 を参照）。
