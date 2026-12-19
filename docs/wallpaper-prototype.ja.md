# 動く壁紙の試作

Windowsがデスクトップの一部として認識しているモニターに、ゲームを無音で表示します。起動時に各モニターの位置と解像度を取得し、割り当てたゲームの縦横比に合わせ、モニターごとに最大4行の範囲で映像の端が切れにくい配置を選びます。映像は縦横比を保って各枠いっぱいに拡大し、はみ出した端を切り取ります。ソフトウェア描画のlibretroコアを使用します。

```powershell
python .\native_wallpaper.py `
  --system-config 'E:\Emulator\RetroNativeSaver\systems\nes.json' `
  --rom 'C:\ROMs\nes\Super Mario Bros. (World).zip' `
  --rom 'C:\ROMs\nes\Super Mario Bros. 3 (Japan).zip' `
  --rom 'C:\ROMs\nes\Gradius (Japan).zip' `
  --rom 'C:\ROMs\nes\Hoshi no Kirby - Yume no Izumi no Monogatari (Japan).zip'
```

`--system-config` を1回指定すると全ゲームで共有します。ゲームごとに設定を変える場合は、`--rom` と同じ数だけ、同じ順序で指定してください。`--rom` で指定したゲームは、メインモニターから順番に各画面へほぼ均等に振り分けます。空き枠には指定した機種のROMフォルダーから補充します。候補が少なければ、各画面に少なくとも1本を置いて、使えるROM数に合わせて配置を縮小します。ROMがモニターより少ない場合に限り、足りない画面で同じROMを再利用します。

起動したコンソールで `Ctrl+C` を押すと停止確認が出ます。**はい**で全画面を停止し、**いいえ**で表示を続けます。秒数を指定して自動停止する場合は `--seconds 30` のように追加します。停止するとWindowsの壁紙が見える状態に戻ります。ゲームの作業ファイルとセーブ先は一時フォルダーに置き、停止時に破棄します。

Windowsの通常デスクトップを表示できるセッションが必要です。実行中にExplorerの表示先やモニターの位置・解像度・接続構成が変わると停止します。同じコマンドで再起動すると、新しい構成を取得して配置します。
