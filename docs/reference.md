# AutoDFU リファレンス（コマンドライン・設定・開発者向け）

普段の使い方は [README](../README.md) を参照してください。ここには、コマンドライン、設定ファイルの全項目、補助ツール、開発者向けの情報をまとめています。

## 構成
```
CubeIDE プラグイン（F10）──┐
トレイアプリ（Ctrl+Alt+U）─┼─→ コアCLI autodfu ─→ make / STM32_Programmer_CLI
コマンドライン ────────────┘
```
プラグインは `~/.autodfu/command`（`autodfu setup` が書く。1行に引数1つ）に記録された autodfu を呼び出します。
探す順番: 「Window > Preferences > AutoDFU」の設定 → `~/.autodfu/command` → PATH、Python の Scripts フォルダ、`~/.local/bin`（pipx）。

## コマンドライン
pipx で入れた場合、`autodfu` コマンドは `~/.local/bin` に置かれます（`pipx ensurepath` で PATH に入ります）。

```
autodfu doctor  [プロジェクトフォルダ]   # 使うツールとパスを確認（プロジェクト省略可）
autodfu init    <プロジェクトフォルダ>   # autodfu.json を作る（無くても既定値で動く）
autodfu run     <プロジェクトフォルダ>   # ビルド → DFU書き込み → 実行開始
autodfu build   <プロジェクトフォルダ>   # ビルドのみ
autodfu flash   <プロジェクトフォルダ>   # 書き込みのみ
autodfu list                            # DFUデバイスの一覧
```
主なオプション: `-b Release`（ビルド構成）、`--port USB1`、`--timeout 60`、`--no-go`（書き込み後に起動しない）、`--no-verify`。

コマンドラインの `build` / `run` は、CubeIDE が生成した `<構成>/makefile` で make を実行します。
先に CubeIDE で一度その構成をビルドして makefile を作っておく必要があります。ファイルの追加・削除やビルド設定の変更後も、CubeIDE でビルドし直してください（CubeIDE プラグインの F10 はこれを自動で行います）。

終了コード: 0 成功 / 1 ビルド失敗 / 2 デバイスなし・書き込み失敗 / 3 設定・ツールの問題 / 4 実行中。
最後の実行ログは `<プロジェクト>/.autodfu/last.log` に残ります。

## 設定ファイル（autodfu.json）の全項目
プロジェクトのフォルダ（`.project` と同じ場所）に置きます。書いた項目だけが既定値を上書きします。
```json
{
  "build_config": "Debug",
  "artifact": null,
  "jobs": 0,
  "dfu": {
    "port": "auto",
    "wait_timeout": 30.0,
    "poll_interval": 0.5,
    "verify": true,
    "go": true,
    "go_address": "0x08000000",
    "load_address": "0x08000000",
    "enter_serial": null,
    "enter_baud": 115200,
    "enter_command": "DFU\r\n"
  },
  "tools": { "cubeide_dir": null, "programmer_cli": null, "make": null, "toolchain_bin": null }
}
```
| 項目 | 意味 |
|---|---|
| `build_config` | ビルド構成。CubeIDE プラグインからはアクティブな構成が自動で渡される |
| `artifact` | 書き込むファイル。既定は `<構成>/<プロジェクト名>.elf`。`.bin` も可（`load_address` に書く） |
| `jobs` | make の並列数（0 = CPU 数） |
| `dfu.port` | `auto`（最初に見つかったDFUデバイス）または `USB1` など |
| `dfu.wait_timeout` | DFU デバイスが現れるまで待つ秒数 |
| `dfu.verify` / `dfu.go` | ベリファイする / 書き込み後にアプリを起動する |
| `dfu.go_address` | 起動するアドレス |
| `dfu.enter_serial` | ファームウェアに DFU 移行を頼むシリアルポート（例 `COM5`、`/dev/ttyACM0`）。`null` なら手動（BOOT0+RESET） |
| `dfu.enter_baud` / `dfu.enter_command` | そのときの通信速度と送る文字列 |
| `tools.*` | ツールの場所を手で指定する（通常は自動で見つかる）。環境変数 `AUTODFU_CUBEIDE` / `AUTODFU_PROGRAMMER` / `AUTODFU_MAKE` / `AUTODFU_TOOLCHAIN` でも可 |

## ファームウェアから DFU に入る
`dfu.enter_serial` を設定すると、DFU デバイスが見つからないときにそのポートへ `enter_command` を送ってから待ちます（すでに DFU モードなら送りません）。
- 送る前に改行（`\r\n`）を1つ送ります。ボードを USB につないだ直後などにファームウェアが受け取った雑音の文字が残っていると、`DFU` がその後ろにつながって無視されるためです。
- 5 秒たっても DFU デバイスが現れなければ、要求をもう1回だけ送ります。
ファームウェア側は、受け取ったら「RAM に印を書いてリセット → 起動直後にシステムブートローダへジャンプ」します。
実装例: [examples/f767zi_dfu_test/dfu_entry.h](../examples/f767zi_dfu_test/dfu_entry.h)。システムメモリのアドレスは系列ごとに異なります（AN2606）。

## トレイアプリ（補助・任意）
CubeIDE を使わずに書き込みたいときのための補助ツールです。`pipx inject autodfu pystray pynput Pillow` で必要なパッケージを追加すると使えます。
```
autodfu-tray <プロジェクトフォルダ>      # Windows: コンソールなしで起動
autodfu tray <プロジェクトフォルダ>      # コンソール付きで起動
```
- ホットキー（既定 `Ctrl+Alt+U`、どのアプリが前面でも有効）で `autodfu run` を実行します。`--hotkey "<ctrl>+<shift>+f5"` で変更できます（pynput の書式）。
- アイコンの色で状態を表示します（灰: 待機 / 黄: 実行中 / 緑: 成功 / 赤: 失敗）。終わると通知と音でも知らせます。
- メニュー: ビルドのみ、書き込みのみ、プロジェクトの追加と切り替え、最後のログを開く。
- 設定: Windows は `%APPDATA%\AutoDFU\tray.json`、Linux は `~/.config/autodfu/tray.json`。同じフォルダに `tray.log`。
- 未保存のファイルはビルドされません。Linux の Wayland ではグローバルホットキーが使えません。

## CubeIDE プラグインのビルド（開発者向け）
```
autodfu setup                         # 紐づけ + プラグインのビルドとインストール（CubeIDE を閉じてから）
autodfu setup --uninstall
python -m autodfu.plugin              # ビルドだけ（~/.autodfu/eclipse/repository に p2 リポジトリを作る）
```
CubeIDE 同梱の Java ランタイムと ECJ コンパイラを使うので JDK は不要です。
CubeIDE は `dropins` フォルダを読まないため、p2（director）でインストールしています。
プラグインのソースは Python パッケージに含まれています（`src/autodfu/eclipse_plugin/`）。`~/.autodfu/eclipse/repository` を「Help > Install New Software > Add > Local...」で指定すれば、手動で入れることもできます。

## 開発環境
```
pip install -e .[tray]
python -m unittest discover -s tests -v
```

## 実機テスト用ファームウェア（NUCLEO-F767ZI）
2つあります。動作（LED の点滅、`DFU` / `VER` / B1 ボタン）はどちらも同じです。

| フォルダ | 内容 | 書き込み |
|---|---|---|
| [examples/f767zi_hal_dfu](../examples/f767zi_hal_dfu) | CubeIDE の「New STM32 Project」（NUCLEO-F767ZI、周辺回路は既定）で作った HAL のプロジェクト。DFU の処理は `main.c` の `USER CODE` だけに入っている（`AutoDFU` で検索）。STM32Cube FW_F7 V1.17.4 | CubeIDE に取り込んで F10（CubeIDE でビルド → `autodfu flash`） |
| [examples/f767zi_dfu_test](../examples/f767zi_dfu_test) | HAL を使わない小さなファームウェア（手書きの makefile） | `autodfu run`（AutoDFU が make でビルド） |

HAL 版を CubeIDE で開くには「File > Import > General > Existing Projects into Workspace」で `examples/f767zi_hal_dfu` を選びます（「Copy projects into workspace」は外す）。

[examples/f767zi_dfu_test](../examples/f767zi_dfu_test) は HAL を使わない小さなテスト用ファームウェアです。
LD1 を点滅させ、ST-LINK の仮想COMポート（USART3、115200bps）にビルド日時を出力します。`DFU` を受け取るか B1 ボタンが押されるとシステムブートローダに入り、`VER` でビルド日時を返します。
最初の1回だけ ST-LINK で書き込めば、あとは `autodfu run examples/f767zi_dfu_test` で User USB（CN13）経由で書き換えられます（`autodfu.json` の `enter_serial` は環境に合わせて変更）。

## 関連文書
- [要件定義書](requirements.md)
- [A案（トレイ）と B案（プラグイン）の比較と決定](comparison.md)
