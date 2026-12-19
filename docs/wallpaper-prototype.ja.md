# 動く壁紙の試作

Windowsのメインモニターで、指定したゲームを無音で表示します。起動時に画面のサイズと各ゲームの最初の映像のアスペクト比を取得します。ゲームを各行にほぼ同数ずつ並べ、1〜4行の候補から映像の表示面積が最も大きい配置を選びます。各行では左から右へ、行は上から下へ `--rom` の順に並びます。ゲーム映像の縦横比は保たれます。ソフトウェア描画のlibretroコアを使用します。リポジトリ直下のPowerShellから実行します。

```powershell
python .\native_wallpaper.py `
  --system-config 'E:\Emulator\RetroNativeSaver\systems\nes.json' `
  --rom 'C:\ROMs\nes\Super Mario Bros. (World).zip' `
  --rom 'C:\ROMs\nes\Super Mario Bros. 3 (Japan).zip' `
  --rom 'C:\ROMs\nes\Gradius (Japan).zip' `
  --rom 'C:\ROMs\nes\Hoshi no Kirby - Yume no Izumi no Monogatari (Japan).zip'
```

`--system-config` を1回指定すると全ゲームで共有します。ゲームごとに設定を変える場合は、`--rom` と同じ数だけ、同じ順序で指定してください。表示するゲームの数は `--rom` の指定回数で決まります。1回ならメインモニター全体に1本を表示します。

起動したコンソールで `Ctrl+C` を押すと停止確認が出ます。**はい**で全画面を停止し、**いいえ**で表示を続けます。秒数を指定して自動停止する場合は `--seconds 30` のように追加します。停止するとWindowsの壁紙が見える状態に戻ります。ゲームの作業ファイルとセーブ先は一時フォルダーに置き、停止時に破棄します。

Windowsの通常デスクトップを表示できるセッションが必要です。Explorerの表示先やメインモニターのサイズが変わると試作は停止します。再開するには同じコマンドで起動してください。
