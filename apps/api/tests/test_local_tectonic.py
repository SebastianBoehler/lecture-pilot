from hashlib import sha256
from io import BytesIO
import tarfile
from zipfile import ZipFile

import httpx
import pytest

from lecturepilot.sources import local_tectonic as local
from lecturepilot.sources.latex_compilation_client import LatexCompilationError


def _release() -> bytes:
    script = b"""#!/bin/sh
set -eu
test -z "${OPENAI_API_KEY:-}"
test "$HOME/source" = "$PWD"
test "$TMPDIR" = "$HOME"
case " $* " in *" --untrusted "*) ;; *) exit 5 ;; esac
case " $* " in *" --only-cached "*) exit 6 ;; esac
test "$(ulimit -t)" != unlimited
printf '%%PDF-1.7\n' > "$HOME/output/result.pdf"
"""
    blob = BytesIO()
    with tarfile.open(fileobj=blob, mode="w:gz") as tgz:
        info = tarfile.TarInfo("tectonic")
        info.size = len(script)
        tgz.addfile(info, BytesIO(script))
    return blob.getvalue()


def _archive():
    job = BytesIO()
    with ZipFile(job, mode="w") as archive:
        archive.writestr("slides.tex", "Example")
    job.seek(0)
    return job


def test_local_binary_verified_on_download_and_reuse(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "private")
    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setattr(local.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(local.platform, "system", lambda: "Darwin")
    data = _release()
    monkeypatch.setitem(local.DIGESTS, "aarch64-apple-darwin", sha256(data).hexdigest())
    responses = [b"corrupt", data]

    def respond(request):
        assert request.url.path.endswith("tectonic-0.16.9-aarch64-apple-darwin.tar.gz")
        return httpx.Response(200, content=responses.pop(0))

    with httpx.Client(transport=httpx.MockTransport(respond)) as network:
        monkeypatch.setattr(httpx, "stream", lambda method, url, **kw: network.stream(method, url))
        with pytest.raises(LatexCompilationError, match="checksum"):
            local.compile_local(_archive(), "slides.tex")
        assert not list(tmp_path.rglob("*.tar.gz"))
        for _ in range(2):
            assert local.compile_local(_archive(), "slides.tex").startswith(b"%PDF")
        assert not responses
        with pytest.raises(LatexCompilationError, match="failed"):
            local.compile_local(_archive(), "../slides.tex")
