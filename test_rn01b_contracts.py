"""Regression contracts for the RN-01b shared runtime audit."""

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from favorite_titles import rom_rows
from settings_store import WALLPAPER_FOREGROUND_APPS
from worker_workspace import WorkerWorkspace


def locked_file_error() -> OSError:
    error = OSError("sharing violation")
    error.winerror = 32
    return error


class WorkspaceFixture(unittest.TestCase):
    def setUp(self):
        self.workspace = WorkerWorkspace()
        self.addCleanup(shutil.rmtree, self.workspace.path, ignore_errors=True)
        self.marker = self.workspace.path / "worker.tmp"
        self.marker.touch()


class SharedWorkspaceTests(WorkspaceFixture):
    def test_live_worker_without_job_retains_workspace(self):
        process = Mock()
        process.poll.return_value = None
        with self.assertRaises(RuntimeError):
            self.workspace.cleanup(Mock(), None, process)
        self.assertTrue(self.marker.is_file())

    def test_default_cleanup_propagates_sharing_violation(self):
        error = locked_file_error()
        with patch("worker_workspace.shutil.rmtree", side_effect=error) as remove:
            with self.assertRaises(OSError) as caught:
                self.workspace.cleanup(Mock(), None)
        self.assertIs(caught.exception, error)
        remove.assert_called_once_with(self.workspace.path)
        self.assertTrue(self.marker.is_file())

    def test_default_cleanup_does_not_start_retry_clock(self):
        with patch("worker_workspace.time.monotonic") as clock:
            self.workspace.cleanup(Mock(), None)
        clock.assert_not_called()
        self.assertFalse(self.workspace.path.exists())

    def test_opt_in_does_not_bypass_live_worker_protection(self):
        process = Mock()
        process.poll.return_value = None
        with self.assertRaises(RuntimeError):
            self.workspace.cleanup(Mock(), None, process, keep_locked_files=True)
        self.assertTrue(self.marker.is_file())


class WallpaperWorkspaceTests(WorkspaceFixture):
    def test_opt_in_cleanup_retries_transient_sharing_violation(self):
        remove_real = shutil.rmtree
        attempts = []

        def remove(path):
            attempts.append(path)
            if len(attempts) == 1:
                raise locked_file_error()
            remove_real(path)

        with (
            patch("worker_workspace.shutil.rmtree", side_effect=remove),
            patch("worker_workspace.time.monotonic", side_effect=[0.0, 0.1]),
            patch("worker_workspace.time.sleep") as sleep,
        ):
            self.workspace.cleanup(Mock(), None, keep_locked_files=True)
        self.assertEqual(attempts, [self.workspace.path, self.workspace.path])
        sleep.assert_called_once_with(0.1)
        self.assertFalse(self.workspace.path.exists())

    def test_opt_in_cleanup_retains_files_after_deadline(self):
        with (
            patch("worker_workspace.shutil.rmtree", side_effect=locked_file_error()) as remove,
            patch("worker_workspace.time.monotonic", side_effect=[0.0, 0.1, 2.0]),
            patch("worker_workspace.time.sleep") as sleep,
        ):
            self.workspace.cleanup(Mock(), None, keep_locked_files=True)
        self.assertEqual(remove.call_count, 2)
        sleep.assert_called_once_with(0.1)
        self.assertTrue(self.marker.is_file())

    def test_opt_in_cleanup_does_not_swallow_unrelated_errors(self):
        error = OSError("unexpected error")
        with patch("worker_workspace.shutil.rmtree", side_effect=error) as remove:
            with self.assertRaises(OSError) as caught:
                self.workspace.cleanup(Mock(), None, keep_locked_files=True)
        self.assertIs(caught.exception, error)
        remove.assert_called_once_with(self.workspace.path)
        self.assertTrue(self.marker.is_file())


class WallpaperSettingsContracts(unittest.TestCase):
    def test_foreground_executables_normalize_and_deduplicate(self):
        self.assertEqual(
            WALLPAPER_FOREGROUND_APPS.parse("  game.exe\nEditor.exe\nGAME.EXE\n\n"),
            ["GAME.EXE", "Editor.exe"],
        )

    def test_foreground_executables_reject_paths_and_non_executables(self):
        for value in ("C:\\Games\\game.exe", "game.txt", ".exe", ["bad/name.exe"], [1]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                WALLPAPER_FOREGROUND_APPS.parse(value)

    def test_favorites_scanner_uses_runtime_policy_without_mutating_system(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "roms"
            folder.mkdir()
            selected = folder / "selected.zip"
            rejected = folder / "rejected.zip"
            selected.touch()
            rejected.touch()
            system = {"id": "test", "rom_dir": "roms", "extensions": [".zip"]}
            scanner = Mock(return_value=[selected])

            rows = rom_rows(root, system, {}, scan=scanner)

            scanner.assert_called_once_with({**system, "rom_dir": str(folder)})
            self.assertEqual(system["rom_dir"], "roms")
            self.assertEqual(rows, [("selected.zip", "selected.zip", str(selected))])


if __name__ == "__main__":
    unittest.main()
