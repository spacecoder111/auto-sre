"""Tests for sandbox runner diff application and verification behavior."""

import subprocess
from pathlib import Path

from app.config import Settings
from app.sandbox_runner import run_sandbox_verification


def _init_sample_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "math_ops.py").write_text(
        "def safe_div(a: float, b: float) -> float:\n"
        "    return a / b\n",
        encoding="utf-8",
    )
    tests_dir = repo_dir / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_math.py").write_text(
        "from math_ops import safe_div\n\n"
        "def test_normal():\n"
        "    assert safe_div(10, 2) == 5.0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "add", "-A"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(repo_dir), check=True)


def test_applies_valid_patch_and_regression_test(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_sample_repo(repo)
    settings = Settings(sandbox_use_local_fallback=True, sandbox_timeout_seconds=15)

    fix_diff = """diff --git a/math_ops.py b/math_ops.py
--- a/math_ops.py
+++ b/math_ops.py
@@ -1,2 +1,4 @@
 def safe_div(a: float, b: float) -> float:
+    if b == 0:
+        return 0.0
     return a / b
"""
    test_diff = """diff --git a/tests/test_reg.py b/tests/test_reg.py
new file mode 100644
--- /dev/null
+++ b/tests/test_reg.py
@@ -0,0 +1,4 @@
+from math_ops import safe_div
+
+def test_zero():
+    assert safe_div(10, 0) == 0.0
"""

    res = run_sandbox_verification(repo, patch_diff=fix_diff, test_diff=test_diff, settings=settings)
    assert res.passed is True
    assert "2 passed" in res.stdout


def test_rejects_invalid_diff_before_running_pytest(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_sample_repo(repo)
    settings = Settings(sandbox_use_local_fallback=True, sandbox_timeout_seconds=15)

    res = run_sandbox_verification(repo, patch_diff="not a diff", settings=settings)
    assert res.passed is False
    assert res.error_reason == "patch_apply_failed"


def test_archive_omits_local_secrets(tmp_path: Path) -> None:
    import io
    import tarfile
    from app.sandbox_runner import _build_workspace_tar

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/config").write_text("credentials")
    (tmp_path / ".env").write_text("key")
    (tmp_path / ".env.private").mkdir()
    (tmp_path / ".env.private" / "nested").write_text("secret")
    (tmp_path / "source.py").write_text("number = 42")
    with tarfile.open(fileobj=io.BytesIO(_build_workspace_tar(tmp_path))) as tar:
        assert tar.getnames() == ["source.py"]


def test_unreachable_docker_daemon_returns_failure(tmp_path: Path, monkeypatch) -> None:
    import docker
    from app.sandbox_runner import _run_in_docker

    def unavailable():
        raise docker.errors.DockerException("offline")

    monkeypatch.setattr(docker, "from_env", unavailable)
    result = _run_in_docker(tmp_path, Settings(), ["pytest"])
    assert not result.passed and result.error_reason == "docker_error"
