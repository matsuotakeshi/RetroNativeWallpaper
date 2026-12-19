# 動く壁紙の試作

Windowsのメインモニターで、指定したゲーム1本を無音で表示します。ソフトウェア描画のlibretroコアを使用します。ROMとシステム設定のJSONを指定して、リポジトリ直下のPowerShellから実行します。

```powershell
python .\native_wallpaper.py --system-config 'E:\Emulator\RetroNativeSaver\systems\nes.json' --rom 'C:\ROMs\nes\Super Mario Bros. (World).zip' --seconds 30
```

`--seconds` を省略すると、起動したコンソールで `Ctrl+C` を押すまで動きます。停止すると壁紙用ウィンドウが消え、Windowsの壁紙が見える状態に戻ります。ゲームの作業ファイルとセーブ先は一時フォルダーに置き、停止時に破棄します。

Windowsの通常デスクトップを表示できるセッションが必要です。Explorerの表示先やメインモニターのサイズが変わると試作は停止します。再開するには同じコマンドで起動してください。
