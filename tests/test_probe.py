import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

SPEC = importlib.util.spec_from_file_location("probe", Path(__file__).resolve().parents[1] / "tools" / "probe.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


@pytest.mark.parametrize("status, body", [(403, b"{}"), (429, b"{}"), (200, b"<html>are you human?</html>")])
def test_a_refusal_ends_the_probe_without_a_retry(tmp_path, monkeypatch, status, body):
    calls = []

    def get(url, **kw):
        calls.append((url, kw["retries"]))
        return SimpleNamespace(status=status, body=body)

    monkeypatch.setattr("scrapling.fetchers.Fetcher.get", get)
    monkeypatch.setattr(probe, "OUT", tmp_path)
    assert "STOPPED" in probe.probe("dabble")
    assert [retries for _, retries in calls] == [1]  # one request, one attempt


def test_only_the_platforms_being_built_are_asked_unless_another_is_named(monkeypatch):
    asked = []
    monkeypatch.setattr(probe, "probe", lambda platform: asked.append(platform) or platform)
    probe.main([])
    assert sorted(asked) == ["sleeper", "underdog"]
    probe.main(["parlayplay"])
    assert asked[-1] == "parlayplay"
