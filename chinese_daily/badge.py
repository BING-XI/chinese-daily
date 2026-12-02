"""Number badge on the pinned Task Manager icon (the Unity LauncherEntry D-Bus signal KDE listens for)."""

from __future__ import annotations

from PySide6.QtDBus import QDBusConnection, QDBusMessage

from .paths import APP_ID

PATH = "/com/canonical/unity/launcherentry/chinese_daily"


def set_count(count: int) -> bool:
    msg = QDBusMessage.createSignal(PATH, "com.canonical.Unity.LauncherEntry", "Update")
    msg.setArguments(
        [f"application://{APP_ID}.desktop", {"count": int(count), "count-visible": count > 0}]
    )
    return QDBusConnection.sessionBus().send(msg)
