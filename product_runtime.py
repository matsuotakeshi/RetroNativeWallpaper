"""Product-specific settings for the shared native runtime."""

import os


def initialize_logging(app_dir, argv, version):
    if os.environ.get("RNS_EMBEDDED_RUNTIME") == "wallpaper":
        return app_dir / "logs", None, None
    from log_output import start_runtime_logging

    return start_runtime_logging(app_dir, argv, version)


def startup_input_now(core, monotonic):
    return getattr(core, "_startup_input_clock", monotonic)()


def make_start_twice(sid):
    from startup_input import StartTwice

    return StartTwice(interval_seconds=2.0 if sid == "megacd" else 1.0)
