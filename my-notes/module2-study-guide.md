# Module 2 Study Guide: Multi-Agent Media Workflows

My notes for Module 2 of the Production AI Agents for Generative Media course. Module 1 was "make it work"; Module 2 is **"make it intelligent"**.

> ⏰ **Deadline: Homework 2 is due Mon 14 Dec 2026, 23:59 UTC.** Today is Sat 12 Dec, so use the fast-track plan in section 6. The Builder Program adds $50 of credits after Homework 2.
>
> 💸 **Golden rule (same as Module 1):** an Endpoint bills while it is `RUNNING`, even when the agent isn't calling it. From lesson 2.3 on, the *agent* starts Endpoints, and *my code* stops and deletes them, even when the run breaks. Check at the end that nothing is left running.

---

## 1. The big picture (read this first)

```
brief (prompt + data record + constraints)
   → Agent (LLM on Token Factory) writes the prompts   ← Module 2 (this week)
   → GPU models make the asset, as TOOLS of the agent   ← Module 1 models, now called by the agent
   → Judge (a second agent) says PASS or RETRY + fix    ← Module 2 (this week)
   → Scale 1 → 1,000+ records, cost/asset               ← Module 3
```

In Module 1, *I* wrote the prompts and called the GPU. In Module 2, an **agent** does it:

1. **Agent** = an LLM in a loop: it reads the instructions, decides which **tool** (a Python function) to call with which arguments, reads the result, and repeats until it can answer.
2. **GPU models become tools.** `generate_image(prompt) -> path` is just a function. The agent only sends prompts.
3. **The agent runs on CPU** (my laptop) and the LLM runs on **Nebius Token Factory** (an OpenAI-compatible API, paid per token). Only the media models need a GPU.
4. **A separate judge** checks each asset. The model that wrote the prompt shouldn't grade its own work.
5. **Rules that protect money live in code, not in the prompt.** The prompt *asks* the agent to behave; the tool code *enforces* caps, gates and cleanup.

The running example: the agent makes the keyframe of **Emma's animated Christmas card** (a telescope on snow under stars, no people, no text), checks it with a judge, and only then makes a video.

### New words

| Word | Meaning |
|---|---|
| **PydanticAI** | The Python agent framework the course uses. `Agent(model, tools, instructions)` and `await agent.run(prompt)` |
| **Token Factory** | Nebius's LLM API. Same request format as OpenAI, so PydanticAI's `OpenAIChatModel` works with a different `base_url` |
| **Tool** | A Python function the agent may call. Its **docstring** and **type hints** are what the LLM reads to decide how to use it |
| **`ToolReturn` / `BinaryContent`** | How a tool sends an *image* back to the LLM, so the model can look at it (not just at its path) |
| **`NamedCallback`** | An event handler that prints every tool call: the agent's **trace** |
| **`ModelRetry`** | Raised in a tool: the message goes back to the LLM as "try again, because…" instead of crashing the run |
| **`output_type`** | Forces the agent's final answer into a typed object, e.g. a `Review` with `verdict: "PASS" | "RETRY"` |
| **`deps` / `RunContext`** | Per-run state (the `Card`) shared by the tools. The LLM can't edit it, so code can trust it |
| **`nebius-serverless`** | A Python library (`import nebius_serverless as ns`) to create, start, stop and delete Endpoints and Jobs from code |
| **Gate** | Plain code that refuses the expensive step (video) unless the judge said PASS |

---

## 2. Setup checklist

| # | Step | Status |
|---|---|---|
| 1 | Module 1 setup: Nebius account with credits | ✅ done (promo credits, ~$26 left after HW1) |
| 2 | Repo venv already has the Module 2 libraries: `pydantic-ai` 2.71, `nebius-serverless` 0.2.1, `python-dotenv` | ✅ checked 12 Dec (no `uv add` needed in the course repo) |
| 3 | **Token Factory API key**: apply the Token Factory promo code from the Builder Program email at [Token Factory](https://tokenfactory.nebius.com/), then create an API key ([quickstart](https://docs.tokenfactory.nebius.com/quickstart)). Copy it once; it goes in `.env` as `NEBIUS_API_KEY` | ✅ 13 Dec |
| 4 | **`.env` file**: `02-multi-agent-media-workflows/code/.env` is created (git ignores it). Fill in `NEBIUS_API_KEY` and `NEBIUS_PROJECT_ID` | ✅ 13 Dec |
| 5 | **Let Python start Endpoints for me** (lesson 2.3 and HW2): **Option A chosen (13 Dec)**, Cloud Shell token. Check with `nebius_login.py`, below | ✅ 13 Dec: `nebius_login.py` passed |
| 6 | Bucket + AWS CLI: only for the **Job** path of 2.3. Not needed if HW2 uses an Endpoint | skip (Endpoint path) |

**Note on step 5: the Nebius CLI on Windows.** The course assumes the `nebius` CLI with a sign-in profile. The Nebius docs only support it on Ubuntu and macOS, and it isn't installed on this PC. Two ways around it:

- **Option A (no install, recommended):** sign in to **Cloud Shell** in the Nebius web console (it already has the CLI), run `nebius iam get-access-token` there, and paste the token into my script at a hidden prompt. `nebius-serverless` reads it from the `NEBIUS_IAM_TOKEN` environment variable, plus my project ID. The token is short-lived, so get a fresh one right before a run. Cloud Shell is also where I run the final `nebius ai endpoint list` check.
- **Option B:** install WSL (Ubuntu inside Windows), then the CLI there with `curl -sSL https://artifacts.nebius.cloud/cli/install.sh | bash` and `nebius profile create`. More setup, and the course code would then run inside WSL.

### My setup with the Cloud Shell token (Option A)

**1. Token Factory key.** In [Token Factory](https://tokenfactory.nebius.com/), apply the promo code from the Builder Program email, then create an API key and copy it.

**2. Project ID.** In the [Nebius AI Cloud console](https://console.nebius.com/) (not Token Factory), expand the project list; next to the project name click **⋯ → Copy project ID**. It starts with `project-`. My first try was an `aiproject-…` ID from Token Factory, and the check failed with "The project lookup failed".

**3. Fill in `.env`.** Open it in VS Code (or Notepad) and paste both values after the `=` signs, no quotes, then save:

```powershell
code C:\Users\feife\zoomcamp\production-ai-agents-for-media-generation\02-multi-agent-media-workflows\code\.env
```

**4. Get a sign-in token.** In the console, open **Cloud Shell** (a browser terminal; its CLI is already signed in to my account). Run:

```bash
nebius iam get-access-token
```

It prints one long line. Select it and copy it. A Cloud Shell session lasts up to an hour, and the token is short-lived: get a fresh one right before each run.

**5. Check everything (free, creates nothing).** In my own PowerShell:

```powershell
cd C:\Users\feife\zoomcamp\production-ai-agents-for-media-generation\02-multi-agent-media-workflows\code
```
```powershell
uv run python nebius_login.py
```

At `Paste the token`, paste with right-click or Ctrl+V (nothing shows), then Enter. Expected output:
- a line from `whoami` with my account and the project;
- `Endpoints (n):` and `Jobs (n):`, then `OK: no Endpoint is running and no Job is unfinished.` (My stopped HW1 Sana Endpoint may be listed as `STOPPED`; that's fine.)
- `Token Factory key works: … models available.` with `OK` next to `zai-org/GLM-5.3-Flash`.

My result (13 Dec): signed in, project in `eu-north1`, only my HW1 `sana-endpoint-4` listed (`STOPPED`), no Jobs. Token Factory: 24 models; `zai-org/GLM-5.3-Flash` and `nvidia/Nemotron-3.5-Super-VL` OK, but **`MiniMaxAI/MiniMax-M3.1-Flash` is MISSING** on my account, so in the 2.4 notebook its column shows `error` (expected), and my HW2 script uses only the two models I have.

The token lives only inside that Python process: it isn't saved in `.env`, on disk, or in the PowerShell history. [`nebius_login.py`](../02-multi-agent-media-workflows/code/nebius_login.py) is also the Windows stand-in for `nebius ai endpoint list` / `nebius ai job list` at the end of every session (or run those two commands in Cloud Shell).

Start Jupyter from the repo root, as in Module 1:

```powershell
uv run jupyter lab
```

---

## 3. Lessons: what to watch, do and remember

Each lesson lists **Watch**, **Do**, the **key ideas** and **self-check questions**. Answers are in section 7.

### Lesson 2.1: Environment preparation
📺 [Video](https://youtu.be/EWFMDi9p7sk) · 📄 [01-environment-preparation.md](../02-multi-agent-media-workflows/01-environment-preparation.md) · `code/gen.py` · 💲 reading is free; running it needs a Sana **and** a Wan2.2 Endpoint (H100, expensive)

**Do:** watch and read. **Don't run the video part**: Wan2.2-I2V-A14B is the ~126 GB video model from Module 1 (about 77 s per clip on an H100, plus a long load). Read [`gen.py`](../02-multi-agent-media-workflows/code/gen.py) instead: it's the Module 1 request code wrapped into two classes.

**Key ideas**
- `ImageGenerator.generate_image_tool(prompt) -> path` (Sana) and `VideoGenerator.generate_video_tool(prompt, image_path, duration, fps) -> path` (Wan2.2 image-to-video: the image becomes the first frame).
- The `_tool` methods return a **file path string**, because an agent can pass a string to the next tool.
- Wan needs `num_frames = 4k + 1` and width/height divisible by 16, so `gen.py` computes them.
- Settings live in `.env` (`IMAGE_ENDPOINT`, `VIDEO_ENDPOINT`, `VIDEO_TOKEN`), never in code.

**Self-check**
1. Why do the tool methods return a path instead of the image itself?

### Lesson 2.2: Creating the media agent ⭐
📺 [Video](https://youtu.be/uipMy9uKWtM) · 📄 [02-agent.md](../02-multi-agent-media-workflows/02-agent.md) · 💲 Token Factory tokens only (plus the Endpoints if you run it live)

**Do:** read it carefully: HW2 reuses all of it. Running it needs the Endpoints from 2.1, so I'll practise these ideas inside the HW2 script instead.

**Key ideas**
- The model: `OpenAIChatModel('zai-org/GLM-5.3-Flash', provider=OpenAIProvider(base_url='https://api.tokenfactory.nebius.com/v1/', api_key=...))`.
- `Agent(model=..., tools=[...], instructions=...)`; `result = await agent.run(idea)`; `result.output` is the answer.
- The agent rewrites a short idea into a **detailed prompt** for each model, and fills in arguments (duration, fps) from the instructions.
- **`NamedCallback`** prints `TOOL CALL (media_agent): generate_image_tool({...})`. This trace is HW2 requirement 4.
- The bug the lesson shows: the image had no person, but the agent only saw a *path*, so it made the video anyway. Fix: a `view_image` tool that returns the image with `ToolReturn(content=[BinaryContent(...)])`, so the LLM (which reads images) can look.
- But then the agent grades **its own** work. Lesson 2.4 fixes that with a separate judge.

**Self-check**
2. What does the agent "see" after `generate_image_tool` returns, and why was that a problem?
3. What does `NamedCallback` print, and why do you want it?

### Lesson 2.3: Starting and stopping GPUs from the agent ⭐ (the HW2 GPU tool)
📺 [Video](https://drive.google.com/file/d/1019dzNHCYowaTgl-yD5Fm_9yxtQiXgDT/view?usp=drive_link) · 📄 [03-gpu-tools.md](../02-multi-agent-media-workflows/03-gpu-tools.md) · 📓 `code/03-gpu-tools.ipynb` · 💲 course run on spot H100 ($2.07/h): Endpoint ~$0.15, Job ~$0.12

**Do:** read the lesson and the notebook code (`03-gpu-tools.ipynb`). Running the notebook is **optional**: my HW2 script does section 1 (the Endpoint the agent starts and stops) on a cheaper L40S, so I don't pay twice.

**Key ideas**
- **Who decides what:** the agent decides *when* (start, generate, stop). My code decides *everything that costs money or carries credentials*: container image, GPU, disk, spot or on-demand, token, caps, cleanup. The agent only sees `model: Literal["sana"]` and prompts.
- Tools: `start_endpoint("sana")` (create, or start if stopped, then `wait(probe="/v1/models")` until the model answers), `generate_image(prompt)`, `stop_endpoint("sana")`.
- **`try: agent.run(...) finally: stop_endpoints()`**: instructions only work while the agent runs; `finally` runs even when it crashes. A **Clean up** cell then *deletes* the Endpoints.
- **Stop vs delete:** stopped = no GPU billing, keeps config and URL, but a restart pulls and loads again (as slow as the first start). Delete when the run is over.
- **Endpoint vs Job for an agent:** Endpoint for "generate, look, regenerate" (one start, many requests). Job for "decide up front, run all prompts" (stops by itself, but every Job pays start + load again, so put 2–4 options in one Job).
- **Preempted vs failed:** a spot Job that ends `ERROR` with code `Preempted` is worth creating once more. Any other failure would fail again and bill again, so raise it.
- `ModelRetry` for bad tool input ("Send between 1 and 4 prompts", "Call start_endpoint first").

**Self-check**
4. Why does the cleanup live in `finally`, not in the agent's instructions?
5. HW2 needs "generate, judge, regenerate". Endpoint or Job? Why?
6. A spot Job ended `FAILED`. Should the code create it again?

### Lesson 2.4: Review images before making a video ⭐ (the HW2 judge)
📺 [Video](https://drive.google.com/file/d/1-lB3_eA2q7o0_AW2USHK48DRrpjzJPCO/view?usp=drive_link) · 📄 [04-judge-loop.md](../02-multi-agent-media-workflows/04-judge-loop.md) · 📓 `code/04-judge-loop.ipynb` · 💲 **no GPU**: LLM tokens only (about 20 judge calls)

**Do: run this notebook** (`uv run jupyter lab`, open `02-multi-agent-media-workflows/code/04-judge-loop.ipynb`). The GPU tools are replayed from Module 1 images, so it only needs `NEBIUS_API_KEY` in `code/.env`. It's the best rehearsal for HW2.

**Key ideas**
- **A checkable brief:** "Must show" / "Must not show" items you can see in one image. "Cozy" or "whimsical" can't gate anything.
- **A typed verdict:** `Review(verdict: Literal["PASS","RETRY"], problems: list[str], fix: str)`. A validator refuses a `RETRY` without problems and a fix, and PydanticAI asks the judge again.
- **Test the judge first** on images with known verdicts: one good, one obviously bad (a person), one subtly bad (a signature in the corner).
- **False acceptance** (PASS on a bad image → a wasted 20-min video) is worse than **false rejection** (one more cheap batch). Pick the judge model by fewest false acceptances, then most right, then fewest tokens.
- **Pin one judge model, no fallback**: a fallback would give verdicts from a model you didn't test.
- **Rules in code** (in the tools, through a `Card` in `deps`): max 2 batches, one saved review per image (no asking until it says PASS), no video without PASS, one video per card. `gate()` is plain code, tested with asserts and no LLM.
- **Agent delegation:** the `review_image` tool calls the judge agent, with `usage=ctx.usage` so the judge's tokens count in the run.
- When nothing passes after the limit, that's a **normal end**: the agent explains why there's no video.

**Self-check**
7. Why a separate judge instead of the 2.2 `view_image` check?
8. Which mistake is worse for this pipeline, a false acceptance or a false rejection? Why?
9. Why does `review_image` return the saved review the second time it's asked?
10. Why does the judge have no fallback model?

---

## 4. Homework 2, rewritten: 6 questions on the course notebooks (due Mon 14 Dec, 23:59 UTC)

On 13 Dec the course **rewrote Homework 2** ([homework.md](../cohorts/2026/homework/02-multi-agent-media-workflows/homework.md)). It's now 6 multiple-choice questions on the 2.3 and 2.4 notebooks, and any answer counts (`answer_type: any`). My portrait agent from the old version (section 4b below) is now the optional "Learning in Public" part. Submit: <https://datatalks.club/courses/production-ai-agents-generative-media/2026/homework/module2>, with the link to the notebooks with my runs.

| Q | Notebook | GPU? | Status | My answer |
|---|---|---|---|---|
| Q1 tool calls with an Endpoint | 2.3 section 1 | spot H100, ~$0.17 | ✅ 13 Dec | **3** (`start_endpoint` → `generate_image` → `stop_endpoint`) |
| Q2 images from a Job (6 prompts, max 4) | 2.3 section 2 | spot H100 Job + bucket, $0.12 | ✅ 13 Dec | **4** (the 6-prompt call was refused, then one Job of 4) |
| Q3 cost per Job image ($2.07/h) | 2.3 section 2 | (the Q2 run) | ✅ 13 Dec | **$0.03** (215 s → $0.123 / 4 = $0.0309) |
| Q4 PASS count with a shorter brief | 2.4 | no, LLM only | ✅ 13 Dec | **2** (the signature image now passes) |
| Q5 judge consistency, 15 calls | 2.4 | no, LLM only | ✅ 13 Dec | **15** (every call agreed) |
| Q6 reviews with `Card(max_batches=1)` | 2.4 | no, LLM only | ✅ 13 Dec | **2** (both RETRY, no video) |

### Q4–Q6: how to run them (no GPU, a few cents)

I added a section **"Homework 2: Q4-Q6"** at the end of [`04-judge-loop.ipynb`](../02-multi-agent-media-workflows/code/04-judge-loop.ipynb). It doesn't change any cell above it: Q4 makes a second judge from a shortened copy of the brief, so the full brief stays as it is for Q5 and Q6.

1. Start JupyterLab from the repo root, as before: `uv run jupyter lab`. It opens in the browser. Open `02-multi-agent-media-workflows/code/04-judge-loop.ipynb`. If it was still open from last time, close the tab and open it again (or **File → Reload Notebook from Disk**), so the new cells show up.
2. **Kernel → Restart Kernel**, so nothing old is left in memory.
3. Run the cells from the top through **section 3** (Setup, the brief, the judge, the test table, `Card`, the tools). The cell that compares the 3 judge models makes 9 calls; that's fine.
4. Scroll to the end and run the 3 Homework 2 code cells in order:
   - **Q4** prints each test image, its verdict with the shorter brief, and `Q4: N of 3 images got PASS`. Think first: the brief no longer forbids text and logos, so the image with only a **signature** problem may now pass.
   - **Q5** takes a minute or two (15 judge calls) and prints `Q5: N of 15 verdicts match the reference`.
   - **Q6** prints the agent's `TOOL CALL` lines, then `Q6: N reviews in card.reviews` and `card.clips`. With one batch, no image can PASS, so expect no video (`card.clips: None`).
5. Save the notebook (Ctrl+S in JupyterLab), so the outputs stay in it: the homework asks for the link to the notebooks with my runs.
6. Paste me the three `Q…:` lines and I'll fill in the table.

**What can go wrong:** an `AssertionError` in Q4 or Q5 means section 1 wasn't run (or the brief above was edited); run it again. A `429` or timeout from Token Factory: just run the cell again.

### Q4–Q6 results (13 Dec, judge `zai-org/GLM-5.3-Flash`)

| Image | Reference (full brief) | Q4: shorter brief | Q5: full brief, 5 runs | Q6: in `card.reviews` |
|---|---|---|---|---|
| `02-first-image.png` (telescope under the stars) | PASS | PASS | PASS ×5 | (in batch 2, never made) |
| `2b_gift_under_stars.webp` (Emma in the frame) | RETRY | RETRY: a person and her face | RETRY ×5 | RETRY |
| `h100_k01_illustration.png` (signature in the corner) | RETRY | **PASS** | RETRY ×5 | RETRY |

**Lessons:**
- **Q4: the judge checks only what the brief says.** With "readable text or letters" gone, a signature is no longer a problem. A brief that misses a rule lets that defect through, however good the judge is.
- **Q5: on clear-cut cases this judge is stable** (15/15). That doesn't prove it's stable on borderline images: my Reyes portrait got RETRY in one run and PASS in another.
- **Q6: the rules in code hold even when the agent wants more.** After 2 RETRYs the agent tried a second batch, the tool refused (`max_batches=1`), and with no PASS there's no video (`card.clips` is `None`). The agent told the user honestly why there is no video.


### Q1: how to run it (paid: a spot H100 for about 10 min, ≈ $0.35 of promo credits)

I added Homework 2 cells to [`03-gpu-tools.ipynb`](../02-multi-agent-media-workflows/code/03-gpu-tools.ipynb), and two functions to `nebius_login.py` (`agent_endpoints`, `delete_agent_endpoints`), because the course's listing and **Clean up** cells call the `nebius` CLI, which doesn't run on Windows. The course's own cells are unchanged.

1. Open **Cloud Shell** in the Nebius console (the `>_` icon) and keep it open: you'll need a fresh token from it.
2. Start JupyterLab from the repo root: `uv run jupyter lab`. Open `02-multi-agent-media-workflows/code/03-gpu-tools.ipynb`. **Kernel → Restart Kernel**.
3. Run the cells from the top, one by one with Shift+Enter:
   - **0. Setup** (2 cells), then **"Homework 2: sign in on Windows"**: in Cloud Shell run `nebius iam get-access-token`, copy the long token, paste it into the box under the cell, press Enter. Expect `Project: project-…` and `agent-... Endpoints now: []`.
   - **The card**: Emma's idea, then **"Homework 2: Leo's idea"**, which replaces it. Run both, in that order.
   - **Section 1**: the tool cells, the agent, then the **run cell**. 💸 The GPU starts billing here. Expect the Endpoint's states (`PROVISIONING` … `RUNNING`) for ~5–8 min, then `TOOL CALL` lines and the keyframe path.
   - **The image** (gallery): Leo's red bicycle should show.
   - **Skip** `print(agent_endpoints())`: it calls the CLI and fails on Windows.
   - **"Homework 2, Q1"**: prints the tool calls and `Q1: the agent made N tool calls`.
   - **"Homework 2: clean up now"**: deletes the Endpoint and waits until `no agent-... Endpoint left`. **Run it even if anything above failed.**
4. **Stop there.** Don't run section 2 (Jobs) yet: it needs the bucket setup (Q2–Q3).
5. Ctrl+S to save the outputs, then paste me the `Q1:` line and the clean-up output.

**If something goes wrong:**
- The run cell fails before `RUNNING` (e.g. no spot H100 available, or a quota error): run the clean-up cell, then paste me the error. Any answer counts, so we could switch to an L40S.
- `The project lookup failed` or `did not accept these credentials`: the token expired (Cloud Shell tokens are short-lived). Restart the kernel and sign in again with a fresh one.
- The run cell is interrupted: `finally` stops the Endpoint; the clean-up cell deletes it.


### Q1 result (13 Dec, 03:11)

- **3 tool calls:** `start_endpoint` → `generate_image` → `stop_endpoint`. The agent stopped the Endpoint itself, right after the image, as its instructions say; `finally` found nothing left to stop.
- Timeline: `PROVISIONING` → `STARTING` 53 s → `IMAGE_PULLING` 95 s → `RUNNING` 158 s, then a short `503` while Sana loaded, one image, `STOPPED` 48 s later. About 5 min of spot H100 ≈ **$0.17** (my estimate at $2.07/h).
- Clean-up (the Windows cell): `deleting` → `DELETING` → `no agent-... Endpoint left`.
- **The image:** a red bicycle on a sunny lawn, balloons by a wooden fence, watercolour style, no people or text. But **there's no bow on the handlebars**, which the idea asks for. Nobody reviews the image in 2.3: exactly what the 2.4 judge is for.
- Windows fix on the way: Jupyter runs cells inside an event loop and the Nebius SDK refuses sync calls there (`LoopError`). `nebius_login.py` now runs its listing on a worker thread, like `nebius_serverless` does.


### Q2–Q3, part 1: the bucket and its access key (once, free)

The Job writes its images to an Object Storage bucket (mounted at `/data`), and the notebook copies them back to the laptop. The course does that copy with the AWS CLI; I use `boto3` instead (already in the project), so nothing new to install. The copy needs an **S3 access key**, and Nebius only makes those with the `nebius` CLI, so that part runs in **Cloud Shell**.

`BUCKET=zoomcamp-hw2-xwrxii` is already in `code/.env` (a random name: bucket names must be unique in the region).

**1. Create the bucket** (console): sidebar **Storage → Object Storage** → **Create resource → Bucket**. Name: `zoomcamp-hw2-xwrxii`. Storage class **Standard**, size **Unlimited**, versioning **off**. Click **Create bucket**. (A few MB of images cost almost nothing.)

**2. Create a service account and its access key** (Cloud Shell, the `>_` icon). Based on the Nebius Object Storage quickstart, with the IDs written out: Cloud Shell's default (`nebius config get parent-id`) is my **tenant** `tenant-e00p6gvmm7ja2wab6d`, not my project, so the docs' `$(nebius config get parent-id)` would give the wrong ID. Paste all at once:

```bash
export PROJECT_ID=project-e00cjv9rpr00gt81g08pjj
export TENANT_ID=tenant-e00p6gvmm7ja2wab6d

export SA_ID=$(nebius iam service-account create \
  --parent-id $PROJECT_ID \
  --name object-storage-sa \
  --format jsonpath='{.metadata.id}')
echo "service account: $SA_ID"

export EDITORS_GROUP_ID=$(nebius iam group get-by-name \
  --name editors --parent-id $TENANT_ID \
  --format jsonpath='{.metadata.id}')
nebius iam group-membership create \
  --parent-id $EDITORS_GROUP_ID \
  --member-id $SA_ID

export ACCESS_KEY_ID=$(nebius iam v2 access-key create \
  --parent-id $PROJECT_ID \
  --account-service-account-id $SA_ID \
  --description 'HW2 notebook' \
  --format json | jq -r '.metadata.id')
echo "key resource id: $ACCESS_KEY_ID"
```

Expect `service account: serviceaccount-…` and `key resource id: …` (not empty). If a line prints an error, stop and check it before going on.

*13 Dec:* without `--parent-id` on `access-key create`, Nebius answered `InvalidNid ... found tenant`: that command also falls back to Cloud Shell's tenant default. My service account is `serviceaccount-e00xh0fr3bq0hre2by` (in the `editors` group).

**3. Show the two values the notebook asks for** (still in Cloud Shell, when you're about to run the notebook):

```bash
nebius iam v2 access-key get --id $ACCESS_KEY_ID --format json | jq -r '.status.aws_access_key_id'
nebius iam v2 access-key get --id $ACCESS_KEY_ID --format json | jq -r '.status.secret'
```

The first line is the **access key ID**, the second the **secret**. Paste each into the notebook's hidden boxes. They live only in the kernel: not in `.env`, not in a file. Note the `key resource id` printed in step 2: with it, `access-key get` shows them again later.

**After the homework:** the service account is in the `editors` group, so its key can change a lot more than this bucket. Delete the key when Q2–Q3 are done: `nebius iam v2 access-key delete --id accesskey-e00ddn7pxss76m8p96` (my key, created 13 Dec; the ID isn't the secret).

### Q2–Q3, part 2: run the Job (paid: a spot H100 Job, ~$0.25, maybe ~$0.50 if the agent makes two Jobs)

The Homework 2 cells in section 2 of [`03-gpu-tools.ipynb`](../02-multi-agent-media-workflows/code/03-gpu-tools.ipynb):
- **"Homework 2: the bucket on Windows"** (after the `BUCKET` cell): asks for the key, checks the bucket **for free**, and swaps `aws s3 cp` for `boto3`.
- The Job tool cell now records each Job's time (`job_runs`) and prints `Job time: …` (the homework's "print `seconds`"). Lines marked `# Homework 2, Q3`.
- **"Homework 2, Q2: ask for 6 prompts"** (after the Job agent cell): changes the first line of `job_instructions` to 6 prompts and builds the agent again.
- **"Homework 2, Q2 and Q3"** (after the gallery): prints `Q2:` and `Q3:`.
- **"Homework 2: check nothing is left (Windows)"**: the SDK check.

Steps:
1. JupyterLab (`uv run jupyter lab`), open the notebook, **Kernel → Restart Kernel**.
2. Run **Setup**, **sign in on Windows** (fresh Cloud Shell token), **Emma's idea**, **Leo's idea**.
3. In **section 1**, run only the cells that *define* things (the tools cell, `stop_endpoint`…, the image tool, the agent). **Skip the run cell** and everything after it up to section 2 (gallery, `agent_endpoints()`, Q1 count, clean up). Nothing in section 1 costs money unless you run its run cell.
4. **Section 2**, in order: the `BUCKET` cell, **the bucket on Windows** (paste key ID, then secret; expect `OK: the access key can read s3://zoomcamp-hw2-xwrxii`), the Job tool, the Job agent, **Q2: ask for 6 prompts**, the cancel cell, then the **run cell**. 💸 The GPU bills from here. Expect a `TOOL CALL` with 6 prompts that is refused (no Job), then one with ≤4 prompts, then the Job's states for several minutes, then `Job time: … s for N images`.
5. The **gallery**, then **Q2 and Q3** (paste me those lines), then **check nothing is left** (expect `OK: no Endpoint is running and no Job is unfinished`). **Skip** the course's **Clean up** cell (CLI).
6. Ctrl+S.

**If something goes wrong:**
- `check_bucket` fails (`AccessDenied`, `NoSuchBucket`, `InvalidAccessKeyId`): nothing has cost anything yet. Check the bucket name and the two pasted values; restart the kernel to be asked again.
- The Job ends `ERROR` with `NotEnoughResources` (no spot H100): paste me the error; any answer counts, so we could switch the Job to an L40S.
- The run cell is interrupted or fails: its `finally` cancels the unfinished Job; then run **check nothing is left**.


### Q2–Q3 result (13 Dec, 03:53)

- The agent first called `generate_keyframe_options` with **6 prompts**: refused by `MAX_OPTIONS = 4` (`ModelRetry`), no Job. It then sent **4 prompts in one call: one Job**, so `len(options)` = **4** (Q2).
- The Job: `PROVISIONING` → `STARTING` 62 s → `IMAGE_PULLING` 103 s → `RUNNING` 144 s → `COMPLETED` 206 s. `seconds` = **215 s** (create to end of wait).
- **Q3:** 215 / 3600 × $2.07 = **$0.123** for the Job, / 4 images = **$0.031 per image ≈ $0.03**.
- From `metrics.json`: Sana loaded in **51.7 s**; the images took 5.8 s, then **0.6 s each**. Almost all of the $0.12 is start-up and model load, the fixed cost F from Module 1: more images per Job would make each one much cheaper.
- **The 4 images** (832×480): every one has the red bicycle, lawn, fence and balloons, but the brief isn't met everywhere: #1 polka-dot bow on the handlebars ✓; #2 red bow ✓ but **scribbled signatures in two corners**; #3 crayon style, **no bow** and a signature; #4 a **gift box** in place of the bow. Another case for the 2.4 judge.
- Copied with `boto3` (no AWS CLI). Access key `accesskey-e00ddn7pxss76m8p96`: **delete it** now that Q2–Q3 are done.

---

## 4b. My portrait agent (the original Homework 2, now Learning in Public, due Mon 14 Dec, 23:59 UTC)

Full text: [homework.md](../cohorts/2026/homework/02-multi-agent-media-workflows/homework.md) · Submit: <https://courses.datatalks.club/production-ai-agents-generative-media/homework/module2>

**Task:** turn Homework 1 into an agent. Same idea and model: **anime RPG character portraits with Sana 1.6B**, records in [`npcs.csv`](../01-consistent-media-generation-on-serverless-gpus/code/hw1/npcs.csv).

| Requirement | My plan |
|---|---|
| 1. A GPU tool the agent starts and stops (or a Job) | Agent tools `start_endpoint` / `generate_portrait` / `stop_endpoint`, as in 2.3 section 1. My code fixes the image (`sana-serve`), the GPU (**preemptible L40S**, like HW1: ~$0.81/h instead of $2.07/h for an H100), the disk and the token |
| 2. Generation | The agent reads each character record and writes the Sana prompt |
| 3. A judge | A second agent with its own instructions and a typed `Review` (PASS / RETRY + problems + fix), pinned model, sees the image. On RETRY the agent regenerates with the fix, **max 3 attempts per character** (enforced in code). A `keep_portrait` tool only accepts a portrait that got PASS (the gate) |
| 4. A trace | `NamedCallback` prints every tool call (media agent and judge) |
| Leave nothing running | `finally:` stop + delete the Endpoint; then `nebius ai endpoint list` in Cloud Shell |

**Expected cost:** one Endpoint run of ~12–15 min RUNNING (≈ 6 min start + 1 min load + the agent loop) ≈ **$0.20** of GPU credits, plus a few cents of Token Factory tokens.

### Steps (we do them one by one)

1. ✅ **Setup** (13 Dec): Token Factory key, project ID, `.env`, Cloud Shell token, `nebius_login.py` passed (section 2).
2. ✅ **Run the 2.4 notebook** (13 Dec, no GPU): saw the judge pattern work.
3. ✅ **The script** (13 Dec): [`hw2_media_agent.py`](../02-multi-agent-media-workflows/code/hw2_media_agent.py), explained below.
4. ✅ **Judge test without GPU** (13 Dec): both models reviewed my 10 HW1 portraits; GLM-5.3-Flash pinned as the judge (results below).
5. ✅ **Real runs** (13 Dec): run 1 kept 6/10, then crashed on a request limit (Endpoint cleaned up); run 2 kept 3 of the other 4. **9/10 portraits, Brom has none. Total GPU ≈ $0.22.**
6. ◐ **Check nothing is running** ✅ (both runs ended with `OK: no Endpoint is running and no Job is unfinished`), results copied to `code/hw2/results/` ✅, answer sheet filled ✅. Still to do: commit, push, submit.

### Step 3: how my script works

[`hw2_media_agent.py`](../02-multi-agent-media-workflows/code/hw2_media_agent.py) is lessons 2.3 + 2.4 for my RPG portraits:

| Part | Who | What it does |
|---|---|---|
| `start_endpoint("sana")` / `stop_endpoint("sana")` | agent calls, **my code configures** | Creates a Sana Endpoint on a **preemptible L40S** (`gpu-l40s-a`, `1gpu-8vcpu-32gb`, 500 GiB disk), waits until `/v1/models` answers, stops it. The agent never sees the image name, GPU or token |
| `generate_portrait(character_id, prompt)` | agent | One 512×512 image with HW1's settings (20 steps, guidance 4.5, seed 7, then 8, 9 on retries). Saved as `runs/hw2/images/npc01-try1.png` with its prompt next to it. **Max 3 tries per character**, enforced in code |
| `review_portrait(character_id, image)` | agent → **judge** | The separate `image_judge` agent (pinned `GLM-5.3-Flash`, no fallback) sees the image and the character record and returns a typed `Review`: PASS, or RETRY + problems + fix. **One review per image** (asking again returns the saved one) |
| `keep_portrait(character_id, image)` | agent → **gate** | Copies the image to `runs/hw2/kept/npc01.png` **only if it got PASS**. Otherwise refuses with the reason (`ModelRetry`) |
| `finally: cleanup()` | **my code** | Stops and deletes the Endpoint and waits until it's gone, even after a crash or Ctrl+C, then lists what's left in the project |
| `NamedCallback` + `trace.txt` | my code | Prints every `TOOL CALL`, every `IMAGE` and every `JUDGE` verdict, and saves it all to `runs/hw2/trace.txt`. `summary.json` has every attempt, verdict, cost and timing |

**Tested offline (13 Dec)** with scripted fake LLMs and a fake Endpoint (no money, no network): the gate refused an unreviewed and a RETRY portrait, the judge was asked once per image, the 4th try was refused, and the Endpoint was stopped and deleted, also when the run crashed halfway. The test found two real bugs, fixed before any paid run:
- a `generate_portrait` call before the Endpoint was running used up a try without making an image;
- PydanticAI ends the whole run when a tool refuses twice in a row (default `retries=1`). The gate is *meant* to refuse, so the media agent now allows 5 (and the judge 3).

### Step 4: test the judge on my HW1 portraits (free)

```powershell
cd C:\Users\feife\zoomcamp\production-ai-agents-for-media-generation\02-multi-agent-media-workflows\code
```
```powershell
uv run python hw2_media_agent.py --judge-only --judge-models zai-org/GLM-5.3-Flash,nvidia/Nemotron-3.5-Super-VL
```

It sends each of the 10 portraits in `01-.../code/hw1/results/` with its record to both judge models (20 judge calls, a few cents of tokens) and prints one `JUDGE` line per portrait. Then I open the portraits and decide for each one: **do I agree?** A PASS on a portrait that has a real problem (a false acceptance) matters most. The verdicts are saved in `runs/hw2/judge_test.json`. The model with the fewest false acceptances becomes the judge for the real run (`--judge-model`, default GLM-5.3-Flash).

#### My judge test results (13 Dec)

| Portrait | GLM-5.3-Flash | Nemotron-3.5-Super-VL | What I see | Who's right |
|---|---|---|---|---|
| npc01 Aria, 02 Kael, 03 Lumi, 05 Seraphine, 09 Pip, 10 Zephyr | PASS | PASS | All match their records. Seraphine's hood has runes, but her record asks for "silver runes", so they aren't "text" | both ✓ |
| npc04 Brom | RETRY: apron is clean, record says **soot-stained** | RETRY: goggles **over his eyes**, record says on the forehead | The apron really is clean tan leather. The goggles **are** on his forehead | GLM ✓. Nemotron: right verdict, **made-up reason**, so its fix would mislead the agent |
| npc06 Tomas | RETRY: stern, not a kind smile | RETRY: same | Stern frown, no smile | both ✓ |
| npc07 Mira | RETRY: **$** on the coin counts as text | RETRY: same | A clear $ on the coin | both ✓ |
| npc08 Reyes | RETRY: fresh **bleeding cut**, not a healed scar; "lettering" on the left pauldron | **PASS** | The cheek mark is a red bleeding wound. Zoomed in, the pauldron has rivets, no letters | GLM ✓ on the scar (its lettering claim is wrong). Nemotron: **false acceptance** |

**Decision: pin `zai-org/GLM-5.3-Flash` as the judge** (the script's default): 0 false acceptances vs 1, and its reasons match the images better. It's strict (4 of 10 RETRY), so the real run will regenerate a few characters. Brom's soot may be hard for Sana to draw: if it fails 3 times, the agent reports "no portrait" for him. That's a normal end, not an error.

What I learned: a judge can give the **right verdict for the wrong reason** (Nemotron on Brom), and that's still a problem, because the agent rewrites its prompt from the fix. So I check the *reasons*, not just PASS/RETRY.

### Step 5: the real run (paid: about $0.25)

**Before:** about an hour free, and the laptop plugged in and not going to sleep. Close nothing while it runs.

1. In Cloud Shell, get a fresh token: `nebius iam get-access-token`, and copy it.
2. In PowerShell:
   ```powershell
   cd C:\Users\feife\zoomcamp\production-ai-agents-for-media-generation\02-multi-agent-media-workflows\code
   ```
   ```powershell
   uv run python hw2_media_agent.py
   ```
3. Paste the token at the hidden prompt and press Enter. Then just watch:
   - `TOOL CALL (media_agent): start_endpoint(...)`, then `Created agent-sana-...`, then the library's state changes (`PROVISIONING`, `STARTING`, ... `RUNNING`, then the model load). **About 5–7 minutes**, the same startup as HW1.
   - Per character: `TOOL CALL ... generate_portrait`, `IMAGE: npc01-try1.png`, `TOOL CALL ... review_portrait`, `JUDGE ... PASS/RETRY`, and `keep_portrait` or a new `generate_portrait`.
   - `stop_endpoint`, the agent's one-line-per-character answer, `Cleanup: stopping and deleting`, `Deleted this run's Endpoint.`, then the cost estimate and `OK: no Endpoint is running and no Job is unfinished.`

**Expected:** ~6 min start + ~1 min load + ~10 min for 10 characters ≈ **15–20 min billed ≈ $0.20–0.27** at $0.81/h, plus a few cents of Token Factory tokens.

**If something goes wrong:**
- **Ctrl+C** is safe: the script still stops and deletes the Endpoint (`finally`).
- **Closing the PowerShell window** or the laptop sleeping is *not* safe: the cleanup can't run. Then get a token and run `uv run python nebius_login.py`; if an `agent-sana-...` Endpoint shows `RUNNING`, delete it in the console (Serverless AI → Endpoints).
- `Nebius did not accept these credentials`: the token expired or wasn't copied whole. Get a new one.
- `CapacityError` / no free GPU: nothing was billed for long; try again later.

**After:** results in `code\runs\hw2\` (git ignores it): `kept\` (the portraits that passed), `images\` (every try with its prompt), `trace.txt`, `summary.json`. In step 6 I copy `kept\`, `trace.txt` and `summary.json` to `code\hw2\results\` to commit them.

### Run 1 (13 Dec, 01:53): 6 of 10 portraits, then a crash, and the cleanup worked

Results: `code/runs/hw2/run-20261213-015337/` (`trace.txt`, `summary.json`, `images/`, `kept/`).

- **Endpoint:** created 01:53:44, `RUNNING` after **148 s** (HW1: 328 s), model ready soon after. Billed about **540 s ≈ $0.12**.
- **Each image took ~2.4 s**, as in HW1. Most of the time went to the start and to the LLM calls (agent + judge), not the GPU.
- **Kept on the first try:** Aria, Lumi, Seraphine, Reyes. **After one RETRY:** Kael (extra neck scarf), Tomas (stern instead of smiling).
- **3 RETRYs, no portrait:** Brom (pointed elf ears every time, clean apron, then goggles over the eyes) and Mira (a $ on the coins every time, a coin instead of a pouch). The 4th `generate_portrait` for Brom was refused by the code: the cap worked.
- **Crash at Pip:** `UsageLimitExceeded: request_limit of 50`. The judge's runs add to the media agent's request counter (`usage=ctx.usage`), but each `agent.run` has its own limit, and the judge's was still PydanticAI's **default 50**. **The `finally` cleanup still stopped and deleted the Endpoint**, and the final check printed `OK: no Endpoint is running`.

**What the judge caught:** the extra scarf, the stern face, Brom's elf ears (it inferred "dwarf → round ears" itself), the $ on Mira's coins, the missing pouch.

**What the judge missed:** Kael's kept portrait **still has the green neck scarf** it complained about one try earlier. Reyes's kept portrait has a **fresh bleeding cut**, which the same judge rejected in my HW1 test. Same model, same instructions, different verdict: an LLM judge isn't fully consistent from call to call.

**Why Brom and Mira kept failing:** the agent put the fixes into the prompt as words: "NOT pointed elf ears", "no letters no dollar signs". An image model has no real "not": naming a thing makes it more likely to appear. Sana has a separate **negative prompt** for that.

**Fixes before run 2 (tested offline):**
1. `REQUEST_LIMIT = 250` for **both** the media agent's run and every judge run. An offline test with 60+ requests crashed at limit 50 and passes now.
2. `generate_portrait(..., avoid="pointed elf ears, dollar sign")`: things to leave out go to Sana's `negative_prompt`, and the instructions say never to write "no ..." in the prompt.
3. Every real run writes to its own `runs/hw2/run-<time>/` folder, so run 2 can't overwrite run 1.

### Run 2 (13 Dec, 02:10): Brom, Mira, Pip, Zephyr

```powershell
uv run python hw2_media_agent.py --characters npc04,npc07,npc09,npc10
```

Results: `code/runs/hw2/run-20261213-021049/`. `RUNNING` after 154 s, Endpoint billed **441 s ≈ $0.10**, median image **2.35 s**, 31 LLM requests (well under the new limit). The agent stopped the Endpoint itself; the code then deleted it.

| Character | Tries | Result | What happened |
|---|---|---|---|
| Brom (npc04) | 3 | **no portrait** | `avoid: pointy elf ears` worked: round ears every time. But try 1 had no braids and a clean apron; try 2 had braids but armour, ink splatter and a white background; try 3 had a soot apron but no braids and a chibi style. The judge was right each time |
| Mira (npc07) | 2 | kept try 2 | Try 1: no pouch, one floating coin. Try 2: a leather pouch with **plain** coins, no $ anywhere |
| Pip (npc09) | 2 | kept try 2 | Try 1: the tray was **fused into her shoulder** (the judge caught it). Try 2: held with both hands |
| Zephyr (npc10) | 1 | kept try 1 | Feathered hat, lute on his back, relaxed smile. The teal hair is loose, **not clearly a ponytail**: a small miss |

**The negative prompt (`avoid`) was the fix that mattered:** in run 1, every Brom had elf ears and every Mira had $ coins; in run 2, none did.

### All 10 characters

| | Aria | Kael | Lumi | Brom | Seraphine | Tomas | Mira | Reyes | Pip | Zephyr |
|---|---|---|---|---|---|---|---|---|---|---|
| Run | 1 | 1 | 1 | 1 + 2 | 1 | 1 | 2 | 1 | 2 | 2 |
| Tries | 1 | 2 | 1 | 3 + 3 | 1 | 2 | 2 | 1 | 2 | 1 |
| Kept | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

**Totals:** 23 images generated, 13 RETRY, 9 kept. GPU: 540 s + 441 s ≈ **$0.22** (two Endpoint starts; one clean run would have been ~$0.15). Token Factory: a few cents.

**Committed evidence:** `code/hw2/results/` (the kept portraits, `trace.txt` and `summary.json` of both runs, and `judge_test.json`). `runs/` is git-ignored.

### Answer sheet (filled in 13 Dec)

| Q | Question | My answer |
|---|---|---|
| 1 | Which GPU tools did your agent use? | **Serverless Endpoint** (a Sana Endpoint on a preemptible L40S that the agent starts with `start_endpoint` and stops with `stop_endpoint`; my code deletes it in `finally`) |
| 2 | What media did your agent generate? | **Images with Sana**: anime RPG character portraits (Sana 1.6B, `Sana_1600M_1024px_diffusers`, 512×512) |
| 3 | What criteria does your judge check? | 1. **One character**, head and shoulders, facing the viewer. 2. **Matches the character record**: every visible feature in the description (hair colour and style, eye colour, ears, beard, clothes or armour, accessories and items), expression roughly right. 3. **Anime style**: clean line art and cel shading, not photorealistic or 3D. 4. **Plain light background**, no scenery. 5. **No text**: no letters, signature, watermark, logo or frame, corners included. 6. **No visible defects**: deformed face, wrong number of eyes, extra or mangled fingers or limbs, objects merged into the body. PASS only if all six hold; otherwise RETRY with the problems and a fix for the prompt |

---

**Form fields:**
- Homework URL: my fork's Module 2 code folder, once pushed: <https://github.com/fenniez2334/production-ai-agents-for-media-generation/tree/main/02-multi-agent-media-workflows/code>
- One thing the judge caught: Pip's tray fused into her shoulder, and Brom's elf ears. One thing it missed: Kael's kept portrait still has the neck scarf it complained about one try earlier.
- Learning in public: skipped (my choice).

---

## 5. Capstone notes from Module 2

The capstone needs "an agent with 2+ tools" and an eval: this module gives both. My RPG idea can grow into: portrait (Sana) → expression variants or a scene (Qwen-Image-Edit) → a voice line (Kokoro), with a judge per asset type.

---

## 6. Fast-track plan

| When | What | Time |
|---|---|---|
| **Sat 12 Dec** | Read/watch 2.1 and 2.2. Setup steps 3–5 (Token Factory key, `.env`, sign-in path) | 60 min |
| | Read/watch 2.3 and 2.4. Run the 2.4 notebook (no GPU) | 60 min |
| **Sun 13 Dec** | HW2 steps 3–4: judge brief, script, free dry run on my HW1 portraits | 60 min |
| | HW2 step 5: the real run on the L40S Endpoint (~15 min billed). Check nothing runs | 30 min |
| **Mon 14 Dec** | Fill in the answers, commit, **submit before 23:59 UTC** | 20 min |

---

## 7. Self-check answer key

1. The agent passes values between tools as text: a path from `generate_image_tool` can go straight into `generate_video_tool(image_path=...)`. Images also don't fit in a function result string.
2. Only the path string. It never saw the pixels, so it couldn't notice that the person was missing, and made a video from a bad image.
3. One line per tool call with the agent's name, the tool and its arguments. It shows *what the agent actually did* (which prompts it wrote, in which order it called tools), which `result.output` hides.
4. Instructions only work while the agent runs. A crash, a timeout or an interrupt skips them, but `finally` always runs, so the Endpoint gets stopped either way.
5. An Endpoint: generate, look, regenerate is a loop of single requests that reuse one start and one model load. A Job pays start + load again for every new batch.
6. No. Only `ERROR` with code `Preempted` (Nebius took the GPU back) is worth one retry. `FAILED` means the script failed; it would fail again and bill again.
7. In 2.2 the model that wrote the prompt grades its own image, and it accepted one without the person. A separate judge has its own instructions, one job (compare with the brief), a typed answer code can branch on, and can be tested on known images.
8. False acceptance: it lets a bad keyframe into a ~20-minute video Job. A false rejection only costs one more keyframe batch.
9. So the agent can't keep asking until one call happens to say PASS. One image, one vote.
10. A fallback would switch to a different, untested model on a busy minute, so verdicts would come from a judge you never checked.

---

## My notes
- (write observations, surprises and questions for office hours here)
