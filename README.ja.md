# RetroNativeWallpaper

[English](README.md) · [紹介サイト](https://retronativewallpaper.site/ja.html) · [リリース](https://github.com/matsuotakeshi/RetroNativeWallpaper/releases)

Windowsのデスクトップアイコンの背後に、レトロゲームを無音の動く壁紙として表示します。複数のモニターへのタイル配置、モニターが覆われたときの一時停止、ROMの自動切り替えに対応します。

[RetroNativeSaver](https://github.com/matsuotakeshi/RetroNativeSaver)から派生した壁紙版です。壁紙本体、設定アプリ、設定プロファイル、リリースは壁紙版専用です。

現在の版は **v0.2.0** です。

## 使い始める

1. Windows x64版のZIPを展開し、2つのEXEと `_internal` フォルダーを同じ場所に置きます。
2. `RetroNativeWallpaperSettings.exe` で使う機種を有効にし、ソフトウェア描画対応のlibretroコアDLLとROMフォルダーを指定して保存します。必要な機種ではBIOSも指定します。
3. `RetroNativeWallpaper.exe` を起動します。タスクバーの通知領域から設定を開く、再読み込みする、壁紙を停止する操作ができます。

コアDLL・ROM・BIOSは手元のファイルを指定してください。Python、RetroArch本体、RetroNativeSaver本体のインストールは不要です。

- `Ctrl+Alt+Shift+R` で設定を再読み込みします。
- `Ctrl+Alt+Shift+L` でお気に入り・ブラックリストの登録画面を開きます。
- 壁紙のコンソールで `Ctrl+C` を押すと停止の確認が表示されます。

設定、起動、自動切り替え、ビルドは[詳しい使い方](docs/wallpaper-prototype.ja.md)を参照してください。ライセンスは [LICENSE](LICENSE)、[COPYRIGHT](COPYRIGHT)、[第三者コードの表示](THIRD_PARTY_NOTICES.md)に記載しています。
