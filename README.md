

https://github.com/user-attachments/assets/cb012858-5467-4b89-9ad5-02f25520b74f


<!-- Paste the demo video URL on its own line here, above the title. -->

# Control your Mac by voice

Say **“Click seven”** and the agent clicks 7 in Calculator. Change your mind halfway through and say **“Click seven… wait, click eight”** and it should click only 8.

I built two versions to answer one question. **Can a voice agent respond in under a second without changing the AI model?**

On the same Mac, the median time from the end of speech to sending a click fell from **2.35 seconds to 0.99 seconds**. That’s a **58% reduction**. The faster version still took over a second on 12 of 25 individual actions.

## What changed?

**Agent A waits.** Once you finish speaking, it takes a screenshot, asks Gemini what to do and sends the click.

**Agent B starts early.** While you speak, it reads the buttons in the active window and can ask Gemini for a draft action. It keeps the latest screen image available if the button list isn’t enough.

**It waits to click.** If you correct yourself, B cancels the draft and plans again. Just before clicking, it checks that the same button is still there and nothing covers it.

Both versions use Deepgram Flux EU for speech, Gemini 3.1 Flash-Lite with minimal thinking for decisions, and Swift for Mac input.

## Results

<!-- results -->
| Same model | P50 | P95 | Correct under 1 s | Tasks passed | Wrong clicks |
|---|---:|---:|---:|---:|---:|
| A · Sequential | 2,354 ms | 2,926 ms | 0/25 (0%) | 20/25 | 5 |
| B · Concurrent | 989 ms | 1,662 ms | 8/25 (32%) | 25/25 | 0 |
<!-- end -->

The biggest difference was the correction. Both versions heard the same words. In five replays, A clicked [7 every time](results/day5/full/s5-1-A-1.jpg). B clicked [8 every time](results/day5/full/s5-1-B-1.jpg). B also tells Gemini which draft the speaker withdrew, so the prompt and timing both changed.

![Time from the last spoken sound to sending the click, in milliseconds](results/day5/latency_chart.png)

**Why 8 fast tasks but 13 fast actions?** Some tasks required two clicks, and both had to beat one second. Five other tasks required refusing a click because the window moved. Both agents safely refused all five.

[Results by scenario](results/day5/summary.csv) · [Every task](results/day5/tasks.csv) · [Individual actions](results/day5/steps.csv)

## Try it on your Mac

Use Python 3.13, Apple’s command line tools, and API keys for Gemini and Deepgram. In **System Settings → Privacy & Security**, allow microphone access, screen recording and accessibility for the terminal or helper when prompted.

Run these commands in zsh from the project folder.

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

Open Calculator and keep it in front. These commands control your real Mac. Use a non-sensitive window because Deepgram receives audio and Gemini receives button labels or screenshots.

```bash
open -a Calculator && sleep 1
python agent_b.py --app com.apple.calculator --turns 1
```

When you see the listening prompt, say **“Click eight.”** In a [live microphone test](results/day5/live_mic.log), [Calculator showed 8](results/day5/live_mic.jpg) and the program exited cleanly. That turn took **1.09 seconds** from the estimated end of speech.

To try the baseline, replace `agent_b.py` with `agent_a.py`. To use the same recorded command on both, replace `--turns 1` with `--replay results/diagnosis/08.pcm`.

## Where it can fail

- A correction can require a second Gemini request. In separate [typing and correction tests](results/day4/redo/agent_b.jsonl), B took 1.25 and 1.79 seconds.
- A button can be visible in a screenshot but impossible to verify through macOS. B then refuses the click with `identity_unavailable`.
- Sending a click doesn’t prove the app responded. If the result is unclear, B won’t click again automatically.
- During [two idle tests](results/day5/idle.csv), each agent made zero Gemini generation calls but still sent 120 seconds of audio to Deepgram. B’s screen capture helper used about 9–13% CPU.

<details>
<summary>How I measured speed and accuracy</summary>

I replayed three synthetic voice recordings in Calculator. Each agent got five tries at each task. The tests covered a single click, two clicks in sequence, a click beside a playing video, a moving window and a spoken correction. The live microphone check was separate.

The clock starts at the last spoken sound and stops when macOS receives the input. It excludes startup and screen redraw. P50 is the median. P95 is the time by which at least 95% of actions were sent. Wrong clicks count in the timing. Refused clicks have no dispatch time.

I checked the displayed number after each step. The video played beside Calculator, outside the captured window. These results describe a small test on one app. They don’t establish the same speed or accuracy in other apps.

A made 30 Gemini requests. B started 35, including five cancelled requests with unknown token usage. The test doesn’t establish a cost saving. The idle results use fresh A runs and earlier B runs with unchanged code.

[Raw runs](results/day5/full/) · [Test log](results/day5/full.log) · [Independent checks](results/day5/audit.py)

</details>

<details>
<summary>Rebuild the results or repeat the benchmark</summary>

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

</details>
