# Kit index

Every path below is under `/kit`. Pages are plain files: read them with `cat`, do not guess from their names.

## The rules that matter most (read these now; they are short)
- Fix the cause where it lives, not only where you saw the symptom.
- Write a test that fails for the issue's reason before you change source. Never edit an existing test to make it pass.
- List every other place that uses the broken value (`check.siblings`) and decide for each whether it needs the same change.
- Do not change log text, output formats, defaults or ordering unless the issue asks.
- A new setting needs the code, its validation and its documentation.
- In root_cause.md keep a line that starts exactly with `Other places checked:`, then one line per other file: its name, one line of code copied from it in backticks, and a sentence on what it does after your fix and whether it needs the same change. Do not rename that label: the harness looks for those words.
  Example of one such line (made up; write yours for the real file): - src/shared/loader.py: `value = settings.get("port")`: after my fix this still reads the full dict, so no change is needed.
- The test you write must call the entry point your plan names (the outermost function the issue describes), not only a helper that your fix changed. If you cannot, say why in your notes: the reviewer checks this.
- Say what you did NOT verify.
{{REPO_ESSENTIALS}}

## Full pages (open them when the rules above are not enough)
`cat /kit/companion/engineering.md /kit/knowledge/repo.md /kit/knowledge/cases.md {{REPO_SKILLS}}`
These are the full versions of the rules above. Say which pages you read.

## Before you edit (do these every time)
1. Read the area page for your issue: the knowledge list below says "Open for ..." for each page, so pick the one that matches,
   for example `cat /kit/knowledge/<page>.md`.
   Also read `/out/relevant/RELEVANT.md`: the earlier lessons that match your issue by words (carry out their checks), and a short list of the other lessons (apply one only if its 'When' really fits your issue).
   Look in the cases page for an earlier case in the same area as your issue.
2. Follow `skill.reproduce`. Do not stop at the first place that explains the symptom: first list every place that
   produces or uses the broken value (grep for the names; other backends, modes, runtime versions, callers).
3. A quick fix is a warning sign. A good fix usually takes most of the time you have: read the neighbouring code and its tests,
   decide for each sibling path whether it needs the same change, and test the real behaviour, not only a mock of your new branch.
4. Once you know which files you will change, and before your first edit, open the matching skill (listed under skills/ below, and in the full pages
   command above) and follow its checklist. If none matches, say so in your notes.

## Before you say "ready" (every time)
- Run `check.siblings`: it lists the files that use the names you changed and the files that usually change together with yours, and prints an "Other places checked:" skeleton. Open each file, then fill in one line per file.
- Run `check.existing-tests`: it lists the tests that already cover what you changed. Run them against your change: an existing test that fails means your change is probably wrong or too broad, so fix the source. An existing test that asserts exactly the behaviour the issue calls wrong must be updated: name it on an `Existing tests changed:` line in root_cause.md. Do not rewrite any other existing test to agree with your change.
- Run `check.nearby-tests`, `check.source-only`, `check.lint`.
- Read `skill.ready` and `skill.code-quality`. In your verdict reason, name the sibling paths you checked and what you decided for each.
- Do not call a patch ready only because your own test passes: say what you did NOT verify.

## skills/
- `skill.reproduce` (skills/reproduce/SKILL.md): write a failing test for the issue before changing code; how to investigate.
- `skill.choose-tests` (skills/choose-tests/SKILL.md): pick which tests to run, and when to stop.
- `skill.ready` (skills/ready/SKILL.md): the rule for calling a patch ready, and what to write in verdict.json.
- `skill.code-quality` (skills/code-quality/SKILL.md): the standard your change is judged against; read it before you say ready.

## companion/ (habits for any repository)
- `companion.engineering` (companion/engineering.md): general rules for editing code. ALWAYS.

## knowledge/ (this repository)
- `knowledge.repo` (knowledge/repo.md): what this repository is and its local rules. ALWAYS.
- `knowledge.cases` (knowledge/cases.md): short notes on earlier cases: symptom, what was tried, why it fell short, area. ALWAYS.
{{REPO_INDEX}}

## checks/
- `check.siblings` (checks/siblings.sh): list other places that use the names you changed and the files that usually changed in the same past commits; it prints a skeleton for the "Other places checked:" line.
- `check.existing-tests` (checks/existing_tests.sh): list the existing tests that use the functions you changed, so you can run them against your change.
- `check.nearby-tests` (checks/nearby_tests.sh): run the tests for the files you changed.
- `check.source-only` (checks/source_only.sh): fail if the diff touches anything but source and tests.
- `check.lint` (checks/lint.sh): run the repository's linter on the changed files.
