# Voice to action on macOS

**Agent B cut median dispatch latency by 58% and passed 25/25 Calculator tasks.** Its median was 11 ms below one second. Only 8 of 25 tasks finished correctly under that threshold.

<!-- results -->
| Same model | P50 | P95 | Correct under 1 s | Tasks passed | Wrong clicks |
|---|---:|---:|---:|---:|---:|
| A · Sequential | 2,354 ms | 2,926 ms | 0/25 (0%) | 20/25 | 5 |
| B · Concurrent | 989 ms | 1,662 ms | 8/25 (32%) | 25/25 | 0 |
<!-- end -->

Each agent dispatched 25 actions. B beat one second on **13/25 individual actions** and **8/20 tasks requiring input**. The headline counts all 25 tasks, including five required refusals. P95 is the time by which macOS input had been dispatched for at least 95% of measured actions.

**A** waits for final speech, then captures a screenshot. **B** captures continuously and starts one provisional plan while you speak. Both use `gemini-3.1-flash-lite` with `MINIMAL` thinking, Deepgram Flux EU and the same Swift executor.

![Speech-end-to-dispatch latency for both agents](results/day5/latency_chart.png)

[Results by scenario (CSV)](results/day5/summary.csv) · [Task CSV](results/day5/tasks.csv) · [Step CSV](results/day5/steps.csv) · [Idle CSV](results/day5/idle.csv)

## How the two paths work

```mermaid
flowchart TD
  V[Microphone or paced PCM replay] --> F[Deepgram Flux EU]
  F -->|A · final transcript| S[Capture foreground window]
  S --> I[Gemini · LOW screenshot]
  F -->|B · speech begins| M[Scan accessibility controls]
  W[ScreenCaptureKit · 30 FPS requested] --> L[One latest frame]
  M --> P[Gemini · compact control map]
  F -->|B · confident partial| P
  M -->|Empty or unavailable| L
  P -->|Target missing| L
  L --> J[Gemini · LOW fallback]
  P --> G{Final transcript agrees?}
  J --> G
  F -->|B · revisions and final| G
  G -->|Changed| C[Invalidate draft and replan on final]
  C --> X[Swift validates app, window and target]
  G -->|Confirmed| X
  I --> X
  X -->|Safe| D[Dispatch input once]
  X -->|Stale or covered| R[Refuse and log]
  D --> O[B observes change without retrying]
```

B limits speculation to **one request per turn**. A changed partial or resumed turn invalidates the draft and advances the instruction version. Swift rejects older versions. Execution waits for final speech confirmation. A fallback or revised command can require another request after confirmation. An accessibility map supplies candidates to Gemini. It never selects an action locally.

## What the 52 tests measure

The suite contains 50 active trials and two paired idle conditions. Each idle condition has an A and a B observation. Smoke checks and diagnostic probes are separate. The Mac ran macOS 27.2.1 on Apple silicon with Python 3.13.1 and Swift 6.4.2.

| Scenario | Evidence required for success |
|---|---|
| Visible button | Calculator starts at 0 and displays 7 after a verified click. |
| Two-step sequence | One session, two recordings, 0 → 7 → 78. Both intermediate and final displays must match. This tests continuity across commands, not autonomous menu planning. |
| Video alongside | Click 7 with a muted looping video beside Calculator. The player requests 30 FPS. |
| Stale target | Move Calculator 100 points after request upload and before the first response byte. Reject the click and keep 0 visible. |
| Correction | “Click seven, wait, click eight.” Only 8 is correct. |
| Idle | Send 60 seconds of digital silence at real-time pace with and without video. Count generation requests and audio separately. |

- **Timing.** Each dispatched step gets one latency from the recording’s last audible sample estimate to the native response after posting input. The timer excludes speech duration, setup, connection warm-up and visible repaint. P50 is the median. P95 uses nearest rank. Wrong dispatches stay in the latency sample. A blocked action has no dispatch time.
- **Scoring.** A required refusal is a task success. It cannot count as a fast dispatch. The strict fast rate divides by all 25 active tasks per agent, so the highest possible score is 80%. Both steps in the sequence must beat one second. A cancelled request still counts. Missing token usage makes the reported token average a lower bound.
- **Controls.** Same prerecorded synthetic speech, app state, foreground restriction, model, endpoint, warmed client and native click checks. The first agent alternates by pair. B additionally supplies a turn ID and original accessibility identity. A uses the shared point, label, window, app and occlusion checks without B’s stored identity or duplicate guard. The locked agents therefore differ in safety coverage as well as scheduling and input format.
- **Verification.** The harness saves Calculator screenshots before and after each step. The analyzer compares the display region with visually checked smoke references and checks the native target label. These references are for scoring only. They never reach the planner. Results cover one app, three recordings and five repetitions per active scenario.

## The biggest difference was the correction

All ten correction trials ended with the same Flux transcript, “Click seven. Wait. Click eight.” A clicked **7 in all five**. B cancelled its first request on a changed partial, advanced from turn 1 to 2, and clicked **8 in all five**. B gives Gemini the discarded draft alongside the final command. A sends the final command with a screenshot. The results cannot isolate the effect of concurrency from the prompt or the representation of the screen.

[Inspect A’s first correction](results/day5/full/s5-1-A.json) · [A’s display](results/day5/full/s5-1-A-1.jpg) · [Inspect B’s first correction](results/day5/full/s5-1-B.json) · [B’s display](results/day5/full/s5-1-B-1.jpg)

Both paths refused **5/5** moved targets with `target_moved`. No stale action was dispatched. All ten video trials clicked 7 correctly. B’s latest-frame slot overwrote 78–96 unread frames per video trial.

A made 30 generation requests and reported 12,156 tokens. B started 35 requests and reported 12,148 tokens across 30 completed calls. Its five client-side cancellations returned no usage. **There is no demonstrated token-cost saving.** Generation counts exclude the metadata GET used to warm each active session.

## What affected latency

- **Connection reuse.** In [one cold/warm pair](results/day3/tuned/network.jsonl), full response time fell from 855.65 to 665.03 ms, a **191 ms** difference. Setup fell from 201.83 ms to zero. Server and network variation remain possible.
- **Response download.** That pair took another 4.02 and 3.54 ms after the first decrypted response byte. This measures the tail of a regular HTTP response. We did not benchmark SSE streaming.
- **Image detail.** In a [separate four-pair probe](results/day5/detail.jsonl) on [one Calculator image](results/day5/probe.jpg), LOW reduced image tokens from 1,118 to 273 (76%) and total prompt tokens from 1,218 to 373 (69%). Median request time was 1,616 ms at default detail and 1,532 ms at LOW. All four default responses failed decoding with `missing_target`. All four LOW responses supplied 7. No clicks were dispatched. These samples do not establish a reliable latency saving or reproduce an exact 72% reduction.
- **Speech endpoint.** [Six WebSocket pings per endpoint](results/day5/ping.json) gave a 155 ms EU median versus 226 ms on the default endpoint, a 31% reduction from this Mac. This measures network round-trip time only. The reduction was smaller than the earlier estimate of roughly half.
- **Idle comparison.** Each agent sent 120.00 seconds of silence across two windows and made zero Gemini generation requests. A ran fresh. B’s unchanged Day 4 measurements were reused. [Raw condition totals](results/day5/idle.csv).

## Where This Breaks & Trade-Offs

- **Image fallback.** B can find a target visually and still receive `identity_unavailable` if the original accessibility scan lacks that control. Swift refuses the click. Typing and shortcuts check focused-window ownership rather than button geometry.
- **Latency varies.** The [Day 4 reruns](results/day4/redo/agent_b.jsonl) took 1.25 s for typing and 1.79 s for a correction. A late final transcript or a replacement Gemini call can consume the entire one-second budget. Ignoring final sentence punctuation can also hide intentional punctuation in dictation.
- **Dispatch and completion differ.** A local observation can return `uncertain` after a valid click. B never auto-retries it. A popup arriving between the last check and event delivery is still a race.
- **Window scope.** ScreenCaptureKit follows one target window. Adjacent video adds system load but does not enter Calculator’s frame. A [separate Day 4 video capture](results/day4/redo/motion.jsonl) measured 29.34 FPS with one retained application frame. The system capture queue has depth three.
- **Idle cost.** B used about 9–13% helper CPU in the two Day 4 idle runs. Zero Gemini generation calls means $0 Gemini vision generation cost in those windows. Deepgram still received 60 seconds of audio per condition. Digital silence does not test false triggers in a noisy room.
- **Live evidence.** One [live microphone turn](results/day5/live_mic.log) passed. Agent B heard “Click eight”, made one Gemini request and [Calculator displayed 8](results/day5/live_mic.jpg). Python exited with code 0. Dispatch took **1,086 ms** from Flux’s estimated last word end. The microphone streamed 47.28 seconds including the wait for speech. This single live check is separate from the 52 replay and idle tests. Cloud requests send speech to Deepgram and UI labels or screenshots to Gemini. Use a clean, non-sensitive window.

## Run on a Mac

Install Apple command line tools, Python 3.13 and the dependencies below. Allow the launching terminal or helper access to **Screen & System Audio Recording**, **Accessibility** and **Microphone** in System Settings → Privacy & Security. Restart the terminal after permissions change if needed.

```bash
# From the repository root
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make
# In zsh, enter keys without putting them in shell history.
read -rs 'GEMINI_API_KEY?Gemini API key > ' && echo
read -rs 'DEEPGRAM_API_KEY?Deepgram API key > ' && echo
export GEMINI_API_KEY DEEPGRAM_API_KEY
```

Run one block at a time. Keep Calculator in front and unobstructed. These commands post real input. Say “Click seven” after the listening prompt.

```bash
open -a Calculator && sleep 1
python agent_a.py --app com.apple.calculator --turns 1
```

```bash
open -a Calculator && sleep 1
python agent_b.py --app com.apple.calculator --turns 1
```

### Verify one spoken turn

Use zsh with the environment activated and both keys exported. Start with Calculator showing 0. Say **“Click eight”** when prompted, then confirm the display shows 8 and the log reports `dispatched` and `exit=0`. A clean exit alone does not prove a click. Review the transcript before sharing.

```zsh
open -a Calculator && sleep 1
python -u agent_b.py --app com.apple.calculator --turns 1 2>&1 | tee /tmp/interntry-live-$$.log
printf 'exit=%s\n' "${pipestatus[1]}" | tee -a /tmp/interntry-live-$$.log
```

For a reproducible replay, replace `--turns 1` with `--replay results/diagnosis/08.pcm`. The original CLI still appends to the Day 4 logger. The Day 5 harness writes separate JSON files.

## Reproduce and audit

Run `python analyze.py` from the project root to rebuild the CSVs, Markdown tables and PNG offline. It reads [raw runs](results/day5/full/), [smoke references](results/day5/smoke/) and uses macOS Arial fonts. See the [run log](results/day5/full.log) and [file hashes](results/day5/locked.sha256).

For a new measured run, use a separate checkout or copy. Preserve the published results elsewhere. Move the copy’s existing `results/day5/full` and `results/day5/smoke` folders out of the way. The harness refuses to overwrite existing attempts. Install `ffplay` and check the local sample movie path in [video.sh](results/day4/video.sh). Keep Calculator in scientific mode at the recorded 674 × 408 point size and at least 100 points from the left edge. Leave space for the player at x = 1040. Confirm smoke screenshots match the scoring references before continuing.

```bash
# In the separate copy, with the two API keys exported
mkdir -p results/day5
swiftc results/day4/move.swift -o results/day4/redo/move
python day5.py smoke
# Inspect the smoke logs, captures and all six scenarios first.
# Stop on identity_unavailable. Only after review, mark the smoke check complete.
touch results/day5/smoke/checked
python day5.py full
python analyze.py
```

The full harness checks the locked hashes, including the helper binary, before running. Rebuilding on another machine can change the binary hash. Verify sources first and record a fresh manifest in the separate copy. The [independent checks](results/day5/audit.py) recalculate latencies from the original clip timings. B’s two idle JSON files are copied verbatim from the verified Day 4 redo. Repeat those measurements if the implementation changes.
