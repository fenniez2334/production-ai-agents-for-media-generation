# Module 3 Study Guide: Batch Media Generation at Scale

My notes for Module 3 of the Production AI Agents for Generative Media course. Module 1 was "make it work", Module 2 "make it intelligent", Module 3 is **"make it scale"**: Run → Recover → Optimize → Control.

> ⏰ **Deadline: Homework 3 is due Mon 21 Dec 2026, 23:59 UTC.**
>
> 📝 **Updated 15 Dec** after the course published the lessons and rewrote the homework (upstream commit `83dd5b2`, merged into my `main` as `0976bb6`). The homework is now much smaller: **one picture per order for 200 orders, no voice or video, 4 questions**, and it works with the 2 Spot GPUs a new account already has.
>
> 💸 **Golden rule for this module:** a Job bills from the moment its VM starts until it stops, **even while it waits or pauses**. Every Job gets a timeout, every run gets a budget, and at the end I check that no Job or Endpoint is left running.

---

## 1. The big picture (read this first)

```
order (a CSV row: id, name, age, wishlist + wish, greeting, prompt)
   → the Module 1 worker on a Spot GPU Job draws the prompt with Sana   ← Module 1
   → the Module 2 judge reviews the saved PNG: PASS or RETRY            ← Module 2
   → Module 3 (this week):
       3.1 Run:      split orders into groups, one Job per group, find every picture
       3.2 Recover:  cancel a Job halfway, give a replacement only the missing orders
       3.3 Optimize: how many orders per Job? Compare time and cost per PASS
       3.4 Control:  stop the worker on budget, deadline or a low pass rate
```

The whole module uses **one worker**: the Module 1 image `docker.io/mnrozhkov/santa-worker:v0.1.0` running `/app/batch_inference.py --step text --step illustration`. It reads a CSV injected at `/inputs/kids.csv`, copies each row's text into `card.json`, loads Sana **once**, and draws one 512×512 `illustration.png` per row into the bucket (mounted at `/data`). It writes `metrics_batch.json` (per-picture timings) when it finishes.

The lessons run it on a **Spot H100** (`gpu-h100-sxm`, `1gpu-16vcpu-200gb`, 100 GiB disk, 1 h timeout, `--restart-policy never`).

### The one formula that runs the whole module

From Module 1, lesson 1.5:

```
F (fixed, per Job)   = rate × (startup_s + load_s)       paid once per Job
c (per picture)      = rate × drawing_s                  paid once per picture

GPU cost of a run    = (number of Jobs) × F  +  (number of pictures) × c
cost per PASS        = (GPU cost + judge cost) ÷ pictures the judge accepted
```

The 3.3 recording shows how lopsided this is: one Job for 25 children spent **6.6 min on startup and model load** and only **~25 s drawing all 25 pictures**. So almost all the money is F, and the lesson is: **put many orders on each Job.**

| Children per Job (3.3 recording) | Jobs | Last Job finished | PASS | USD per PASS |
|---:|---:|---:|---:|---:|
| 1 | 26 (with a recovery) | 44.4 min | 12/25 | $0.2034 |
| 5 | 5 | 7.2 min | 12/25 | $0.0402 |
| 25 | 1 | 7.1 min | 12/25 | **$0.0087** |

### New words

| Word | Meaning |
|---|---|
| **Order / record** | One CSV row = one picture to draw. The homework has 200 (`examples/mediafactory/data/kids.csv`) |
| **Job** | A GPU container that runs one command and stops (Module 1.4). Billed for its whole life, startup included |
| **Shard / group** | The list of orders one Job owns, e.g. 25 of the 200. Groups never overlap |
| **Spot / preemptible** | A cheaper GPU that Nebius can take back at any time: `--preemptible --follows-spot-price` (accept the current Spot price, no maximum) |
| **Preemption** | Nebius reclaiming a Spot VM. The worker loses its loaded model and the picture it was drawing; **complete PNGs already in the bucket survive** |
| **Restart policy** | `never`: a failed container ends the attempt and *I* decide what to submit next. `on-failure`: the platform restarts it with the same input, so the worker itself must skip finished pictures |
| **Quota** | How many VMs/disks/allocations your project may run at once per region. A new account: **2 regular + 2 preemptible VMs**. Console: **Administration → Limits → Quotas** |
| **Receipt** | A local file `<label>-job.json` with the Job's name and ID. Rerunning a submit cell (even after a kernel restart) reuses the Job instead of starting a second one |
| **Complete PNG** | A file that ends with the PNG end marker and decodes. An upload cut off mid-way can have the right name and still be broken, so it counts as missing |
| **Fingerprint** | The SHA-256 of a file. Same fingerprint before and after recovery = the picture wasn't touched |
| **Redraw / regenerated** | An order the replacement Job drew although it was already complete. The goal is **0** |
| **Deadline (3.3)** | Time from the first submission to the last Job finish. Parallel Jobs overlap on this clock but each pays its full lifetime |
| **Cost per PASS** | All GPU and judge spend (rejected pictures included) ÷ accepted pictures |
| **Checkpoint (3.4)** | The custom worker writes `orders/ready-5`, waits with Sana loaded, and the notebook answers with `orders/decision-5`: `continue` or a stop |
| **`stop_reason`** | Why a run ended: `queue_completed`, `acceptance_rate_below_minimum`, `budget_limit`, `job_timeout`, `controller_error`, or a platform state like `cancelled` |

---

## 2. Setup checklist

| # | Step | Status |
|---|---|---|
| 1 | Pull the course's updates (merge into local `main`, not GitHub's Sync fork) | ✅ 15 Dec: merged `83dd5b2` (lessons + new homework), then `10313d9` (lecture videos; Homework 2 deadline moved to 21 Dec); my fork's `main` is at `341ec76` |
| 2 | **Quota:** check **Administration → Limits → Quotas** in `eu-north1`. 2 preemptible VMs is enough (the homework now says one Spot GPU is enough). No increase needed | ⬜ check |
| 3 | Credits: Billing in the console. The homework should cost **≈ $0.50–1.50** (section 4) | ⬜ |
| 4 | **Bucket + S3 access key** for the notebook: the Module 2 bucket `zoomcamp-hw2-xwrxii` (in `code/.env` as `BUCKET`). The old key was deleted on 13 Dec, so I create a new one in Cloud Shell (section "Live check of the stand-in" below) | ⬜ |
| 5 | Judge key: `NEBIUS_API_KEY` in `02-multi-agent-media-workflows/code/.env` (already there). Module 3's judge is **Gemma 3 27B** (`google/gemma-3-27b-it`); the notebook's **Check your account** confirms my key can use it | ⬜ check |
| 6 | **The `nebius` CLI problem on Windows** (below) | ✅ 15 Dec: Option A chosen, `windows_nebius.py` written and tested offline; live check ⬜ |
| 7 | Start JupyterLab from the repo root: `uv sync --extra notebooks`, then `uv run jupyter lab` | ⬜ |

**Step 6: the lesson code calls the `nebius` CLI.** Everything goes through one function, `cli()` in `03-batch-media-generation-at-scale/code/batch_jobs.py`, which runs `nebius …` and reads its JSON. It uses 8 commands: `profile current`, `config get parent-id`, `storage bucket get-by-name`, `ai job create` (with `--dry-run` and `--async`), `ai job get`, `ai job get-by-name`, `ai job cancel` and `ai job operation list`. The CLI isn't supported on Windows and this PC has no WSL. Two ways around it:

- **Option A (like Module 2):** a small Windows stand-in that answers those 8 commands through the Nebius Python SDK, signed in with the Cloud Shell token as before (`nebius_login.login()`). The course notebooks then run unchanged. No installs, no reboot.
- **Option B:** install WSL (Ubuntu inside Windows: needs admin rights and a reboot), install the real `nebius` CLI there and run JupyterLab from Ubuntu. More setup now; afterwards the course code always works as written (Module 4, capstone).

### My Windows stand-in: `03-batch-media-generation-at-scale/code/windows_nebius.py` (Option A, 15 Dec)

**What it does.** `batch_jobs.cli()` runs `subprocess.run(["nebius", ...])`. `windows_nebius.install()` swaps the `subprocess` that `batch_jobs` uses for a stand-in: a `nebius …` command is answered through the Nebius Python SDK with the same JSON the CLI prints; any other command goes to the real `subprocess`. Every Module 3 file calls `batch_jobs.cli()`, so the course code runs unchanged.

| `nebius` command | Answered with |
|---|---|
| `profile current`, `config get parent-id` | the Module 2 sign-in (`nebius_login.login()`: Cloud Shell token + `NEBIUS_PROJECT_ID`) |
| `storage bucket get-by-name` | the SDK's bucket lookup (bucket ID + region) |
| `ai job create --dry-run` | `ns.Job(spec).dry_run(server=True)`: Nebius validates it, creates nothing |
| `ai job create --async` | `ns.Job(spec).create()`: returns once Nebius accepted the Job |
| `ai job get`, `get-by-name`, `cancel`, `operation list` | `ns.jobs.get(...)`, the SDK's Job service and its operation list |

**Tested offline (15 Dec):** I fed it the exact command `SpotBatch.submit` builds for Emma; the SDK prints back the same `nebius ai job create` (it adds `--shm-size 16Gi`, which the CLI also adds by default for GPUs). With fake Nebius/S3 answers, the free check below runs end to end and only ever sends `--dry-run`.

**Limit to remember:** each Job's group CSV is injected into the container, and an injected file must be ≤ 64 KiB. A prepared order is ~650 bytes, so **keep groups under ~100 orders** (25 or 50 is fine).

**In a notebook**, run this cell **before** the course's setup cell (the one that creates `SpotBatch`). It asks for the Cloud Shell token, then the access key ID and secret, in hidden boxes, once per kernel:

```python
import windows_nebius
windows_nebius.install()
```

I don't add it to the course's lesson notebooks (that would clash with later course updates): it goes into my homework notebook, or as a temporary first cell if I run a lesson live.

### Live check of the stand-in (free: nothing is created)

**1. In Cloud Shell** (console, the `>_` icon), make a new access key for my existing service account (`object-storage-sa`, already in `editors`; the old key was deleted on 13 Dec) and show the three values the check asks for. Paste all at once:

```bash
export PROJECT_ID=project-e00cjv9rpr00gt81g08pjj
export SA_ID=serviceaccount-e00xh0fr3bq0hre2by
export ACCESS_KEY_ID=$(nebius iam v2 access-key create \
  --parent-id $PROJECT_ID \
  --account-service-account-id $SA_ID \
  --description 'HW3 notebook' \
  --format json | jq -r '.metadata.id')
echo "key resource id: $ACCESS_KEY_ID"
```

Expect `key resource id: accesskey-…` (write it down: it's needed to delete the key after the homework; it isn't the secret). Then, when ready to paste:

```bash
nebius iam get-access-token
nebius iam v2 access-key get --id $ACCESS_KEY_ID --format json | jq -r '.status.aws_access_key_id'
nebius iam v2 access-key get --id $ACCESS_KEY_ID --format json | jq -r '.status.secret'
```

They print, in order: the **token**, the **access key ID**, the **secret**.

**2. In my own PowerShell**, from the repo folder:

```powershell
uv run python 03-batch-media-generation-at-scale/code/windows_nebius.py
```

It asks three times; paste each value (right-click pastes in PowerShell; nothing shows while pasting, that's normal) and press Enter. Expected output ends with:

```text
Bucket access verified: zoomcamp-hw2-xwrxii (eu-north1)
...
Dry-run of Emma's Job: (dry run only: nothing created)
OK: the Module 3 code can reach Nebius and the bucket from Windows.
```

If the bucket isn't found, it was deleted after Homework 2: create it again (Module 2 guide, "Q2–Q3, part 1", step 1).

**After the homework:** delete the key in Cloud Shell: `nebius iam v2 access-key delete --id <key resource id>`.

**Pulling course updates later** (PowerShell, from the repo folder), one after another:

```powershell
git fetch upstream
```

```powershell
git merge upstream/main
```

```powershell
git push origin main
```

---

## 3. Lessons: what to read, do and remember

Each lesson has a notebook in `03-batch-media-generation-at-scale/code/`. **3.1 and 3.2 open in live mode (paid). 3.3 and 3.4 open on a free bundled replay** of the course's recorded run. Lessons use the **first 25 rows** of Module 1's prepared `assets/kids.csv` (which already has `wish`, `greeting`, `prompt`).

### Lesson 3.1: Batch generation with Serverless Jobs (`nb-batch-jobs.ipynb`, paid: 3 Spot H100 Jobs) · [Video](https://youtu.be/2REWYwhNM9A)

- **One Job:** Emma's single order → `batch.submit("emma", [emma])` → `wait_for_jobs` → her PNG at `runs/03-batch-media-generation-at-scale/<run-id>/emma/cards/k01/illustration.png`. Look for `illustration 1/1 k01` in the Job log.
- **Quotas** decide how many Jobs run at once. Quota permits a request; Spot capacity must still be free at launch.
- **Split 25 orders into 2 groups** (`kids[:13]`, `kids[13:]`), submit both before waiting for either. Each Job loads Sana once.
- **Collect:** the notebook visits each expected bucket key and tries to open the PNG. `summary.json` lists every child with its Job ID and either the image URI or a failure reason. completed + failed must equal 25.
- `worker_overlap_s > 0` proves the two workers really ran at the same time.
- ✅ Done when: I can find Lucas's picture, name the Job that made it, and account for every order.

### Lesson 3.2: Spot GPUs and surviving interruptions ⭐ (the homework's resume) (`nb-spot-resume.ipynb`, paid: 2 Spot H100 Jobs) · [Video](https://youtu.be/TnQgeR1i8bo)

- The first Job gets all 25 orders and uses a **pausing worker** (`pause_worker.py`) that stops after the 5th saved picture, still on the GPU (still billing: run the cancel cell promptly).
- The notebook **simulates a preemption** with `nebius ai job cancel` and waits for `CANCELLED`.
- It checks each PNG under `first/`: complete and decodable? It saves ID, SHA-256 and timestamp in `before-resume.json`.
- `remaining = [kid for kid in kids if kid["id"] not in before]` → the replacement Job gets **only the 20 missing orders** and writes to `resume/`.
- **Proof:** the IDs the replacement *actually drew* (from `resume/metrics_batch.json`) ∩ the saved IDs = ∅ (0 redrawn), and the 5 original fingerprints are unchanged.
- **Spot saving** = (first + resume Job lifetimes in hours) × (on-demand rate − Spot rate). Lesson example: H100 $4.50/h on-demand vs $0.79/h Spot.
- Capstone extension: put the "skip complete PNGs" check **inside** the worker, so it can be given the full list again.

### Lesson 3.3: Reducing media generation costs ⭐ (`nb-batch-costs.ipynb`, free replay; live = 31 Jobs ≈ $3, don't) · [Video](https://youtu.be/MeqYnG0dGGE)

- Same 25 orders, three setups: 1, 5 or 25 children per Job (table in section 1). Two questions in order: **which setups met the deadline** (10 min), and **of those, which cost least per PASS**.
- Most of the time is getting ready (startup + load), not drawing. More GPUs barely help the deadline here and cost more.
- The judge (Gemma 3 27B, Module 2.4 checklist) passed **12 of 25** in every setup: quality doesn't depend on batch size, so batch size is purely a cost decision.
- Ideas the lesson leaves for later: stage pinned weights on storage near the workers to cut load time; run text on CPU and only the GPU steps on the GPU.
- Practice: set `deadline_minutes = 6` → no setup has shown it can make it. The fix to investigate is startup/load, not more GPUs.

### Lesson 3.4: Keeping batch runs within limits (`nb-run-limits.ipynb`, free replay; live ≈ $0.10) · [Video](https://youtu.be/ggbnwOyjosQ)

- Choose limits **before** submitting: `budget_usd = 0.25`, `timeout_minutes = 10`, `min_acceptance = 0.70`.
- **Budget:** refuse before renting a GPU if the full time allowance + reviews could exceed it; re-check at every checkpoint.
- **Deadline** starts before provisioning: a slow start can end in `job_timeout` with 0 pictures. The notebook cancels at the deadline; the 1 h Job timeout is the fallback.
- **Acceptance floor:** after each group of 5, cumulative PASS ÷ reviews. Recorded run: 3/5 = 60% < 70% → `acceptance_rate_below_minimum`; the worker exited normally, so Nebius says `COMPLETED` while **20 orders were never started**. Cost $0.0984.
- Validation catches a bad row (blank wishlist) **before** submission.
- Read `generated`, `reviewed` and `unstarted` before reading the acceptance rate.

---

## 4. Homework 3: Factory Scale Challenge (due Mon 21 Dec, 23:59 UTC)

**Task:** one illustration per order for all **200 orders** in `examples/mediafactory/data/kids.csv`, using the Spot quota I already have. Partway through one Job, cancel it; give a replacement Job **only the missing orders** and prove it redrew none of the saved ones. Judge the pictures against **my own brief**, keep one `summary.json`, answer 4 questions. Voice and video are optional extras.

### What I have to do

1. **Prepare the orders:** keep each row's `id`, add the worker's required text fields `wish`, `greeting` and `prompt`, personalized per child with my idea (HW1: anime RPG art). Check them with `load_kids`.
2. **Choose limits before launch:** budget, deadline, minimum judge pass rate (my own, justified: the course warns that copying 70% would have stopped the 3.4 run after 5 pictures, since its judge passed only 12/25).
3. **Split into groups** that fit my quota, e.g. 8 × 25 (1 or 2 at a time). Each Job: timeout + `--preemptible --follows-spot-price`. The replacement Job gets the same limits.
4. **Interrupt one group** after a few pictures reach the bucket: cancel, wait for it to stop, save the IDs with a complete PNG, give the replacement only the others.
5. **Prove it:** IDs the replacement drew (its timings) ∩ saved IDs = redraws (goal 0); original fingerprints unchanged.
6. **Judge** with `review_picture(batch, group_name, job_id, order, judge, brief=...)`, one judge reused for all orders, brief = my own checklist.
7. **Measure:** elapsed time from the first submission to the final outcome (waits included); GPU cost of every attempt (interrupted Job and replacement too) + review fees.

### The 4 questions

| Q | Asks | Comes from |
|---|---|---|
| 1 | Minutes from the first Job submission to the end of the run | `actual_wall_min` |
| 2 | Most Spot Jobs running at the same time (1 if one at a time) | `peak_parallel_jobs` |
| 3 | Estimated cost of the illustration run, incl. recovery and reviews (USD) | `total_cost_usd` |
| 4 | Previously saved pictures the replacement drew again (0 if none) | `regenerated_count` |

### `summary.json` template (from the homework)

```json
{
  "records": 200,
  "completed_records": null,
  "outcome": "",
  "job_ids": [],
  "peak_parallel_jobs": null,
  "actual_wall_min": null,
  "total_cost_usd": null,
  "accepted_illustrations": null,
  "reviewed_illustrations": null,
  "completed_before_interruption": [],
  "generated_on_resume": [],
  "regenerated_count": null
}
```

`completed_records` = distinct orders with a complete PNG; `accepted_illustrations` = those that passed the judge.

### Cost forecast (Spot H100 ≈ $0.85/h, startup + load ≈ 6.6 min per Job, ≈ 1 s per picture)

| Grouping | GPU time | GPU cost | Wall time with 2 GPUs |
|---|---|---|---|
| 8 groups × 25 + 1 replacement | 9 Jobs × ~7.1 min ≈ 64 min | ≈ $0.91 | ≈ 35–40 min |
| 4 groups × 50 + 1 replacement | 5 Jobs × ~7.5 min ≈ 38 min | ≈ $0.54 | ≈ 25 min |
| 2 groups × 100 + 1 replacement | 3 Jobs × ~8.3 min ≈ 25 min | ≈ $0.35 | ≈ 17 min |

Plus the judge: 200 reviews on Gemma 3 27B ≈ $0.04. Spot capacity waits can add wall time but not cost. Fewer, bigger groups are cheaper (lesson 3.3), but a cancelled big group loses more running time. **Total ≈ $0.40–1.00.**

### My idea and the 200 orders (step 2, done 15 Dec)

**Idea: each child's wish as a legendary RPG item** (my HW1 anime RPG idea): one glowing treasure in anime game-art style, no child in the picture.

`03-batch-media-generation-at-scale/code/hw3_orders.py` reads the homework CSV (`id, name, age, wishlist`) and writes `code/hw3/orders.csv` with the worker's 7 columns. It's a template, so it's free and gives the same rows every run:

| Part | Rule | Example (k01 Emma, 7, "a telescope") |
|---|---|---|
| **Hero item** | The first gift on the wishlist, rewritten as one drawable object (`HERO_ITEMS`, all 102 distinct first gifts). The raw data has fragments: "tracks" → "a wooden train track set", "filament" → "a spool of 3D printer filament", "superhero action figures" → "a superhero cape with a mask" | a telescope |
| **Rarity glow from age** | 1–4 Uncommon green · 5–8 Rare blue · 9–12 Epic purple · 13–18 Legendary gold (73 / 49 / 47 / 31 orders: Legendary / Rare / Epic / Uncommon) | Rare, blue glow |
| **Setting from the order number** | 5 fantasy places in turn: forest shrine, crystal cave, sky island, snowy castle vault, desert ruins | forest shrine |
| `greeting` | `Level up, {name}! Your {rarity} loot drop is here: {item}.` | Level up, Emma! Your rare loot drop is here: a telescope. |
| `wish` | Name, "level" = age, rarity, item, and the other gifts on the wishlist | Dear Emma, at level 7 you have unlocked a Rare treasure: a telescope… |
| `prompt` | Style + item + glow + setting + "No people, no human faces, no hands, no text…" | Anime fantasy RPG item illustration, … a telescope … bright blue magical glow … forest shrine … |

Names and the card text stay **out of the picture prompt**: Sana letters words it's given, and the judge fails pictures with text.

**Checks (15 Dec):** all 200 rows pass the worker's own `load_kids`; IDs and order unchanged; a group of 25 makes a 20 KiB CSV, a group of 50 a 40 KiB one (limit 64 KiB). 189 distinct prompts: 11 orders share item + rarity + setting with another order, and the worker uses one fixed seed, so those pairs will get the same picture.

**My judge checklist** (`judge_brief(order)` in the same file, passed as `brief=` to `review_picture`):

```text
Picture prompt: <the order's prompt>
Must show: <hero item> as one clearly recognizable object, drawn as a glowing fantasy RPG treasure item (<rarity>: <glow>).
Must not show: people, human faces, hands, lettering, numbers or logos. A toy, plush animal or figurine that is itself the item is fine.
```

The last sentence is there because some items are toys with faces (plush reindeer, stuffed fox, toy unicorn).

### Steps (we do them one by one)

| # | Step | Cost | Status |
|---|---|---|---|
| 1 | Windows path: stand-in written + tested offline; new access key + live check (setup section "Live check") | free | ✅ 15 Dec: live check passed |
| 2 | Pick the idea; write the 200 orders (`wish`, `greeting`, `prompt`) with a template; check with `load_kids` | free | ✅ 15 Dec |
| 3 | Write my homework notebook: groups, limits, submit, cancel → replacement, proof, judge with my brief, `summary.json`; test it offline | free | ✅ 15 Dec |
| 4 | Optional warm-up: lesson 3.1's Emma Job. Skipped: the offline test covers my code, and the run itself is resumable | ≈ $0.10 | skipped |
| 5 | The homework run: `hw3-factory-scale.ipynb` (below) | $0.50 | ✅ 16 Dec: 200/200, results below |
| 6 | Fill in `summary.json` and the 4 answers, check nothing runs, commit, submit | free | ⬜ |

---

### My homework notebook (step 3, done 15 Dec)

Files in `03-batch-media-generation-at-scale/code/`:

| File | What it does |
|---|---|
| `hw3-factory-scale.ipynb` | The run, one cell per step (below). Every cell can be rerun after a kernel restart: Job receipts stop a second Job |
| `hw3_run.py` | The controller, built on the course's helpers: `SpotBatch.submit` (3.1), the pausing worker, cancel-and-wait, fingerprints and drawn IDs (3.2), `review_picture` (3.3), limits (3.4), `summary.json` |
| `hw3_orders.py` | The 200 orders and my judge checklist |
| `windows_nebius.py` | The Windows stand-in for the `nebius` CLI |

**The plan:** 4 groups of 50, 2 Jobs at a time (my quota), every Job Spot H100 with `--preemptible --follows-spot-price` and a 30-minute timeout.

| Cell | Step | Cost |
|---|---|---|
| 0 | Sign in (token, access key ID, secret in hidden boxes) | free |
| 1 | Settings: run name, groups, **limits**, **rates + the date I read them** | free |
| 2–3 | Connect bucket and judge; check the 200 orders; prediction; refuse to start if the plan could exceed the budget | free |
| 4 | **Wave 1:** `group-1` (pausing worker, stops after 5 pictures) + `group-2` | 💸 2 Jobs |
| 5 | Waits for 5 pictures (~7 min), **cancels `group-1`**, waits until it stopped, fingerprints the complete PNGs | stops a Job |
| 6 | **Replacement** `group-1-resume` with only the other 45 orders; waits for wave 1 | 💸 1 Job |
| 7 | **Proof:** IDs the replacement drew ∩ saved IDs (redraws), and the 5 originals' SHA-256 unchanged | free |
| 8 | **Reviews** of wave 1 with my checklist (Gemma 3 27B, 6 at a time) | cents |
| 9 | Before wave 2: **limit check** (budget, 60-min deadline, 30% pass-rate floor); then `group-3` + `group-4` and their reviews | 💸 2 Jobs |
| 10 | `summary.json` (homework template + `details`) in the bucket and locally; prints Q1–Q4 | free |
| 11 | Contact sheet: 4 PASS and 4 RETRY pictures with the judge's reasons | free |
| 12 | Clean up: cancels anything still running, lists Endpoints and Jobs | free |

**My limits and why** (set in cell 1):
- **Budget $2.00:** about 3× the predicted $0.59, so a slow Spot start doesn't stop a healthy run, but a runaway one does.
- **Deadline 60 min** from the first submission (predicted ~23 min).
- **Pass-rate floor 30%:** the course's judge passed 12/25 (48%) of good pictures in 3.3, so the course's 70% would stop a normal run after the first group. 30% still stops a run with a systematic problem (text on every picture, wrong objects).
- **Job timeout 30 min:** a Job should take ~8 min.

**Prediction (cell 3, from the 3.3 timings: 6.6 min startup + load per Job, ~1 s per picture):** 5 Jobs, ~37 GPU-minutes, wall ~23 min, ~$0.49 GPU + ~$0.10 reviews ≈ **$0.59** at $0.79/h.

**Prices I read (15 Dec 2026, Nebius price list, eu-north1), in cell 1:** H100 NVLink **$4.50** per GPU-hour (valid from 1 Oct 2026); Preemptible H100 NVLink **from $0.79** per GPU-hour (valid from 2 Nov 2026). "From" means Spot follows the market, so $0.79 is the floor; the course's lessons used $0.79 (3.2) and $0.85 (3.3, 3.4) on different days. Spot is **82% cheaper** than on-demand at these prices: for my ~37 GPU-minutes, ~$0.49 instead of ~$2.79.

**Windows fix found by the offline test:** the course saves each review as `reviews\<group>\<order>\<64-char hash>.tmp` inside `code\runs\<project>\<bucket>\<run>`; with my project and bucket names that's 264–280 characters, over Windows' 260 limit, so the first review would have crashed. `use_short_folder` keeps this run's local files in `<repo>\runs\hw3\<run>` (about 190 characters; git ignores `runs/`). The bucket keys are unchanged.

**Offline test (15 Dec, fake Nebius + bucket + judge, the real course code in between):** the whole notebook ran: 5 Jobs created, peak 2 at once, 200/200 pictures, 5 saved before the interruption, 45 drawn on resume, **0 redrawn**, originals unchanged, a cancelled Job without a finish time timed through the operation list. Rerunning every cell created **no new Jobs**. With the floor set to 90%, the run stopped before wave 2 with `acceptance_rate_below_minimum`, 100/200 pictures, and the summary listed the 2 groups not started.

### How to run it (step 5)

1. Check credits (Billing). Prices are already in cell 1 (read 15 Dec); if you run on another day, read them again: [Spot](https://docs.nebius.com/signup-billing/spot-prices) · [On-demand](https://docs.nebius.com/compute/resources/pricing).
2. In Cloud Shell, print a fresh token (`nebius iam get-access-token`; tokens expire after some hours) and the access key ID and secret (the two `access-key get` lines from the live check).
3. In PowerShell, from the repo folder: `uv run jupyter lab`. Open `03-batch-media-generation-at-scale/code/hw3-factory-scale.ipynb`.
4. Run the cells **in order**, one at a time, reading each output. Cell 5 takes ~7–8 min, cell 6 ~8 min, cell 9 ~10 min. Total ~25–30 min.
5. If something fails or the kernel restarts: fix it, then rerun from cell 0; the same `run_name` continues the same run (no second Jobs). If you give up on a run, run cell 12 first.
6. Afterwards: copy Q1–Q4 from cell 10, delete the access key in Cloud Shell, and check Billing → Usage the next day.

### My results (run `hw3-run1-ea96b2f59450`, 16 Dec 2026)

| Question | Answer | Where it comes from |
|---|---|---|
| Q1 minutes from first submission to the end | **34.2** | first submit 05:55:13 UTC → last review 06:29:28 UTC (predicted 22.5; ~10 min of it was fixing the judge between waves) |
| Q2 most Spot Jobs at once | **2** | group-1 and group-2 overlapped; the replacement started after both ended, wave 2 ran 2 |
| Q3 total cost (USD) | **0.4997** | 0.6096 GPU-hours × $0.79 = $0.4816 + judge $0.0182 (on-demand would have been $2.74: saved $2.26) |
| Q4 saved pictures drawn again | **0** | the replacement drew exactly its 45 (k06–k50), none of k01–k05; their SHA-256 unchanged |

| Job | Orders | State | Minutes |
|---|---|---|---|
| group-1 `aijob-e00e8pkh4dzvprnkex` | 5 saved of 50 | CANCELLED | 8.17 |
| group-2 `aijob-e00qwj0ts378dw3n47` | 50 | COMPLETED | 7.10 |
| group-1-resume `aijob-e00x9phzsqrq761125` | 45 | COMPLETED | 7.07 |
| group-3 `aijob-e00sbembsd7gcd13z7` | 50 | COMPLETED | 7.09 |
| group-4 `aijob-e00vtk845py91cyvv8` | 50 | COMPLETED | 7.14 |

- **Judge:** 79 PASS / 200 = 39.5% (floor 30%; the course's judge passed 48% in 3.3). Most RETRYs: the small mark Sana leaves in the bottom-right corner, and glow colours not exactly the tier's. $0.0063 per accepted picture.
- **Every Job took ~7 min**, almost all of it startup + model load: the 50 pictures themselves take under a minute. That's lesson 3.3's point: bigger groups (fewer Jobs) would cut cost further.
- **Fixed during the run:** cell 8 failed with Token Factory "400 – Conversation roles must alternate": pydantic-ai 2.71 sends the judge's instructions and the answer format as two system messages, and Gemma allows only one. `hw3_run.gemma_judge()` joins them; cell 8 now uses it (`importlib.reload(hw3_run)` so the kernel picked it up without a restart).
- Q1's clock starts when the notebook recorded the first submit; Nebius created group-1 6 s earlier (05:55:07), so the strictest reading is 34.3. Same answer to one decimal's rounding.

## 5. Capstone notes from Module 3

The capstone step asks for my own records through my pipeline with an interruption → resume and a cost report. Lesson 3.2's capstone extension (skip complete PNGs inside the worker) is the robust version: then a restarted or replacement Job can get the full list again. My RPG idea fits: a CSV of characters → portrait (Sana) + voice line (Kokoro) + a small video sample.

The course's `examples/mediafactory/` is a full design of the factory (`SPEC.md`). On 13 Dec its batch ran only with fake GPUs (`uv run mediafactory batch --app examples/mediafactory/applications/storybook --jobs 10 --run-id m3-demo --fake` → `runs/m3-demo/summary.json`), still useful as a model for the capstone's run-folder layout.

---

## 6. Plan for the week

| When | What |
|---|---|
| **Tue 15 Dec** | Watch/read lessons 3.1–3.4 (videos linked in section 3) and run the free 3.3 and 3.4 replays. HW step 1 (Windows path) |
| **Wed 16 Dec** | HW steps 2–3 (orders, notebook, dry run) |
| **Thu 17 Dec** | HW steps 4–5 (warm-up Job, the homework run) |
| **Fri–Sun** | Step 6: summary, answers, commit, submit (due **Mon 21 Dec, 23:59 UTC**) |

---

## 7. Self-check questions

1. Why does 1 child per Job cost about 23× more per PASS than 25 children per Job, when every picture takes the same GPU time to draw?
2. A Spot Job is cancelled after saving 5 of its 25 pictures. Which 20 orders does the replacement get, and how do you know a "saved" PNG is really complete?
3. How does the notebook prove that the replacement didn't redraw anything, beyond "we didn't give it those IDs"?
4. In 3.4 the Job ended `COMPLETED`, but 20 orders were never started. How?
5. Why does the 3.4 deadline start *before* the GPU is provisioned?
6. Why is the 70% acceptance floor a bad default for the homework?
7. Why is the Spot saving computed from Job lifetimes (hours) and not from the number of pictures?
8. Two Jobs ran at once. Each lived 7 minutes; together they finished in 8. What do you put in the deadline clock, and what in the GPU cost?

### Answer key

1. Each Job pays startup + model load (≈ 6.6 min) before drawing anything; drawing is ≈ 1 s per picture. 26 Jobs pay that fixed part 26 times, 1 Job pays it once. Same 12 PASS in every setup, so the cost per PASS follows the fixed part.
2. The 20 orders without a complete PNG under the first Job's folder. "Complete" = the file ends with the PNG end marker and decodes; a cut-off upload counts as missing, so its order goes to the replacement.
3. It reads the IDs the replacement *actually drew* from its `metrics_batch.json` timings and intersects them with the saved IDs (must be empty), and it rechecks the SHA-256 fingerprints of the original 5 pictures (must be unchanged).
4. The notebook sent a stop decision (`acceptance_rate_below_minimum`) at the first checkpoint, and the worker exited normally. To Nebius, a normal exit is `COMPLETED`, whatever the reason.
5. Startup and model loading cost money and time too; a slow Spot start could otherwise use up the whole allowance unnoticed. One clock covers startup, load, drawing and reviews.
6. The course judge passed only about half the pictures (12/25). With a 70% floor, a run with a normal pass rate stops after the first group. The floor should match the judge's real pass rate on good prompts.
7. Spot vs on-demand is a different price per hour for the same machine time, and you pay for the whole Job lifetime (startup, pauses, waits), not per picture.
8. Deadline clock: 8 minutes (first submission → last finish; overlaps count once). GPU cost: 7 + 7 = 14 GPU-minutes (each Job pays its full lifetime).

---

## My notes
- (write observations, surprises and questions for office hours here)
