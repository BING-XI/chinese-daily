"""Number badge on the pinned Task Manager icon (the Unity LauncherEntry D-Bus signal KDE listens for).
Windows has no such signal, so there the badge is not shown (since 2026-12-07, for friends on Windows)."""

from __future__ import annotations

from .paths import APP_ID, WINDOWS

PATH = "/com/canonical/unity/launcherentry/chinese_daily"


def set_count(count: int) -> bool:
    if WINDOWS:
        return False
    from PySide6.QtDBus import QDBusConnection, QDBusMessage

    msg = QDBusMessage.createSignal(PATH, "com.canonical.Unity.LauncherEntry", "Update")
    msg.setArguments(
        [f"application://{APP_ID}.desktop", {"count": int(count), "count-visible": count > 0}]
    )
    return QDBusConnection.sessionBus().send(msg)
