# Jarvis

## Phase 6 performance and offline packaging

**Experimental Windows build.** The paired camera comparison has no scored trials. See the [Phase 6 measurements and release decision](benchmark/results/phase6.md) for the hardware, test scope and outstanding checks.

Use Tiny and the installed Windows voice on a memory-constrained PC. Hold F8 to talk. F12 cancels the current task. Press Ctrl+C in the console to exit and flush the optional local timing log.

```powershell
$py = '.benchmark-work/python/python.exe'
& $py -m voice --overlay --model tiny --windows-voice --profile
& $py -m voice.timing
```

Only the newest waiting turn is retained. A new turn invalidates the old task. Qwen replies must match both the task and request number. Eight recent read-only model interpretations can be reused in the same session. Jarvis still resolves controls and checks focus before acting. Writes, approvals and search ordinals always go through their normal checks.

Qwen defaults to two CPU threads. Use `--threads 3` to compare. `--profile` writes task and stage durations to `.benchmark-work/timings.sqlite3` on exit. `--endurance` also samples memory, paging, audio drops and listener status once per second. Installed copies keep these files in their separate state directory. Neither log stores command text, PCM or screen images.

### Repeat the local checks

Run the commands individually. They use local files, headless Edge and in-memory audio. Leave the other benchmarks closed when measuring performance.

```powershell
& $py -m unittest -v release.test_phase6 executor.test_catalog
& $py -m benchmark.rehearse
& $py -m benchmark.takeover --output .benchmark-work/stops-new.csv
& $py -m benchmark.profile
& $py -m voice.verify --output .benchmark-work/interruptions-new.csv
& $py -m benchmark.load --seconds 1800
& $py -m voice.timing .benchmark-work/mixed.sqlite3
```

The rehearsal uses a simulated Notepad editor and explicit test confirmations. The takeover check simulates focus changes and cancellation. A successful run of either does not certify live operation. The [release procedure](release/VALIDATION.md) covers physical F12, WASAPI and the paired trials.

### Build the offline kit

On the prepared Windows checkout, run `& $py -B -m release.build`. The kit appears under `.benchmark-work/offline`. The builder checks the embedded interpreter version, [runtime lock](release/runtime.lock), installed wheel records and model hashes without downloading dependencies. It omits saved settings, drafts, timings and local trial data. Keep the kit private pending [redistribution review](release/NOTICES.md).

Follow [offline installation and rollback](release/OFFLINE.md) with a fresh writable directory. Only install a trusted kit whose manifest digest matches the separately recorded release digest. Use a fresh paired session after any build change.

## Phase 5 screen awareness and optional voice overlay

Run the voice session with a transcript, a target outline and a separate Stop button. Hold F8 to speak, press F12 to stop the current task or use Ctrl+C in the terminal to exit.

```powershell
& '.benchmark-work/python/python.exe' -m voice --overlay
```

The panel displays recognized speech. Windows must support capture exclusion for the overlay to start. Omit `--overlay` for the console-only session.

The offline catalog uses browser controls first. For unnamed canvas results, Jarvis scrolls the label into view and reads a cropped image with local Tesseract. It checks the page and pixels during recognition and checks the canvas again at dispatch. A confirmed transfer reads the draft back from Notepad before reporting success. Run `python -m voice.setup` after installing the voice requirements to fetch the English OCR model along with the voice models.

### Repeat the Phase 5 checks

```powershell
& '.benchmark-work/python/python.exe' -m unittest -v executor.test_catalog
& '.benchmark-work/python/python.exe' -m voice.verify_visual
& '.benchmark-work/python/python.exe' -m executor --verify
```

The first suite uses headless Edge with simulated Windows focus. The other two take desktop focus and leave scratch windows open. Leave the mouse and keyboard idle during each live run. F12 cancels.

The visual suite briefly opens the default WASAPI stream with push-to-talk released. It tests the overlay against Windows UI Automation at three Edge scale factors without changing Windows display settings. It uses the recorded Find prompt, queues a Windows speech reply in memory, confirms a transfer to a scratch draft and activates Stop. See the [Phase 5 results](benchmark/results/phase5.md) for the observed timings and test limits.

## Phase 4 local reasoning

Start the voice session from PowerShell and hold **F8** to speak. Release it to submit a command. **F12** or physical input cancels active work, including local inference.

```powershell
& '.benchmark-work/python/python.exe' -m voice
```

Known commands and saved shortcuts run through rules. For flexible wording, Jarvis identifies approved targets and offers Qwen a matching action or a clarification. If multiple records match, Jarvis asks which one you meant. A new session clears the conversation, search results, remembered draft text and pending confirmations.

| Try saying | What happens |
| --- | --- |
| “Search for Harbor” followed by “Use the second one” | Jarvis checks the visible result order again and selects Harbor Schedule. |
| “Select Lantern” | Jarvis asks you to choose Lantern Checklist or Lantern Stock. |
| “Type Please remember to bring the blue folder to the meeting tomorrow” | Say “Confirm” to write to a blank draft. |
| “Make it shorter” | Hear a proposed edit. Say “Confirm” to replace the previously verified draft only if its contents still match. |
| “Clear my draft” | Say “Confirm” to clear the matching session text. |

Write approvals expire after 30 seconds or an intervening turn. Password fields pause automation. Page text is treated as data. The approved actions exclude external sending, file deletion and arbitrary shell commands.

The first flexible request loads Qwen3 1.7B Q4_K_M in a separate llama.cpp process. It uses two CPU threads, a 2,048-token context and non-thinking mode. The controller owns task IDs, validates commands with Pydantic and rechecks the target before dispatch. Shortening sends the verified draft to the local worker as text. Its output is always a proposal.

### Save a preference or shortcut

Explicit saves go to `.benchmark-work/jarvis.sqlite3`. Each command below saves one setting and exits. Start a new session and say “Shortcut morning report” to run the example.

```powershell
& '.benchmark-work/python/python.exe' -m voice --remember model tiny
& '.benchmark-work/python/python.exe' -m voice --remember voice kokoro
& '.benchmark-work/python/python.exe' -m voice --save-shortcut "morning report" "find Harbor Inventory"
```

Supported preferences are model `tiny` or `base` and voice `kokoro` or `windows`. Only known workflows that leave the draft untouched can be saved. Use the setup instructions below on a fresh checkout.

### Repeat the routing checks

```powershell
& '.benchmark-work/python/python.exe' -m reasoning.verify
```

The [30-case routing report](benchmark/results/reasoning.csv) compares exact actions and targets on text requests. Timing includes the worker's first model load. Verification also exercises invalid commands, ambiguity, password focus, saved settings, session isolation and a local rewrite. Use `--development` to rerun the separate development set.

## Phase 3 voice control

Run this command from the project root in PowerShell. This checkout has the dependencies and models in `.benchmark-work`.

```powershell
& '.benchmark-work/python/python.exe' -m voice
```

Wait for **Ready**, hold **F8** while speaking, then release it. Pressing F8 again interrupts the current reply or action and starts a fresh command. **F12**, physical mouse movement or another key stops the current work. Press F8 to resume. Use **Ctrl+C** in the console to exit. The global F8 shortcut is active only during the voice session.

| Say | Result |
| --- | --- |
| “Open Notepad” | Focus the session's scratch editor. |
| “Type the orange notebook contains three sample receipts” | Preview the transcription. Say “Confirm” in a new turn within 30 seconds to write once into the empty draft. |
| “Open Explorer” or “Select Harbor Notes in Explorer” | Show the synthetic documents or select a file. |
| “Find Harbor Inventory” | Search the local catalog and verify the selected ID. |
| “Change that to Lantern Checklist” | Recheck the catalog window, search again and verify the revised result. |
| “Copy Orchard Maintenance to Notepad” | Request confirmation, then verify the title in the catalog and the empty draft before writing. |
| “Click the target” | Arm the local reaction fixture and verify the target ID after clicking. |
| “Stop” | Cancel the turn and discard pending confirmation. |

Use a fresh session for another draft. Any intervening request or physical override invalidates confirmation. A draft stays open for inspection. The executor has no save, send, or delete command.

The default Windows WASAPI microphone and speaker stream runs at 16 kHz mono. In push-to-talk mode only speech captured while holding F8 goes to recognition. Audio stays in memory. Partial transcripts prepare candidate record names. Only a completed utterance can trigger an action. Append `--hands-free` for continuous Silero speech detection with WebRTC acoustic echo cancellation. Hands-free mode is experimental because speaker volume and room acoustics affect interruption detection.

The default recognizer is whisper.cpp Tiny English. Append `--model base` to switch. Kokoro runs locally via sherpa-onnx. Windows speech handles replies when Kokoro is missing, busy or takes more than 1.5 seconds. Use `--windows-voice` to select it directly.

### Set up another Windows PC

Use 64-bit Python 3.12, Edge and English Windows 11 with an installed English voice. These setup commands download the dependencies and checksum-verified models. The runtime uses local models.

```powershell
python -m pip install -r voice/requirements.txt
python -m voice.setup
python -m voice
```

### Repeat the speech checks

```powershell
& '.benchmark-work/python/python.exe' -m voice.compare
& '.benchmark-work/python/python.exe' -m voice.verify
```

The [recognition comparison](benchmark/results/voice-recognition.csv) uses one warm-up followed by seven recorded prompts per model with identical vocabulary hints. It scores the final action and exact argument and measures decoding plus parsing. The [interruption replay](benchmark/results/voice-interruptions.csv) mixes a synthesized “Stop” into 20 different points during a Kokoro reply with a 50 ms delayed echo at 15% amplitude. Each trial checks for extra voice turns, rejected stale playback, blocked executor dispatch and recognition of the interruption. The reported cutoff runs from the first stop sample above 1% full scale to the first cancelled output block. This software measurement excludes device buffering, room acoustics and external camera timing.

## Phase 2 Windows executor

Run an approved JSON workflow or the 20 live acceptance tasks from the project root. This checkout has a portable Python environment with the executor dependencies installed.

```powershell
& '.benchmark-work/python/python.exe' -m executor --run executor/find.json
& '.benchmark-work/python/python.exe' -m executor --verify
```

On another PC, use Python 3.12 with `python -m pip install -r executor/requirements.txt`, then run `python -m executor --verify`. The live checks use Windows 11, English Notepad with the **Text editor** accessibility label, Explorer, and installed Microsoft Edge.

The executor takes foreground focus. **Press F12 or provide physical mouse or keyboard input to stop.** Input cancels the remaining steps. Start a new run to resume. The executor uses Windows UI Automation and targeted browser controls, so it holds no keyboard keys. Each run creates its own draft and documents under `.benchmark-work/Jarvis-*`. Notepad and Explorer stay open for inspection. The offline Edge context closes at exit.

Each JSON step specifies an action, an application, and an optional label or text value. Open each application once and use `focus` before returning to it. See [the catalog example](executor/find.json) and [the live tasks](executor/checks.py).

| Application | Approved actions after opening |
| --- | --- |
| `notepad` | Find `Text editor`, type a single printable line into the empty draft, or wait for exact text. |
| `explorer` | Find a dummy document by filename stem, invoke it to select it, or wait for its selection. |
| `catalog` | Type a supported query, find or invoke Search or a record, scroll a result into view, or wait for the selected record ID by title. |

The live suite verifies 20 tasks and separately switches focus from the resolved Notepad editor to Edge before a write. Both text fields must remain unchanged. A missing control gets one retry. A failed or uncertain write stops the run.

## Phase 1 benchmark

Phase 1 contains an offline Windows benchmark, fixed synthetic fixtures and audio prompts, and a camera-scored reporting harness. The five-run browser replay is recorded in the [baseline report](benchmark/results/phase1.md).

## Start a benchmark session

Use Windows and Python 3.10 or newer. The harness uses the Python standard library.

A prepared checkout can already contain `benchmark-runs/reference`. If that session exists, start with `serve`. If portable Python was set up in this workspace, use `& '.benchmark-work/python/python.exe'` in place of `python`.

```powershell
python -m benchmark init benchmark-runs/reference
python -m benchmark serve --session benchmark-runs/reference
```

In a second PowerShell window, show the setup and expected result for a specific trial.

```powershell
python -m benchmark show benchmark-runs/reference react-warm-01-skydive
```

The session contains 30 warm pairs and five cold pairs per fixture. Follow `schedule.csv` in row order. For a paired comparison, alternate Skydive Default and Jarvis using the paired seed, recording, and starting state. Record available Skydive trials now and use the same session for Jarvis when it is ready. Use a separate session if the app versions, power, or other fixed conditions change. Warm trials follow an unscored warm-up. For every cold trial, restart the agent, reset the applications required by the fixture, and record the exact cold-start procedure in `starting_windows`. Keep cold results separate.

Complete `settings.json` before recording. Include the hardware, OS, browser and Notepad versions, native display settings, cursor speed, playback setup, starting windows, power settings, external constant-60-fps camera, and network conditions. Enter each agent's build ID before its first capture. Use Skydive's normal service connection and keep Jarvis offline. The local fixture server listens on loopback. Point the external camera at the display and capture audio with the video.

## Run and record a trial

1. Follow the starting state, timeout, and reset procedure from `show`. Play the included WAV through the same audio setup for both agents. The seven fixed recordings are synthetic speech generated locally with Microsoft David Desktop at 16 kHz, 16-bit mono. Browser pages expose a **Save fixture events** button for supplementary monotonic event evidence.
2. Start a resource capture in PowerShell. After it starts, restore the fixture's starting focus before the timed event. Use one optional `--pid` per agent or browser process you want to track. Start the camera recording before the timed event.
3. For React, load the scheduled URL, center the cursor and play the prompt during the roughly 13-second arming interval. Measure from the frame where the target first appears. For all other fixtures, start at the first spoken word. During Redirect, play the correction when **Searching…** first appears for the initial query. Keep the original speech onset as time zero and verify that the revised record is the only selection.
4. Verify the expected final state. Capture a visible Notepad caret for Launch and the full editor content for Dictate and Transfer. End the resource capture in PowerShell. Annotate the same video for all timing endpoints.

```powershell
python -m benchmark capture benchmark-runs/reference react-warm-01-skydive
python -m benchmark report benchmark-runs/reference
```

`captures.csv` records trial and build IDs, prompt and settings hashes, monotonic sample boundaries, system CPU utilization across the sample window, and peak sampled working sets. The harness samples its own working set and the sum for explicitly tracked PIDs every 250 ms. The total may include shared pages. Check sample counts if a process exits. Camera frames provide the scored elapsed times.

The working files in `scratch` are disposable copies. The catalog and reaction fixtures also have a reserved `layout=validation` URL parameter with separate labels or positions. Keep that layout out of the reference and development trials.

### Annotate each camera recording

Fill one row of `annotations.csv` per capture. Keep the header and use zero-based or one-based frame numbers consistently within each recording. Use a standard CSV editor so notes and exact text with commas are quoted.

| Columns | How to record |
| --- | --- |
| `trial_id`, `recording` | Copy the scheduled ID and enter the audit video filename or ID. |
| `outcome`, `observed_result`, `wrong_actions` | Enter `success`, `wrong`, or `timeout`, the verified result, and the number of wrong actions, including recovered ones. Use the exact expected text or ID from `show`. For React, read the target ID from the final status or fixture event export. |
| `prior_selection` | For Redirect, enter `yes` if any record other than the revised target was selected, or `no` otherwise. |
| `start_frame`, `first_action_frame`, `completion_frame` | Start is target onset for React and first speech onset for the other fixtures. Use the first correct visible change for first action. Use the frame where the final result is achieved and verifiable for completion. Leave first action blank for React. Unreached endpoints may be blank for failures. |
| `spoken_confirmation_frame` | Optional. Record the start of the spoken confirmation if captured. |
| `stop_frame`, `cancel_frame` | Optional. Record the hotkey or physical override and the observed cancellation. |
| `interruption_frame`, `silence_frame` | Optional. Record interruption speech onset and the moment playback stops. |
| `notes` | Record retries, verification details or the reason for a failure. |

The report writes `baseline.md` and `results.csv` inside the session. The comparison uses per-fixture warm medians and nearest-rank p95, plus cold medians and success counts. A failure is assigned the full fixture timeout. Incomplete comparisons remain unverified. If a required statistic is within one video frame of the reference, repeat the comparison in a fresh session.

### Reproduce the five-run fixture check

With the fixture server running, use Node.js, locally installed Edge, and `playwright-core`. The replay opens a fresh browser context each time and uses the same seed and viewport. It also exercises catalog selection and replacement of a pending search.

```powershell
npm install --prefix .benchmark-work playwright-core@1.55.0
$env:NODE_PATH = (Resolve-Path '.benchmark-work/node_modules').Path
node benchmark/replay.cjs http://127.0.0.1:8765/ benchmark-runs/reference/react-replay.csv
python -m benchmark report benchmark-runs/reference --replay benchmark-runs/reference/react-replay.csv
```

The replay exercises the fixture itself. Its browser timings are excluded from the Skydive and Jarvis camera comparison.
