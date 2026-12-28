"""Product-specific UI translations, layered into the shared dictionary."""

PRODUCT_GENERAL_TEXT = {
    "RetroNativeWallpaper — 設定": "RetroNativeWallpaper — Settings",
    "保存後は、通知領域の「設定を再読み込み」、Ctrl+Alt+Shift+R、または次回起動で反映されます。": (
        "After saving, use Reload Settings in the notification area, press "
        "Ctrl+Alt+Shift+R, or restart the wallpaper."
    ),
    "{v0}ファイルを保存しました。壁紙はCtrl+Alt+Shift+Rでも設定を読み直せます。": (
        "Saved {v0} file(s). Press Ctrl+Alt+Shift+R to reload the wallpaper settings."
    ),
    "モニターの解像度とゲームの縦横比を起動時に取得します。縦の最大行数は4です。": (
        "Display resolutions and game aspect ratios are detected at startup. Each "
        "display uses at most four rows."
    ),
    "縦の最大行数（0: 自動、上限4）": "Maximum rows (0: automatic, up to 4)",
    "モニターごとの最大枠数": "Maximum tiles per monitor",
    "映像の上限 FPS": "Maximum display FPS",
    "壁紙の輝度（%）": "Wallpaper brightness (%)",
    "ROMの自動切り替えを有効にする": "Rotate ROMs automatically",
    "覆われたモニターの壁紙を一時停止する": "Pause wallpaper on covered monitors",
    "再生条件": "Playback Rules",
    "デスクトップ表示時のみ再生する": "Play only when the desktop is in the foreground",
    "指定アプリが前面にあるとき一時停止する": "Pause when a listed application is in the foreground",
    "バッテリー駆動中は一時停止する": "Pause while on battery power",
    "リモートデスクトップ接続中は一時停止する": "Pause during a Remote Desktop session",
    "停止対象のEXE名（1行に1つ）": "Executable names to pause for (one per line)",
    "デスクトップ表示時のみ再生する設定は、前面ウィンドウがあるモニターだけを一時停止します。\n指定アプリ・バッテリー・リモートデスクトップの条件は全モニターに適用します。": (
        "The desktop-only rule pauses the monitor with the foreground window.\nThe "
        "listed app, battery, and Remote Desktop rules apply to all monitors."
    ),
    "パスを含まないEXEファイル名を1行に1つ": "one executable name per line, without a directory",
    "設定を開く…": "Open Settings…",
    "設定を再読み込み": "Reload Settings",
    "全タイルをシャッフル": "Shuffle All Tiles",
    "壁紙を停止…": "Stop Wallpaper…",
    "サインイン時の自動起動": "Start at Windows sign-in",
    "登録": "Register",
    "登録を削除": "Remove Registration",
    "未登録": "Not registered",
    "この壁紙とプロファイルで登録済み": "Registered for this wallpaper and profile",
    "別の配置先またはプロファイルで登録済み": "Registered for another location or profile",
    "同じ名前で別のアプリが登録されています。": "Another app is registered under the same name.",
    "自動起動の登録を変更できません。": "Unable to change the startup registration.",
    "自動起動の登録状態を読み取れません。\n{v0}": "Unable to read the startup registration.\n{v0}",
    "自動起動のコマンドが長すぎます。壁紙の配置先またはプロファイルのパスを短くしてください。": (
        "The startup command is too long. Shorten the wallpaper or profile path."
    ),
    "起動に必要なファイルが見つかりません。\n{v0}": "A file required to launch the wallpaper is missing.\n{v0}",
    "壁紙はすでに起動しています。": "The wallpaper is already running.",
    "設定画面を開けませんでした。": "Unable to open settings.",
    "RetroNativeWallpaper — ROM登録": "RetroNativeWallpaper — ROM lists",
    "ゲームを選んで登録・解除します。選択への反映は次回起動またはCtrl+Alt+Shift+Rです。": (
        "Select a game to add or remove it. Changes apply on restart or Ctrl+Alt+Shift+R."
    ),
    "ゲーム": "Game",
    "登録状態": "List status",
    "お気に入りを登録／解除": "Toggle favorite",
    "ブラックリストを登録／解除": "Toggle blacklist",
    "壁紙は一時セーブ領域を使います。機種IDは維持されます。": (
        "The wallpaper uses temporary save storage. The system ID is preserved."
    ),
    "機種別の表示時間とランダム幅は「全般」より優先されます。配置と上限FPSは「全般」の設定を使います。": (
        "System duration and jitter override General. Layout and the FPS cap use General settings."
    ),
    "壁紙の次回起動時にROMフォルダーを読み込みます。": "ROM folders are scanned the next time the wallpaper starts.",
}

PRODUCT_SYSTEM_TEXT = {
    "お気に入り設定…": "Favorite Settings…",
    "RetroNativeWallpaper — お気に入り設定": "RetroNativeWallpaper — Favorite Settings",
    "お気に入りを有効にする": "Enable favorites",
    "機種を選び、ROM一覧から追加してください。ブラックリストへの登録が優先されます。": (
        "Select a system and add ROMs from its list. The blacklist takes precedence."
    ),
    "ROM一覧から追加…": "Add from ROM List…",
    "機種別設定で機種を有効にし、ROMフォルダーとコアを設定してください。": (
        "Enable a system and configure its ROM folder and core in System Settings."
    ),
}
