# 動く壁紙の試作

Windowsがデスクトップの一部として認識しているモニターに、ゲームを無音で表示します。起動時に各モニターの位置と解像度を取得し、割り当てたゲームの縦横比に合わせ、モニターごとに最大4行の範囲で映像の端が切れにくい配置を選びます。映像は縦横比を保って各枠いっぱいに拡大し、はみ出した端を切り取ります。ソフトウェア描画のlibretroコアを使用します。

## Windows版の使い方

ZIPを展開し、2つのEXEと `_internal` を同じフォルダーに置いた状態で使います。PythonとRetroNativeSaverのインストールは不要です。

1. `RetroNativeWallpaperSettings.exe` を開き、「機種別」で使用する機種を有効にします。libretroコアのDLLとROMフォルダーを設定して保存します。機種によってはBIOSも指定します。
2. `RetroNativeWallpaper.exe` を起動します。コンソールを最小化しても壁紙は動き続けます。
3. 停止するときは起動したコンソールで `Ctrl+C` を押し、**はい**を選びます。

コアDLL・ROM・BIOSは手元のファイルを指定してください。RetroArchの実行ファイルも不要です。

## 壁紙専用の設定

設定は `%LOCALAPPDATA%\RetroNativeWallpaper\config.json` と、その下の `systems\*.json` に保存します。JSON形式と項目名はRetroNativeSaverと共通です。元のセーバー設定を初期値としてコピーする場合は、壁紙用の設定を作る前に `RetroNativeWallpaperSettings.exe --import-saver "E:\Emulator\RetroNativeSaver\config.json"` を実行します。ROM・コア・BIOSの参照先は共有できます。壁紙のログを有効にすると、壁紙のフォルダー内の `logs` に保存します。

壁紙では、複数モニター、最大行数、画面ごとの枠数上限、FPS、壁紙の輝度、タイトル表示、有効なソフトウェア描画機種、ROMフォルダー、コア設定を読み込みます。輝度は壁紙映像に適用され、0%で黒、100%で元の明るさになります。最大行数が0なら4行まで自動で選びます。セーバー専用の項目もJSON上で保持されます。

## 起動

設定済みの機種とROMフォルダーからゲームを選ぶ場合は、引数なしで起動します。

```powershell
.\RetroNativeWallpaper.exe
```

表示したいゲームを明示する場合は、従来どおり引数を指定できます。

```powershell
.\RetroNativeWallpaper.exe `
  --system-config "$env:LOCALAPPDATA\RetroNativeWallpaper\systems\nes.json" `
  --rom 'C:\ROMs\nes\Super Mario Bros. (World).zip' `
  --rom 'C:\ROMs\nes\Super Mario Bros. 3 (Japan).zip' `
  --rom 'C:\ROMs\nes\Gradius (Japan).zip' `
  --rom 'C:\ROMs\nes\Hoshi no Kirby - Yume no Izumi no Monogatari (Japan).zip'
```

`--system-config` を1回指定すると全ゲームで共有します。ゲームごとに設定を変える場合は、`--rom` と同じ数だけ、同じ順序で指定してください。`--rom` で指定したゲームは、メインモニターから順番に各画面へほぼ均等に振り分けます。空き枠には指定した機種のROMフォルダーから補充します。候補が少なければ、各画面に少なくとも1本を置いて、使えるROM数に合わせて配置を縮小します。ROMがモニターより少ない場合に限り、足りない画面で同じROMを再利用します。

起動したコンソールで `Ctrl+C` を押すと停止確認が出ます。**はい**で全画面を停止し、**いいえ**で表示を続けます。秒数を指定して自動停止する場合は `--seconds 30` のように追加します。停止するとWindowsの壁紙が見える状態に戻ります。ゲームの作業ファイルとセーブ先は一時フォルダーに置き、停止時に破棄します。

コンソールの `Ctrl+D` で、保存済みの共通設定と機種別JSONを読み直します。機種の有効・無効やROMフォルダーの変更を反映して、ゲームと配置を選び直します。`--rom` を指定して起動した場合は、指定のゲームを起動し直します。

コンソールの `Ctrl+L` でROM登録画面を開きます。表示中のゲームを選んで、お気に入りやブラックリストへの登録・解除ができます。登録先は壁紙専用プロファイルの `favorites.json` と `state\persistent_rom_blacklist.json` です。次回起動または `Ctrl+D` で、お気に入りを自動選択で優先し、ブラックリストのROMを候補から外します。

`RetroNativeWallpaperSettings.exe` の「お気に入り設定…」からは、壁紙で表示していないROMも登録できます。機種を選び、「ROM一覧から追加…」を開きます。タイトルやファイル名で検索し、個別または複数のROMを選択して「選択したROMを追加」を押し、最後に「保存」を押します。`Ctrl+L` と同じ壁紙専用のお気に入りに保存されます。

「このROMの自動入力」では、開始からの秒数とゲームボタン／キーボードのキーを複数手順で指定できます。登録済みのROMは一覧で選び、「自動入力を適用」から「保存」を押します。お気に入り優先が有効なとき、そのROMの起動時に実行します。

スクリーンセーバー作動中、ロック中、画面の消灯・減光中はゲームの処理と壁紙の描画を一時停止します。通常のデスクトップに戻り、画面が点灯したら続きを再開します。

Explorerが再起動したときや、モニターの位置・解像度・接続構成が変わったときは、通常デスクトップと表示先が利用できるまで待ち、各モニターの位置と解像度を取得し直して壁紙を自動で再配置します。このときゲームも起動し直します。画面が減って指定したROMが入りきらない間は、表示できる本数に絞ります。画面が戻れば指定したROMを再び配置します。復旧待ちの間も `Ctrl+C` で停止できます。

## ソースからビルド

配布ZIP内の `source.zip` には対応するソースとビルド手順が入っています。ビルドする環境で `python -m pip install -r requirements.txt` を実行し、`build_wallpaper.bat` を起動します。壁紙本体・設定アプリ・実行ライブラリが `dist\RetroNativeWallpaper` に生成されます。ソースを直接実行する場合は、それぞれ `python .\native_wallpaper.py` と `python .\wallpaper_settings.py` を使用できます。
