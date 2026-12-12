# AutoDFU

STM32CubeIDE のプロジェクトを、コマンド1つで **ビルド → DFU書き込み → 実行開始** まで進めるツールです。
Windows と Linux に対応しています。要件は [docs/requirements.md](docs/requirements.md) にあります。

現在はステップ1（コアCLI）です。ホットキー常駐アプリ（A案）と Eclipse プラグイン（B案）は、このCLIを呼び出す形で作ります。

## 必要なもの
- Python 3.10 以上（コアは標準ライブラリだけで動きます）
- STM32CubeIDE（make と GNU Arm ツールチェーンをここから使います）
- STM32CubeProgrammer（無ければ CubeIDE に同梱の CLI を使います）
- Linux のみ: DFU デバイスを root なしで使うための udev ルール（STM32CubeProgrammer に同梱）

## インストール
```
pip install -e .
```

## 使い方
```
autodfu doctor  <プロジェクトフォルダ>   # 使うツールとパスを確認
autodfu init    <プロジェクトフォルダ>   # autodfu.json を作る（省略時は既定値で動く）
autodfu run     <プロジェクトフォルダ>   # ビルド → DFU書き込み → 実行開始
autodfu build | flash | list            # 個別の操作
```
`run` は DFU デバイスが見つかるまで待ちます（既定30秒）。その間に BOOT0 を押したまま RESET を押してください。

先に CubeIDE で一度その構成（Debug など）をビルドして、makefile を作っておく必要があります。
ソースファイルの追加・削除やビルド設定の変更をしたときも、CubeIDE でビルドし直して makefile を更新してください。

終了コード: 0 成功 / 1 ビルド失敗 / 2 デバイスなし・書き込み失敗 / 3 設定・ツールの問題 / 4 実行中。
最後の実行ログは `<プロジェクト>/.autodfu/last.log` に残ります。

## 設定（autodfu.json）
```json
{
  "build_config": "Debug",
  "artifact": null,
  "jobs": 0,
  "dfu": { "port": "auto", "wait_timeout": 30.0, "poll_interval": 0.5,
           "verify": true, "go": true, "go_address": "0x08000000", "load_address": "0x08000000" },
  "tools": { "cubeide_dir": null, "programmer_cli": null, "make": null, "toolchain_bin": null }
}
```
ツールが自動で見つからない場合は `tools` でパスを指定するか、環境変数 `AUTODFU_CUBEIDE` / `AUTODFU_PROGRAMMER` / `AUTODFU_MAKE` / `AUTODFU_TOOLCHAIN` を設定してください。

### ファームウェアからDFUに入る（ボタン操作なし）
`dfu.enter_serial` にシリアルポートを書くと、DFUデバイスが見つからないときにそのポートへ `enter_command`（既定 `DFU\r\n`）を送り、ボードがDFUモードに入るのを待ちます（`pip install -e .[serial]` が必要）。
ファームウェア側の実装例は [examples/f767zi_dfu_test/dfu_entry.h](examples/f767zi_dfu_test/dfu_entry.h) を参照してください。

## 実機テスト用ファームウェア（NUCLEO-F767ZI）
[examples/f767zi_dfu_test](examples/f767zi_dfu_test) は、HALを使わない小さなテスト用ファームウェアです。
LD1を点滅させ、ST-LINKの仮想COMポート（USART3、115200bps）にビルド日時を出力します。`DFU` を受け取るか、B1ボタンが押されるとシステムブートローダに入ります。
最初の1回だけ ST-LINK で書き込めば、あとは `autodfu run examples/f767zi_dfu_test` だけで User USB（CN13）経由で書き換えられます。
（`autodfu.json` の `enter_serial` は、お使いの環境のCOMポートに合わせて変更してください。）

## テスト
```
python -m unittest discover -s tests -v
```

## ライセンス
[MIT License](LICENSE)
