from factory_poc.services.patch import drop_files, files_in_patch

PATCH = (
    "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-x\n+y\n"
    "diff --git a/tests/test_a.py b/tests/test_a.py\n--- a/tests/test_a.py\n"
    "+++ b/tests/test_a.py\n@@ -1 +1 @@\n-x\n+y\n"
)


def test_files_in_patch() -> None:
    assert files_in_patch(PATCH) == {"src/a.py", "tests/test_a.py"}


def test_drop_files_splits_cleanly() -> None:
    kept, removed = drop_files(PATCH, {"tests/test_a.py"})
    assert files_in_patch(kept) == {"src/a.py"}
    assert files_in_patch(removed) == {"tests/test_a.py"}
    assert kept + removed == PATCH
