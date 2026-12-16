# Homework 3 answers: Factory Scale Challenge

Run `hw3-run1-ea96b2f59450`, 16 Dec 2026, Nebius eu-north1, Spot H100 (`gpu-h100-sxm`, `1gpu-16vcpu-200gb`).

| Question | Answer |
|---|---|
| Q1. Minutes from the first Job submission to the end of the run | **34.2** |
| Q2. Most Spot Jobs running at the same time | **2** |
| Q3. Estimated cost, including recovery and reviews (USD) | **0.4997** |
| Q4. Previously saved pictures the replacement Job drew again | **0** |

**Idea:** each child's wish as an anime RPG treasure item, with rarity by age ([`hw3_orders.py`](../hw3_orders.py), [`orders.csv`](orders.csv)).

**Run:** 200 orders in 4 groups of 50, 2 Spot Jobs at a time. Group 1 was interrupted after 5 saved pictures; a replacement drew only the other 45.

| Group | Job | State | Minutes |
|---|---|---|---|
| group-1 | `aijob-e00e8pkh4dzvprnkex` | CANCELLED after 5 pictures | 8.17 |
| group-2 | `aijob-e00qwj0ts378dw3n47` | COMPLETED | 7.10 |
| group-1-resume | `aijob-e00x9phzsqrq761125` | COMPLETED (45 pictures) | 7.07 |
| group-3 | `aijob-e00sbembsd7gcd13z7` | COMPLETED | 7.09 |
| group-4 | `aijob-e00vtk845py91cyvv8` | COMPLETED | 7.14 |

**How the answers were measured:**
- **Q1:** from the first submission (05:55:13 UTC) to the last review (06:29:28 UTC). This includes about 10 minutes of fixing the judge between the two waves.
- **Q3:** 0.6096 GPU-hours × $0.79 Spot rate (read 15 Dec 2026) = $0.4816, plus $0.0182 of Gemma 3 27B reviews. On-demand at $4.50 would have cost $2.74 for the same hours. Disk and storage are not included.
- **Q4:** the replacement's own timing file lists exactly k06–k50. None of k01–k05 were drawn again, and their SHA-256 fingerprints didn't change.

**Judge:** 79 of 200 pictures accepted (39.5%), against a minimum of 30%.

**Files:** [`summary.json`](summary.json) (homework template plus details) · [notebook with outputs](../hw3-factory-scale.ipynb) · [controller](../hw3_run.py)
