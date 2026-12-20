---
name: patroni-old-python
description: Patroni still supports old Python versions; the syntax and library features to avoid.
---
# skill.patroni-old-python: write code that runs on old Pythons

Patroni supports Python 3.6 and later (see `knowledge.repo`). Code that works on your Python may fail on the oldest one.

Do not use in source files under `patroni/`:
- the walrus operator `:=` (3.8)
- `match` statements and `X | Y` type unions (3.10)
- built-in generics such as `list[int]` or `dict[str, int]` in annotations (3.9); use what the file already uses
  (`typing` forms or type comments)
- the dict merge operator `|` (3.9), `str.removeprefix` and `str.removesuffix` (3.9)

Before you use a library feature, check which versions of Python and of the library the project supports.
When unsure, copy how the neighbouring code does the same thing.
