# VPS runbook (Ubuntu Desktop 24.04, 8 vCPU, 32 GB, 500 GB)

What this host can do: per-run limits are 4 CPUs and 16 GB (protocol), so **two runs at a time**
(`POC_WORKERS=2`). Task images are amd64 and run natively here, unlike on the Mac. Part 2.2 of the design
doc suggests more cores; with this host a full 21-task pass takes roughly half as many parallel slots, so
plan for longer wall-clock time, not different results.

Rules that hold on this host: the answer key is never copied or committed (it is rebuilt from the pinned
dataset on the VPS), the Copilot token only ever lives in `.env` (mode 600), and the web view listens on
localhost only.

## 1. Get the code there (on your Mac)

Create an empty **private** repository in the Emumba GitHub organization (no README), then:

```bash
cd ~/emumba/copilot-factory-poc
git remote add origin git@github.com:<org>/copilot-factory-poc.git
git push -u origin main
```

`answer-key/`, `.env`, `runs/` and `vendor/` are gitignored, so none of them are pushed.

## 2a. Host prerequisites (on the VPS, before any code)

`deploy/vps-prereqs.sh` installs only the host: packages, Docker Engine from Docker's apt repository, `uv`
and Python 3.12, and masks sleep. It needs no checkout. Run it once, log out and in, and confirm
`docker run --rm hello-world` works without sudo.

## 2b. Deploy the code from GitHub (on the VPS, over SSH)

```bash
git clone git@github.com:<org>/copilot-factory-poc.git ~/copilot-factory-poc
cd ~/copilot-factory-poc
bash deploy/vps-setup.sh
```

It is safe to repeat. It repeats the package and sleep checks, masks sleep and suspend (a sleeping
host stops the run clocks), installs `uv` and Python 3.12, checks out the harness at the pinned commit
(`afac77f`, launch `c4b623d`), builds the Python environment, writes `.env` and
`experiment/host-spec.txt`, and installs a `factory-poc` systemd service.

## 3. Add the token (on the VPS)

```bash
nano .env      # set COPILOT_GITHUB_TOKEN=<fine-grained PAT with "Copilot Requests">
```

## 4. Prepare tasks and images

```bash
cd ~/copilot-factory-poc && source .venv/bin/activate
poc load-tasks                       # pinned dataset -> tasks/ and answer-key/ (needs internet, no token)
poc build-all --repo patroni/patroni # derived image per task, records digest + isolation check
poc record-images                    # confirm: every line must say ok=True
cat experiment/images.json | jq 'to_entries[] | {task: .key, ok: .value.ok}'
```

## 5. Preflight the grader (about 4.5 minutes per task)

```bash
ls tasks | sed 's/.json//' | grep patroni | xargs -P2 -I{} poc preflight {}
jq 'map_values(.status)' experiment/preflight.json   # all "ok"; "flaky" is kept but marked; "excluded" is dropped
```

## 6. First real run, then the baseline

```bash
poc run patroni__patroni-3207                         # one run end to end; check the record
ls tasks | sed 's/.json//' | grep patroni | xargs -P2 -I{} poc run {} --run-number 2
```

Per run, check `record.json`: `timed_out`, `host_slept_seconds` (should be 0), `network_audit` (empty)
and `exclusion_reason` (null).

## 7. Web view

```bash
sudo systemctl enable --now factory-poc
```

On your Mac: `ssh -L 8765:127.0.0.1:8765 <user>@<vps>` then open http://127.0.0.1:8765.

## Notes

- The Mac baseline (21 runs, sonnet-5.5) is a separate data set: copy `runs/` only if you want it on the
  VPS. `patroni-3370-r1` (host slept) and `patroni-3310-r1` (fetched upstream issues) should be treated
  as excluded.
- Runs started with `xargs -P2` are separate processes, so `POC_WORKERS` only governs runs started
  through the web API.
- Optional: block web fetches instead of just auditing them (`--deny-url` on the Copilot CLI); decide
  before the measured runs.
