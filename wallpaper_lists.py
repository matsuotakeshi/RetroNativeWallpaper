"""Wallpaper-only favorites and blacklist using the Saver document formats."""

from pathlib import Path
import random

from favorites import favorite_candidates, load_favorites_snapshot
from file_transaction import file_locks
from rom_list_editor import read_state
from rom_list_policy import _persistent_blacklisted_roms, _rom_in_name_map
from saver_actions import add_favorite, blacklist_rom, remove_favorite, save_checked
from ui_text import tr
from wallpaper_config import profile_path


class WallpaperLists:
    def __init__(self, root):
        self.favorite_path = profile_path(root, "favorites.json")
        self.black_path = profile_path(root, "state/persistent_rom_blacklist.json")
        self.white_path = profile_path(root, "state/persistent_rom_whitelist.json")
        self.reload()

    def reload(self):
        self.favorites, _ = load_favorites_snapshot(self.favorite_path)
        self.blacklist = _persistent_blacklisted_roms(read_state(self.black_path, "black")[0])

    def blocked(self, system, rom):
        return any(
            _rom_in_name_map(self.blacklist, key, rom.name)
            for key in (system["id"], system.get("name", system["id"]))
        )

    def catalog_games(self, system, paths, *, randomize=False):
        """Return favorites first; optionally shuffle independently within each tier."""
        if "_favorite_startup_input" in system:
            system = system.copy()
            del system["_favorite_startup_input"]
        available = [path for path in paths if not self.blocked(system, path)]
        preferred = favorite_candidates(
            [system], {system["id"]: available}, self.favorites, log=lambda _: None
        )
        preferred_paths = {path for _, path in preferred}
        ordinary = [(system, path) for path in available if path not in preferred_paths]
        if randomize:
            random.shuffle(preferred)
            random.shuffle(ordinary)
        return preferred + ordinary

    def favorite(self, system, rom):
        return bool(
            favorite_candidates(
                [system],
                {system["id"]: [rom]},
                dict(self.favorites, enabled=True),
                log=lambda _: None,
            )
        )

    def toggle_favorite(self, system, rom):
        action = remove_favorite if self.favorite(system, rom) else add_favorite
        action(self.favorite_path, system, rom, {system["id"]: [rom]})
        self.reload()

    def toggle_blacklist(self, system, rom):
        if self.blocked(system, rom):
            with file_locks(self.black_path):
                state, original = read_state(self.black_path, "black")
                names = {system["id"].casefold(), system.get("name", system["id"]).casefold()}
                for key, entries in state["systems"].items():
                    if key.casefold() in names:
                        for filename, entry in entries.items():
                            if filename.casefold() == rom.name.casefold():
                                entry.update(blacklisted=False, manual_blacklisted=False)
                save_checked(self.black_path, state, original)
        else:
            blacklist_rom(self.black_path, self.white_path, None, system["id"], rom.name)
        self.reload()


class WallpaperListDialog:
    def __init__(self, profile, visible):
        import tkinter as tk
        from tkinter import ttk

        self.lists = WallpaperLists(profile)
        self.active = list(visible)
        self.root = tk.Tk()
        self.root.title(tr("RetroNativeWallpaper — ROM登録"))
        self.root.geometry("860x420")
        self.root.minsize(580, 300)
        self.closed = False
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Escape>", lambda _: self.close())
        frame = ttk.Frame(self.root, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=tr(
                "ゲームを選んで登録・解除します。選択への反映は次回起動またはCtrl+Alt+Shift+Rです。"
            ),
        ).pack(anchor="w")
        area = ttk.Frame(frame)
        area.pack(fill="both", expand=True, pady=8)
        self.view = ttk.Treeview(
            area, columns=("system", "game", "status"), show="headings", selectmode="browse"
        )
        for key, label, width in (
            ("system", "機種", 150),
            ("game", "ゲーム", 420),
            ("status", "登録状態", 180),
        ):
            self.view.heading(key, text=tr(label))
            self.view.column(key, width=width)
        scrollbar = ttk.Scrollbar(area, orient="vertical", command=self.view.yview)
        self.view.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.view.pack(side="left", fill="both", expand=True)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(
            buttons,
            text=tr("お気に入りを登録／解除"),
            command=lambda: self.change(self.lists.toggle_favorite),
        ).pack(side="left")
        ttk.Button(
            buttons,
            text=tr("ブラックリストを登録／解除"),
            command=lambda: self.change(self.lists.toggle_blacklist),
        ).pack(side="left", padx=6)
        ttk.Button(buttons, text=tr("閉じる"), command=self.close).pack(side="right")
        self.refresh()
        self.root.lift()
        self.root.focus_force()

    def refresh(self, selected=0):
        self.entries = []
        seen = set()
        self.view.delete(*self.view.get_children())
        stored_favorites = [
            (dict(id=item["system"]), Path(item["rom"])) for item in self.lists.favorites["items"]
        ]
        stored_blacklist = [
            (dict(id=system), Path(rom))
            for system, roms in self.lists.blacklist.items()
            for rom in sorted(roms)
        ]
        for system, rom in (*self.active, *stored_favorites, *stored_blacklist):
            key = system["id"].casefold(), rom.name.casefold()
            if key in seen:
                continue
            seen.add(key)
            index = len(self.entries)
            self.entries.append((system, rom))
            status = []
            if self.lists.favorite(system, rom):
                status.append(tr("お気に入り"))
            if self.lists.blocked(system, rom):
                status.append(tr("ブラックリスト"))
            self.view.insert(
                "",
                "end",
                iid=str(index),
                values=(system.get("name", system["id"]), rom.name, " / ".join(status)),
            )
        if self.entries:
            self.view.selection_set(str(min(selected, len(self.entries) - 1)))

    def change(self, action):
        from tkinter import messagebox

        selected = self.view.selection()
        if selected:
            index = int(selected[0])
            try:
                action(*self.entries[index])
                self.refresh(index)
            except (OSError, RuntimeError, ValueError) as exc:
                messagebox.showerror(tr("設定を保存できません"), str(exc), parent=self.root)

    def pump(self):
        if not self.closed:
            self.root.update()

    def close(self):
        if not self.closed:
            self.closed = True
            self.root.destroy()
