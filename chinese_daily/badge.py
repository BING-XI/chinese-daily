"""Number badge on the pinned Task Manager icon via the Unity LauncherEntry D-Bus signal on KDE.
Windows has no equivalent signal, so no badge is shown there."""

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
