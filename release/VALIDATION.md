# Validating one Jarvis build

Start in the repository root. Select the frozen kit by its manifest ID. Replace the example paths with the chosen directory names. Keep the operator log, videos and machine-specific trial files outside Git.

```powershell
$py = '.benchmark-work/python/python.exe'
$kit = '.benchmark-work/offline/Jarvis-<build>'
$session = 'benchmark-runs/phase6-<build>'
& $py -m release.audit $kit $session --prepare
$build = (Get-Content "$session/settings.json" -Raw | ConvertFrom-Json).agent_builds.jarvis
```

Use `--prepare` once per new session. It creates an empty 420-row schedule with the kit ID, an unverified paired report and a decision. Use a new directory for a different build or hardware configuration. The audit rehashes the kit and checks the fixture files, prompt digests, build IDs, capture settings and schedule.

## Clean-account checks

1. Use a clean local Windows account with the physical network disconnected. Record the account setup, Windows and app versions, hardware and display settings. Verify the manifest against a trusted copy. Follow [OFFLINE.md](OFFLINE.md) and test the prior build, upgrade to the candidate, roll back and restore the candidate. Check a saved preference and a disposable draft after each switch. Test uninstall after all other checks.
2. Inspect connection attempts by the app, Python worker, Edge and Playwright driver with OS tracing. A disconnected connection alone cannot establish the absence of call attempts. Keep the trace and identify the source of any traffic. Check the licenses and notices in [NOTICES.md](NOTICES.md) before any distribution.
3. Run all six workflows with the actual microphone, editor, browser and speakers. Verify the final states and listen to the spoken replies. Test a correction before the initial search completes and confirm that the original record was never selected. Keep write confirmations enabled.
4. Test both inference settings with the default WASAPI devices active. Then measure live cancellation. The following commands use the installed runtime. Run them on the test account only. Leave other desktop automation off.

```powershell
$target = 'G:\JarvisLocal'
$env:JARVIS_STATE = "$target\state"
$runtime = "$target\versions\$build\payload\.benchmark-work\python\python.exe"
& $runtime -B -m benchmark.profile --device --output "$session/device.csv"
& $runtime -B -m benchmark.takeover --live --build $build --output "$session/takeover.csv"
& "$target\Jarvis.cmd" --overlay --model tiny --windows-voice --endurance
```

For takeover, press F12 on each stop prompt and F8 to resume. The harness alternates 50 physical hotkey trials with 50 controlled changes of foreground window before dispatch. It checks selection history and measures the interval from the Windows keyboard event timestamp to invalidation using the system tick clock. Keep its tick granularity in mind near 50 ms. The audit rejects simulated rows, new selections, missed stops or a hotkey p95 above 50 ms.

For endurance, open the catalog and keep it open throughout at least 30 minutes of mixed interaction. Include speech, model requests, native actions, corrections, interruptions and delayed controls. The state directory has per-second resource samples and a timing database. The controller working set excludes Edge and the worker. Record their peak memory separately with the system counters. Page input is system-wide. Review the full log for crashes, missing stops, audio dropouts and repeated unexplained stalls. Record the stall definition before testing and separate fixture delays from stalls.

## Paired camera comparison

Reconnect Skydive to its normal service. Jarvis uses its local copy of the fixtures and local inference. Record the exact settings and both build IDs before capture. Follow the [benchmark protocol](../README.md#start-a-benchmark-session) and schedule, alternating agents. Use the same seed, starting state and WAV recording for both agents. For a Jarvis trial, use the exact scheduled ID, for example

```powershell
& "$target\Jarvis.cmd" --trial find-warm-01-jarvis --model tiny --windows-voice
```

The helper prepares the session-owned windows, local URLs and seed. Warm trials run an unscored recognizer warm-up. Cold trials skip it. Finish the prescribed app reset and verify focus before timing. Use F8 during playback. React arms automatically. Play Redirect's correction when Searching first appears. For Dictate and Transfer record the confirmation procedure and include the confirmation in elapsed time. If matching the same starting conditions or input procedure is impossible, leave the comparison unverified.

Record 30 warm pairs and five cold pairs for each of six fixtures with a constant 60 fps external camera. Annotate the first useful action, verified completion, spoken confirmation, failures and wrong actions. Review every missed target. Do not reuse old scores after a fix. The report compares each warm median and rank-29 p95, cold medians and success counts separately. Close timings within one frame require a repeat.

## Decision

Copy [operator.example.json](operator.example.json) into the session as `operator.json` and fill it from the reviewed logs. A true workflow entry requires both a verified result and a spoken reply while disconnected. The operator signs off on the trace and rights review. The audit validates the recorded values and does not inspect the underlying videos or license terms.

```powershell
& $py -m release.audit $kit $session
```

Read `decision.md`, `paired.md` and `results.csv` together. Exit 2 means experimental. Exit 1 means the inputs could not be validated and any earlier decision must be discarded. Exit 0 means ready for human release review. No command publishes or uploads the kit.
