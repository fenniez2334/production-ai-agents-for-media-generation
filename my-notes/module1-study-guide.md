# Module 1 Study Guide: Consistent Media Generation on Serverless GPUs

My notes for "Week 1" of the Production AI Agents for Generative Media course. Module 1 actually runs three weeks (Mon 16 Nov to Sun 6 Dec 2026).

> ⏰ **Deadline: Homework 1 is due Mon 7 Dec 2026, 23:59 UTC.** Today is Sun 6 Dec, so use the fast-track plan below. Module 2 starts Mon 7 Dec.
>
> 💸 **Golden rule:** an Endpoint bills while it is `RUNNING`, even with no requests. A DevLab bills its disk until you **delete** it. Stop or delete everything when you finish, and check **Billing → Usage** the next day.

---

## 1. The big picture (read this first)

The whole course builds one system, a **Personalized Media Factory**:

```
brief (prompt + data record + constraints)
   → Agent (LLM) plans the asset          ← Module 2
   → GPU models make image / voice / video ← Module 1 (this week)
   → Check: regenerate if not good enough  ← Module 2 / 4
   → Scale 1 → 1,000+ records, cost/asset  ← Module 3
```

Module 1 is **"make it work"**. You learn to:

1. Choose a media model (size, VRAM, speed, quality, licence)
2. Get one asset out of a GPU you rent by the second (an **Endpoint**, or JupyterLab in a **DevLab**)
3. Understand what goes into a GPU container and what stays out
4. Choose between **serving** (Endpoint, one request at a time) and **batch** (Job, N records, then it stops)
5. Turn measured times into **cost per asset**: `cost per asset = F/N + c`

The running example: a toy store sends every child a personalized holiday card (illustration + greeting voice + animated clip + jingle). It starts with Emma, 7, who wants a telescope.

---

## 2. Setup checklist

| # | Step | Status |
|---|---|---|
| 1 | Join the [Nebius AI Builder Program](https://dev.nebius.com/builders). Two emails arrive: **AI Cloud** code (GPUs, used now) and **Token Factory** code (LLMs, used in Module 2) | ☐ |
| 2 | Create a [Nebius AI Cloud account](https://console.nebius.com/) (follow the promo email; no bank card needed) | ☐ |
| 3 | [Billing](https://console.nebius.com/billing/) → **Apply promo code** → check the balance in transactions | ☐ |
| 4 | Clone the repo, install `uv` | ✅ done (uv 0.11 installed) |
| 5 | `uv sync --extra notebooks` | ✅ done (Python 3.12 venv in `.venv/`) |
| 6 | Register on the [course platform](https://courses.datatalks.club/production-ai-agents-generative-media/) and join Slack channel `#course-ai-mediagen` | ☐ |

Start Jupyter from the repo root:

```powershell
uv run jupyter lab
```

Troubleshooting: on this machine `uv` prints `Missing expected target directory for Python minor version link`. That's harmless: the environment still installs and the lesson code imports fine. Docker isn't installed. You don't need it this week, because lesson 03 is a reading lesson.

---

## 3. Lessons: what to watch, do and remember

Total video time is about 70 minutes. Each lesson below lists **Watch**, **Do**, the **key ideas**, and **self-check questions**. Try to answer them before you look at the answer key in section 7.

### Lesson 01: Landscape, modalities and model families
📺 [Video, 19 min](https://youtu.be/ssxOBJDUdYw) · 📄 [01-landscape.md](../01-consistent-media-generation-on-serverless-gpus/01-landscape.md) · 💲 free

**Do:** read it and look at the Emma example assets in `assets/`.

**Key ideas**
- One card means five steps: Sana (image), Qwen-Image-Edit (same character, new scene), Wan2.2 I2V (image → 5 s clip), Kokoro (voice), ACE-Step (jingle).
- Every model choice means picking **which model**, **how to run it**, **what it costs** and **what the licence allows**.
- Video is expensive: Wan2.2-A14B has ~126 GB of weights and takes ~77 s per clip on an H100, while a Sana image takes ~1 s.

**Self-check**
1. Why is a video clip so much more expensive than an image?
2. Name the model this course uses for each modality.

### Lesson 01b: What "consistent" means
📄 [01-consistency.md](../01-consistent-media-generation-on-serverless-gpus/01-consistency.md) · no video, about 10 min reading

**Key ideas**: the five kinds of consistency.

| Kind | Meaning | Main tool |
|---|---|---|
| Reproducibility | same settings + seed → same output | record and fix the seed and versions |
| Identity | same character in a new scene | **reference images** (image editing), LoRA |
| Temporal | no flicker or drift within a clip | short clips, evaluation |
| Cross-asset | card, clip and next shot show the same character | image first, then image-to-video |
| Voice | same voice everywhere | preset voices / one fixed reference clip |

**Self-check**
3. A fixed seed gives you which kind of consistency, and which kind does it *not* give you?

### Lesson 02: First media generation in a few minutes ⭐ (hands-on, the homework builds on it)
📺 [Video, 14.5 min](https://youtu.be/MvYApjjGsv0) · 📄 [02-first-generation.md](../01-consistent-media-generation-on-serverless-gpus/02-first-generation.md) · 📓 `code/nb-first-generation-local.ipynb` · 💲 about $0.75/h preemptible L40S while RUNNING

**Do (Option A, recommended):**
1. Open the [Sana template](https://console.nebius.com/serverless/endpoint/create?template=sana), generate the token and **copy it before Create** (it's shown only once).
2. Click Create and **note the time**. Copy the HTTPS URL.
3. Watch it go `PROVISIONING → STARTING → IMAGE_PULLING → RUNNING`. Note when it reaches RUNNING (that's your *startup time*).
4. Run the notebook: connect (it saves the URL and token to `code/.env`, which git ignores), wait until ready, generate, then the seed experiments.
5. Fill in the *Your notes* cell.
6. **Keep the Endpoint running only if you'll do the homework right away** (see section 4). Otherwise **Stop** it.

**Key ideas**
- `RUNNING` ≠ ready. The model still downloads ~9.7 GB and loads, so you get `502` until `/v1/models` answers.
- API shape: `POST /v1/images/generations` with an OpenAI-style body, image back as base64 in `data[0].b64_json`.
- Same prompt + seed + settings + same server = identical bytes (same hash). A different GPU or library version can change the bytes.
- A seed doesn't keep a character across scenes. To keep one, you give the model the character itself (reference image, LoRA).

**Self-check**
4. What's the difference between "RUNNING" and "ready"?
5. What must stay fixed to get the exact same image again?
6. What's the difference between Stop and Delete for an Endpoint?

### Lesson 03: Containers for generative AI
📺 [Video, 9 min](https://youtu.be/WiaAO-c2arU) · 📄 [03-containers.md](../01-consistent-media-generation-on-serverless-gpus/03-containers.md) · compare `code/docker/Dockerfile.bad` with `code/docker/Dockerfile` · 💲 free (reading)

**Do:** before you read the fixes, open `Dockerfile.bad` and try to find the five faults yourself.

**Key ideas: the five fixes**
1. **Base image/platform:** use a CUDA runtime image that matches the GPU host (`linux/amd64`).
2. **Dependencies:** install pinned requirements *before* copying code, so code edits don't redo the slow install layer.
3. **Weights:** don't bake 10–100+ GB of weights into the image. Download them into a cache at start (or mount a volume).
4. **Secrets:** no tokens in the Dockerfile or image. Pass them at runtime. Copy only the files you name, and use `.dockerignore`.
5. **Outputs:** write results to a bucket or volume, not into the container, because the container disappears.

**Self-check**
7. Name three things that should stay *out* of a GPU worker image.

### Lesson 04: Serving vs batch inference
📺 [Video, 16 min](https://youtu.be/BTr2Df4FlJw) · 📄 [04-serving-vs-batch.md](../01-consistent-media-generation-on-serverless-gpus/04-serving-vs-batch.md) · `code/batch_inference.py`, `code/nb-santa-cards.ipynb` · 💲 about $1.20–2.60 for a 10-kid Job on an H100

**Do:** watch and read. Running the Job is **optional** and costs credits. If you're short on time, skip running it this week: Module 3 goes deep on Jobs.

**Key ideas**
- **Endpoint** = always-on HTTP server, for interactive serving. It bills while RUNNING.
- **Job** = runs a container to completion over N records, writes to a bucket, then **stops billing**. Use it for batch.
- Load each model **once**, process every record, free the GPU, then move to the next model.
- Spot/preemptible is cheaper but can be taken back, and the spot price isn't capped unless you set a pricing policy.

**Self-check**
8. You need 500 cards by tomorrow morning and nobody waits for any single card. Endpoint or Job? Why?

### Lesson 05: Measuring startup, load and generation costs ⭐ (the homework math)
📺 [Video, 10.5 min](https://youtu.be/s56Oo8zBXok) · 📄 [05-measuring-costs.md](../01-consistent-media-generation-on-serverless-gpus/05-measuring-costs.md) · 📓 `code/nb-measuring-costs.ipynb` · 💲 free (it reads saved runs, no GPU needed)

**Do:** run the notebook locally (`uv run jupyter lab`, sections 0–6).

**Key formulas** (memorize these)

```
rate              = price_per_hour / 3600                (USD per second)
F (fixed per run) = rate × (startup_s + load_s)          paid once per run
c (per asset)     = rate × median_generation_s           paid once per asset
cost per asset(N) = F / N + c
breakeven vs API  = ceil( F / (p − c) )   where p = API price per asset
                    (if p ≤ c → self-hosting never wins, write 0)
```

**Key ideas**
- Use the **median** generation time, so the slow first warm-up asset doesn't count.
- Small batches are dominated by **F** (cache weights to cut it). Large batches are dominated by **c** (faster generation, cheaper GPU).
- A faster GPU isn't always cheaper per asset, because cost = price × time.
- Parallel workers buy wall-clock time with money: each one pays F again.

**Self-check**
9. Startup 180 s, load 120 s, median 1.5 s per image, at $0.75/h. What's the cost per image at N = 1000?

---

## 4. Homework 1: GPU Media Worker (due Mon 7 Dec, 23:59 UTC)

Full text: [homework.md](../cohorts/2026/homework/01-consistent-media-generation-on-serverless-gpus/homework.md) · Submit: <https://courses.datatalks.club/production-ai-agents-generative-media/homework/module1>

**Task:** generate **10 assets in one run** (one startup, one load, ten generations), time it, and project the cost per asset at N = 1000. Compare with a per-call API.

### Recommended path: Sana Endpoint plus my helper script

I wrote [`code/hw1_gpu_media_worker.py`](../01-consistent-media-generation-on-serverless-gpus/code/hw1_gpu_media_worker.py). It reuses the course helpers, waits for readiness (timing the model load), generates 10 images with seeds 7, 8 and so on (Sana's default seed is 7), writes `runs/hw1/metrics.json`, and prints the answers to Q6 and Q7.

1. **Pick your creative idea** (Q1). Edit `DEFAULT_PROMPTS` in the script, or write 10 prompts, one per line, in a text file. (The default is a fox character across 10 winter scenes. Make it yours!) No real people, brands or known characters.
2. **Look up today's price** for a preemptible L40S: [Compute pricing](https://docs.nebius.com/compute/resources/pricing). The course quoted $0.75/h on 2026-11-16.
3. **Create a fresh Sana Endpoint** from the [template](https://console.nebius.com/serverless/endpoint/create?template=sana) (copy the token *before* Create). **Write down the clock time you click Create**, e.g. `14:02:10`.
4. While it's still starting, copy the Endpoint's HTTPS URL and run (put your Create time after `--created-at`):

   ```powershell
   cd 01-consistent-media-generation-on-serverless-gpus/code
   ```
   ```powershell
   uv run python hw1_gpu_media_worker.py --prompts-file hw1/prompts.txt --size 512x512 --price-per-hour 0.75 --created-at 14:02:10
   ```
   - It asks for the URL and token: paste them now, while the Endpoint is starting (the token doesn't show as you paste).
   - Then it waits: **press Enter the moment the console shows RUNNING.** The script measures the startup (Create → RUNNING) and then the model load (RUNNING → model answers) for you.
   - If a request fails partway, it saves `runs/hw1/metrics_partial.json` and tells you to stop the Endpoint.
   - (Alternative to `--created-at`: work out the seconds yourself and pass `--startup-s 210`.)
   My idea: 10 anime RPG characters. Records are in `code/hw1/npcs.csv`, prompts in `code/hw1/prompts.txt` (one per line, shared style text at the end). Size: **512x512**, the course default (decided 6 Dec, paying myself). Going smaller doesn't save real money: Sana is built for 1024px and looks noticeably worse at 256, while 10 images at 512 cost about one cent of GPU time. The bill comes from the minutes the Endpoint is RUNNING.

   **Paying myself: keep the RUNNING minutes short** (at $0.75/h, every minute costs ~$0.0125):
   - Have everything ready *before* clicking Create: today's price looked up, `code/.env` cleared (or absent), this command typed in a terminal.
   - Start the script as soon as the Endpoint shows RUNNING. It waits for the model load itself.
   - Run the 10 images once. Don't re-run unless something failed.
   - Lesson 02's notebook experiments are optional. If you want them, run them on the *same* Endpoint right after the script, not on a new one later.
   - Stop the Endpoint as soon as the script prints its numbers. Check Billing → Usage the next day.
   - Expected total: roughly 15–30 min RUNNING ≈ **$0.20–0.40**.
   Replace 0.75 and 180 with your own numbers. Add `--api-price <USD>` once you know the API price, or recompute later with the formula.
5. **Stop the Endpoint** right away.
6. **Find a per-call API price** for Sana (or the closest equivalent, if no service sells Sana), for example on fal.ai or Replicate. Write down the price and the date you read it. Breakeven = `ceil(F / (p − c))`. With a cheap, fast model like Sana, `p ≤ c` is possible, and then the answer is "never (0)".

### Answer sheet (fill in after your run)

| Q | Question | My answer |
|---|---|---|
| 1 | Creative idea and why (2–3 sentences) | I'm making an anime-style fantasy RPG (planned for RPG Maker) and need portraits for my party members and NPCs. I generated 10 different characters, from heroes to villagers, in one shared anime art style, to test whether a serverless GPU can be my character-art pipeline and what one portrait costs at game scale. |
| 2 | Model | Sana 1.6B (`Efficient-Large-Model/Sana_1600M_1024px_diffusers`), deployed from the Nebius Serverless AI Cookbook's Sana Endpoint template |
| 3 | Modality | Image |
| 4 | How you ran it | Endpoint |
| 5 | GPU | L40S (`gpu-l40s-a`, preemptible, `1gpu-8vcpu-32gb`) |
| 6 | Median generation time per asset (s) | **2.44 s** (measured 2026-12-08) |
| 7 | Projected cost per asset at N = 1000 (USD) | **$0.000635** (F = $0.0863, c = $0.000549, at $0.81/h) |

Also: push your code to your fork and submit that link as the homework URL. Then write a short **learning-in-public** post (LinkedIn or X) with one image, the median time and the cost per asset, tagging DataTalksClub and Nebius. It earns extra points. Never post tokens or `.env`.

### My Homework 1 run: the shell commands I actually used (2026-12-08)

Everything runs in **local PowerShell** on my PC. The GPU work happens on the Nebius Endpoint, and my PC only sends the prompts and saves the images.

**One-time fix (only needed once per PC).** Python had been installed inside the Claude app's private folder, so my own PowerShell couldn't find it and printed `No Python at '"C:\Users\...\cpython-3.12.13...\python.exe'`. This installs it where PowerShell can see it. Ignore the warning about `python3.12.exe` it prints.

```powershell
uv python install 3.12.13
```

**1. Go to the code folder:**

```powershell
cd C:\Users\feife\zoomcamp\production-ai-agents-for-media-generation\01-consistent-media-generation-on-serverless-gpus\code
```

**2. In the console:** open the Sana template, check Preemptible, L40S Intel, `1 GPU - 8 CPUs - 32 GiB`, disk 500 GB (the default) and the cost estimate ($0.81/h total: compute $0.76 + storage $0.05). Generate the token, copy it, click **Create secret**, then **Create**. Note the Create time: the first log line, `Provisioning resources for the workload`, shows it in my local time.

**3. Run the script right away** (use the price from the cost estimate and the Create time):

```powershell
uv run python hw1_gpu_media_worker.py --price-per-hour 0.81 --created-at 00:45:03
```

- `Endpoint HTTPS URL:` paste the URL from the Endpoint page, then Enter.
- `Endpoint token:` paste the token once (it stays hidden), then Enter. Both are saved to git-ignored `code\.env`. Delete that file before using a new Endpoint.
- Press Enter **the moment the console shows RUNNING**.

**4. Stop the Endpoint** in the console as soon as the numbers are printed. A stopped Endpoint bills nothing; its disk is released.

**5. Results** are in `code\runs\hw1\`. That folder is git-ignored, so I copied the images and `metrics.json` to `code\hw1\results\` to commit them.

**PowerShell gotchas I hit:**
- `deactivate` leaves an activated virtual environment, the `(production-ai-agents-...)` prefix. It didn't fix the Python error; the install above did.
- To run a program from a quoted path, put `&` in front: `& 'C:\path\python.exe' script.py`. Without it you get `Unexpected token`.
- Never put the token in a command like `$env:TOKEN = "..."`, because PowerShell saves command history to disk.

**What went wrong with the timing, and the fix:** I pressed Enter about 170 s after the model was already ready (I was fixing Python), so the script measured startup = 554 s and load = 0.5 s. I corrected both from the Endpoint log:

| Phase | Log lines (local time) | Seconds |
|---|---|---|
| Startup | `Provisioning resources` 00:45:03 → `Starting workload container` 00:50:31 | 327.6 |
| Model load | `Starting workload container` → `Application startup complete` 00:51:27 | 56.0 |
| Idle (billed, left out of the projection) | → first request 00:54:17 | 169.8 |
| 10 images | 00:54:17 → 00:54:45 | ~28 |

Next time: start the script **before** RUNNING, so it measures the load itself, and check the log anyway.

### Sanity check of the scale you should expect
Example only, not your answer: startup 180 s + load 120 s, median 1.2 s, $0.75/h →
`F = 0.75/3600 × 300 = $0.0625`, `c = 0.75/3600 × 1.2 = $0.00025`, cost at N = 1000 ≈ **$0.0003 per image**. If your number is off by 100×, check your units (seconds vs hours).

---

## 5. Capstone proposal (also part of Module 1)

Template: [projects/proposal-template.md](../projects/proposal-template.md). One page covering the problem, your records (CSV/JSONL with an id), **two GPU media models**, and a budget estimate. Use your lesson 05 formula for the budget.

Requirements to keep in mind from day one: an agent with 2+ tools, an async GPU workload, assets in object storage, an eval suite, tracing, an SLO, a cost report, and a killed run that resumes. Final submission: Fri 15 Jan 2027.

Idea starter: your Homework 1 idea can grow into the capstone. For example, image + voice for a storybook generator or a product-ad agent.

---

## 6. Fast-track plan for the next 36 hours

| When | What | Time |
|---|---|---|
| **Sun 6 Dec** | Finish setup steps 1–3 and 6 (Nebius account and credits) | 30 min |
| | Watch and read lessons 01, 01b and 02 | 50 min |
| | Lesson 02 hands-on with the Sana Endpoint, then **run the homework script on the same Endpoint**, then Stop it | 45 min |
| **Mon 7 Dec** | Watch and read lessons 03, 04 and 05. Run `nb-measuring-costs.ipynb` locally | 70 min |
| | Find the API price, compute the breakeven, fill in the answer sheet, push the code, **submit before 23:59 UTC** | 45 min |
| | Learning-in-public post. Draft the capstone proposal | 30 min |
| Module 2 week | Start [Module 2](../02-multi-agent-media-workflows/README.md) (agents + GPU tools). Homework 2 is due Mon 14 Dec | |

---

## 7. Self-check answer key

1. Video generates many frames (81 frames for 5 s) with a much bigger model (~126 GB of weights), so it uses more GPU time and a longer load. ~77 s vs ~1 s per asset.
2. Image: Sana / Qwen-Image. Image edit: Qwen-Image-Edit-2511. Video: Wan2.1/2.2. Speech: Kokoro / Chatterbox. Music: ACE-Step.
3. Reproducibility, yes. Identity across scenes, no.
4. RUNNING = the container started. Ready = the model is downloaded and loaded, and `/v1/models` answers (before that you get 502).
5. Model and revision, server image, GPU and library versions, and every setting: prompt, seed, size, steps, guidance, negative prompt.
6. Stop keeps the Endpoint and its URL (compute stops billing). Delete removes it (you get a new URL and token next time).
7. Model weights, secrets/tokens, outputs (plus stray files like `.env` and caches).
8. A Job. It's batch work that nobody waits on, and the Job stops billing when it finishes. An Endpoint would bill while idle.
9. rate = 0.75/3600 = $0.000208/s. F = 0.000208 × 300 = $0.0625. c = 0.000208 × 1.5 = $0.0003125. At N = 1000: 0.0000625 + 0.0003125 ≈ **$0.000375**.

---

## My notes
- (write your observations, surprises and questions for office hours here)
