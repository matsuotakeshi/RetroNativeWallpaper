# 動く壁紙の試作

Windowsのメインモニターで、指定した4本のゲームを2×2で無音表示します。左上、右上、左下、右下の順に `--rom` を指定します。ソフトウェア描画のlibretroコアを使用します。リポジトリ直下のPowerShellから実行します。

```powershell
python .\native_wallpaper.py `
  --system-config 'E:\Emulator\RetroNativeSaver\systems\nes.json' `
  --rom 'C:\ROMs\nes\Super Mario Bros. (World).zip' `
  --rom 'C:\ROMs\nes\Super Mario Bros. 3 (Japan).zip' `
  --rom 'C:\ROMs\nes\Gradius (Japan).zip' `
  --rom 'C:\ROMs\nes\Hoshi no Kirby - Yume no Izumi no Monogatari (Japan).zip'
```

`--system-config` を1回指定すると全ゲームで共有します。ゲームごとに設定を変える場合は、`--rom` と同じ順序で4回指定してください。`--rom` を1回指定すると、従来どおり1本をメインモニター全体に表示します。

起動したコンソールで `Ctrl+C` を押すと停止確認が出ます。**はい**で全画面を停止し、**いいえ**で表示を続けます。秒数を指定して自動停止する場合は `--seconds 30` のように追加します。停止するとWindowsの壁紙が見える状態に戻ります。ゲームの作業ファイルとセーブ先は一時フォルダーに置き、停止時に破棄します。

Windowsの通常デスクトップを表示できるセッションが必要です。Explorerの表示先やメインモニターのサイズが変わると試作は停止します。再開するには同じコマンドで起動してください。
