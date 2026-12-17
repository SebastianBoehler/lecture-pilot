import os
from pathlib import Path

import pytest

from lecturepilot.core.durable_files import atomic_write_text


def test_failed_replace_does_not_close_a_reused_descriptor(tmp_path, monkeypatch):
    destination = tmp_path / "file"
    destination.write_text("original")
    reused = None

    def fail_replace(source, target):
        nonlocal reused
        reused = os.open(destination, os.O_RDONLY)
        raise OSError("failed replace")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="failed replace"):
        atomic_write_text(destination, "updated")
    assert os.read(reused, 8) == b"original"
    os.close(reused)
    assert not list(tmp_path.glob(".write-*"))
