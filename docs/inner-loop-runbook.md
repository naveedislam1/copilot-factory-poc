# Runbook: running and checking a factory run

For anyone who needs to run the Copilot Factory POC on the VM, read a run, or record a demo.
Written for non-engineers; the commands can be copied as they are.

## 1. What this does, in one minute

A real bug report from the Patroni project is given to an AI coding agent (GitHub Copilot).

- **Baseline:** the agent just tries to fix it.
- **Factory:** the agent fixes it inside a fixed process: write a test that shows the bug, fix, run the
  related tests, get a second AI to review, repair if something failed (at most 2 times), then give a
  verdict (ready / not ready).

Afterwards a separate **grader** runs hidden tests that the AI never sees. They say if the bug is truly fixed.
The question the experiment answers: does the factory process, and later what it learns, make fixes better?

## 2. What you need

| Item | Where |
|---|---|
| The VM | `emumba@192.168.0.127` (SSH password: ask the owner) |
| The UI | on the VM at port 8765; reach it through the tunnel link |
| UI login | user `admin`; password is the `POC_UI_PASSWORD` line in `~/copilot-factory-poc/.env` on the VM |
| Copilot access | `COPILOT_GITHUB_TOKEN` in the same `.env` (never paste it anywhere) |
| Code branch | `inner-loop-driver` in `~/copilot-factory-poc` |

## 3. Open the UI

1. In a terminal on your Mac, start the tunnel and leave it open:
   ```bash
   ssh -N -L 8765:127.0.0.1:8765 emumba@192.168.0.127
   ```
2. Browse to http://localhost:8765 and log in.

Pages: **Tasks** (the bug reports), **Runs** (every run), **Experiment** (totals), **Kit** (the knowledge the
agent can use), **Jobs**, **System**.

## 4. Start one factory run

Always use the stage `learning_dev` for practice runs: they never count toward any result.

On the VM:
```bash
cd ~/copilot-factory-poc
.venv/bin/poc run patroni__patroni-3370 --arm copilot --run-number 1 --stage learning_dev --configuration factory
```
It waits until the run and the grading are finished (usually 5 to 15 minutes) and then prints the record.
To run it in the background instead, put `setsid nohup` in front, add `< /dev/null > ~/proto/run.out 2> ~/proto/run.err &` at the end.

Cost: about 20 to 65 credits per run (about $0.20 to $0.65). Hard limits: 250 credits per run, 30 minutes.

## 5. Read the result

1. **Runs** page, click the newest run.
2. Click **Plain-language report** at the top. It shows, in plain words:
   - the headline (for example "Said ready, but wrong"),
   - each step with who did it, how long it took and what it cost,
   - the six checks and why each passed or failed,
   - the agent's explanation of the bug and the second AI's review,
   - the grader's result.
3. **Save as PDF / print** on that page makes a PDF to share.
4. The normal run page keeps the technical detail (transcript, patch, grader log).

The six checks: G1 bug reproduced by a new test, G2 related tests pass, G3 only the right files touched,
G4 code style (advisory), G5 second AI approves, G6 root cause written. "Ready" needs G1, G2, G3, G5, G6.

Headlines and what they mean:

| Headline | Meaning |
|---|---|
| Ready, and correct | the factory approved it and the hidden tests agree |
| Said ready, but wrong | factory approved, hidden tests fail (the case we want to count) |
| Not ready, and not correct | held back, and it was indeed wrong |
| Not ready, but it was correct | held back although it would have passed |
| The run did not finish | an error; open the technical page for the reason |

## 6. Housekeeping

- **Exclude a bad run** (broken infrastructure, not a real result): run page, "Exclude run" with a reason.
- **Stop a running one:** run page, "Stop this run".
- **Restart the UI after a code update** (needs the VM sudo password):
  ```bash
  cd ~/copilot-factory-poc && git pull
  sudo systemctl restart factory-poc
  ```

## 7. Do not do this on the VM

- Do **not** run `uv sync` or `uv run --extra dev`. They remove packages the grader needs and every run then
  fails at grading with "No module named docker". If it happens, repair with:
  `uv pip install -e vendor/SWE-bench-Live`
- Do not edit files under `kit/` and then start a factory run: the run refuses a kit with uncommitted changes
  (it records the exact kit version it used).
- Never print or share the Copilot token or the UI password.

## 8. If something goes wrong

| Symptom | Likely cause and fix |
|---|---|
| Run fails at grading, "No module named docker" | see section 7 |
| "kit has uncommitted changes" | commit or discard the change in `kit/` |
| Report page shows 404 | the service still runs old code; restart it (section 6) |
| G5 and G6 fail with "file missing" | the agent could not write to `/out`; the driver must pass `--add-dir /out` (fixed in commit bf22763) |
| Tunnel link stopped working | the free tunnel gives a new address after a restart; ask for the new link |
| SSH "Connection reset" | the VM or network dropped; log in again |

## 9. Script for the demo video (about 5 minutes)

Record with the Mac screen recorder (press Cmd+Shift+5, choose "Record Selected Portion", turn on the microphone).
Speak the lines in quotes. Keep the password out of the frame: log in before recording or cover the field.

1. **Intro (30 s)** Open the Tasks page. "These are real bug reports from the Patroni project. We give one to an AI
   agent and measure whether its fix is really correct."
2. **The two ways (30 s)** "Baseline is the plain agent. The factory wraps the same agent in a process: reproduce,
   fix, check, second-AI review, repair, verdict."
3. **Start a run (45 s)** Show the command from section 4 running in a terminal (or the run just started in Runs).
   "It costs about twenty to sixty cents and takes a few minutes."
4. **The report (2 min)** Open the finished run, then **Plain-language report**. Walk down the page: headline,
   numbers, the steps with their times, the six checks, the root cause, the reviewer's words.
5. **The grader (45 s)** Scroll to "The grader". "The AI never sees these tests. This is the real score. The
   factory's verdict is only a claim; the grader says if the claim was right."
6. **Kit and next steps (30 s)** Open the Kit page. "This is the knowledge the agent can use. Next we build the
   outer loop, which will learn from failures and add lessons here."

Save as `Copilot-Factory-Demo.mov`; trim with QuickTime (Edit, Trim) if needed.
