# Copilot Factory kit

The kit is the part of the factory that gets learned and versioned. It is mounted read-only into the agent
container at a recorded commit. Nothing here may come from benchmark tasks, their fixes or their hidden tests:
only from the repository's own public docs and code, and from general engineering practice.

| Folder | Holds | Who may change it |
|---|---|---|
| `skills/` | How to work: reproduce, choose tests, decide "ready" | fixed process; the improver does not change it |
| `companion/` | General habits that hold for any repository | improver |
| `knowledge/` | Facts about this repository, and short notes on earlier cases | improver |
| `checks/` | Small scripts the agent runs on its own work; they read `profile.env` | improver |

`profile.env` says which directories are source and tests and how tests are run. It belongs to the repository
pack (`kit_seed/repos/<name>`), not to the improver. `INDEX.md` is the only file the agent reads first.
Version tags (`v0`, `v1`, ...) are what the experiment records as `kit_version`.
