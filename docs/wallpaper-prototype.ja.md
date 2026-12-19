# 動く壁紙の試作

Windowsのメインモニター全体にゲームを無音で表示します。起動時にメインモニターのサイズと指定したゲームの映像の縦横比を取得し、最大4行の範囲で映像の端が最も切れにくい段組みを選びます。指定したゲームから順番に並べ、空き枠には使用中の機種設定のROMフォルダーから別のゲームを補充します。候補が少なければ、使用できる本数に収まる段組みを選びます。映像は縦横比を保って各枠いっぱいに拡大し、はみ出した端を切り取ります。ソフトウェア描画のlibretroコアを使用します。

```powershell
python .\native_wallpaper.py `
  --system-config 'E:\Emulator\RetroNativeSaver\systems\nes.json' `
  --rom 'C:\ROMs\nes\Super Mario Bros. (World).zip' `
  --rom 'C:\ROMs\nes\Super Mario Bros. 3 (Japan).zip' `
  --rom 'C:\ROMs\nes\Gradius (Japan).zip' `
  --rom 'C:\ROMs\nes\Hoshi no Kirby - Yume no Izumi no Monogatari (Japan).zip'
```

`--system-config` を1回指定すると全ゲームで共有します。ゲームごとに設定を変える場合は、`--rom` と同じ数だけ、同じ順序で指定してください。`--rom` は必ず表示したいゲームです。上の4本と同じ縦横比のゲームを1920×1080で表示する場合は、通常4列×3行になり、残り8本が自動で追加されます。

起動したコンソールで `Ctrl+C` を押すと停止確認が出ます。**はい**で全画面を停止し、**いいえ**で表示を続けます。秒数を指定して自動停止する場合は `--seconds 30` のように追加します。停止するとWindowsの壁紙が見える状態に戻ります。ゲームの作業ファイルとセーブ先は一時フォルダーに置き、停止時に破棄します。

Windowsの通常デスクトップを表示できるセッションが必要です。Explorerの表示先やメインモニターのサイズが変わると試作は停止します。再開するには同じコマンドで起動してください。
