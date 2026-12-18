"""D2 extraction dialect (instrument fix 2026-12-18): header alone in one
fence, code in the immediately following fence — witnessed live (T05-B
slots 0/1: 28 KB of app.py discarded, file recorded 0 bytes).
RED-PROOF: pre-fix code returns app.py with EMPTY content for dialect cases."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import candidates as C  # noqa: E402


def test_d2_header_fence_then_language_fence():
    text = '```\nFILE: a.py\n```\n```python\nx=1\ny=2\n```'
    files, skipped = C.extract_files(text)
    assert files == {"a.py": "x=1\ny=2"}
    assert skipped == []


def test_d2_bare_following_fence():
    text = '```FILE: a.py\n```\n```\nimport os\n```'
    files, _ = C.extract_files(text)
    assert files == {"a.py": "import os"}


def test_old_dialects_unchanged():
    text = ('```FILE: b.py\nz=3\n```\nprose in between\n'
            '# FILE: comment dialect\n```\n# FILE: c.py\nw=4\n```\n'
            '```FILE: d.py\nq=1\n```\n```\nstray unheadered\n```')
    files, _ = C.extract_files(text)
    assert files["b.py"] == "z=3"
    assert files["c.py"] == "w=4"
    # content-present block does NOT adopt the following plain block
    assert files["d.py"] == "q=1"


def test_d2_empty_following_block_not_adopted():
    text = '```\nFILE: a.py\n```\n```\n```'
    files, _ = C.extract_files(text)
    assert files == {"a.py": ""}  # nothing to adopt: stays empty, as before
