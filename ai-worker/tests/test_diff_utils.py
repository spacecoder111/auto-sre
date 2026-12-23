"""Tests for unified git diff sanitization and safety validation."""

from app.diff_utils import extract_modified_files, strip_markdown_fences, validate_unified_diff

VALID_DIFF = """diff --git a/app/orders.py b/app/orders.py
index 1111111..2222222 100644
--- a/app/orders.py
+++ b/app/orders.py
@@ -1,3 +1,5 @@
 def avg(total, qty):
+    if qty == 0:
+        return 0.0
     return total / qty
"""


def test_strips_markdown_fences_and_validates() -> None:
    wrapped = f"```diff\n{VALID_DIFF}```"
    cleaned = strip_markdown_fences(wrapped)
    assert not cleaned.startswith("```")
    ok, sanitized, err = validate_unified_diff(wrapped)
    assert ok is True
    assert err == ""
    assert sanitized.startswith("diff --git a/app/orders.py b/app/orders.py")


def test_rejects_path_traversal() -> None:
    evil = """diff --git a/../../etc/passwd b/../../etc/passwd
--- a/../../etc/passwd
+++ b/../../etc/passwd
@@ -1,1 +1,1 @@
-root:x:0:0
+hacked
"""
    ok, _, err = validate_unified_diff(evil)
    assert ok is False
    assert "Unsafe" in err


def test_rejects_absolute_path() -> None:
    evil = """diff --git a/foo.py b/foo.py
--- /etc/hosts
+++ /etc/hosts
@@ -1,1 +1,1 @@
-a
+b
"""
    ok, _, err = validate_unified_diff(evil)
    assert ok is False
    assert "Unsafe" in err


def test_rejects_missing_hunk_header() -> None:
    bad = "--- a/app/x.py\n+++ b/app/x.py\n+print('hi')\n"
    ok, _, err = validate_unified_diff(bad)
    assert ok is False
    assert "hunk headers" in err


def test_extract_modified_files() -> None:
    assert extract_modified_files(VALID_DIFF) == ["app/orders.py"]


def test_preserves_blank_context_line_at_end_of_hunk() -> None:
    patch = VALID_DIFF + " \n"
    assert strip_markdown_fences(patch) == patch
    assert strip_markdown_fences(f"```diff\n{patch}```") == patch
