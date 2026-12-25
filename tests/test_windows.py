"""What lets the app run on Windows, as far as it can be checked here (added 2026-12-07, for friends
on Windows; the Windows test run on GitHub checks the rest)."""

import importlib
import os

from chinese_daily import autostart, paths


def test_the_instance_is_named_without_a_user_id(monkeypatch):
    """Windows has no os.getuid, which named the instance until 2026-12-07 and stopped the app there."""
    from chinese_daily import app

    try:
        monkeypatch.delattr(os, "getuid", raising=False)  # as on Windows
        monkeypatch.setattr("getpass.getuser", lambda: "friend")
        importlib.reload(app)
        assert app.SOCKET_NAME.startswith("chinese-daily-") and "friend" not in app.SOCKET_NAME
        assert len(app.USER) == 8
    finally:
        monkeypatch.undo()
        importlib.reload(app)
    if hasattr(os, "getuid"):
        assert app.USER == str(os.getuid())


def test_the_speech_models_are_looked_for_where_hugging_face_puts_them(monkeypatch, tmp_path):
    """HF_HUB_CACHE, else HF_HOME's hub, else the default cache, which a friend's machine uses."""
    for name in ("HF_HUB_CACHE", "HF_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert paths.hf_hub_cache() == tmp_path / "cache" / "huggingface" / "hub"
    assert not paths.model_cached("charsiu/zh_xlsr_fc_10ms")
    model_dir = tmp_path / "cache" / "huggingface" / "hub" / "models--charsiu--zh_xlsr_fc_10ms"
    model_dir.mkdir(parents=True)
    assert not paths.model_cached("charsiu/zh_xlsr_fc_10ms")  # empty dir from an interrupted download
    snap = model_dir / "snapshots" / "abc123"
    snap.mkdir(parents=True)
    (snap / "config.json").write_text("{}", encoding="utf-8")
    assert paths.model_cached("charsiu/zh_xlsr_fc_10ms")
    monkeypatch.setenv("HF_HOME", str(tmp_path / "home"))
    assert paths.hf_hub_cache() == tmp_path / "home" / "hub"
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    assert paths.hf_hub_cache() == tmp_path / "hub"


def test_a_windows_shortcut_runs_the_app_in_the_projects_folder(tmp_path):
    parts = autostart.shortcut_parts(tmp_path / "Chinese Daily.lnk", "--tray")
    assert parts["CD_ARGS"] == "-m chinese_daily.app --tray"
    assert parts["CD_DIR"] == str(paths.PROJECT) and parts["CD_LINK"].endswith("Chinese Daily.lnk")
    assert autostart.shortcut_parts(tmp_path / "x.lnk")["CD_ARGS"] == "-m chinese_daily.app"
    assert all("$env:" + key in autostart.SHORTCUT for key in parts)  # each part reaches PowerShell
