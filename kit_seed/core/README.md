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

## Skill layout and where it comes from

Each skill is a folder, `skills/<name>/SKILL.md`, with `name` and `description` in the frontmatter, and any
script or template for it can sit beside it. This is the layout Warp's factories use
(https://docs.warp.dev/factories/factory-skills). `INDEX.md` still lists every skill by id, because the agent
reads the index first; a skill that is not listed there is not offered.

`skills/code-quality` is a skill of its own: the standard the reviewer judges against, with the severities
critical, important, suggestion and nit (from Warp's code-review skill, adapted; see
https://github.com/warpdotdev/warp-factory-examples). Warp's scoping gates, spec approval, duplicate-work
search and UI proof are deliberately not used: a benchmark run has no user to ask and no UI.

## Prompts follow Warp's layout too

The prompts the driver gives the agent are laid out like Warp's stage prompts: Outcome, Skills, Procedure,
Outputs, Honesty, Boundaries (see `examples/warp-default-blueprint/factory.yaml` in
https://github.com/warpdotdev/warp-factory-examples). The reviewer is told to treat the change and the author's
notes as claims to verify. Skills are found through `INDEX.md`; a prompt never names a skill path. Warp keeps
procedures, general rules and skills in three separate places; ours still repeat some method in the prompt and
in the skills, on purpose, until a measured version removes it.
