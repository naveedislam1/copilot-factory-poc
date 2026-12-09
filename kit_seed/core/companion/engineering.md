# companion.engineering: habits for editing any repository

These apply to every repository. Facts about this repository are in `knowledge.repo`.

- Match the surrounding code: its style, naming, error handling and lint settings. Do not reformat or rename.
- Add a test next to similar ones and reuse the fixtures and helpers already there.
- Do not change public output formats, log text, defaults or ordering unless the issue asks for it.
- When you change an interface, change every implementation of it and every test that covers one.
- A new setting needs all of: the code, its validation, and its documentation.
- Avoid new dependencies and edits to packaging files. Before relying on a library or language feature, check
  which runtime versions the project supports and write code that works on the oldest and the newest of them.
- Fix the cause where it lives, not only the place where you saw the symptom.
