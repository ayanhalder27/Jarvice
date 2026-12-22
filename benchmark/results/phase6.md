# Phase 6 evaluation

**Experimental. No Skydive parity claim.** The evaluation PC runs Windows 11 Pro build 22621 on a four-core Intel Core i5-7500 with Intel HD Graphics 630 and 7.88 GiB of RAM. The local fixture browser was Edge 159.0.4402.72.

## Build

The frozen offline kit ID is `113b8b78cf47f78090b0`. The SHA-256 digest of its manifest is `113b8b78cf47f78090b01e439598d47ba1134dc8e40e345f3de769ebd37d7855`. The manifest covers 6,108 payload files plus the installer launcher and offline guide. It includes CPython 3.12.10, 36 pinned distributions, the application, fixtures and model files. The model origins and checksums are in the kit's `payload/models.json`. The kit stays on the evaluation PC outside Git.

The earlier kit `c6f40a3dc715582d01bc` and its empty comparison session remain separate. No camera observations have been copied across builds.

## Inference with the software audio clock

The [thread comparison](phase6-threads.csv) ran two threads first, followed by three. Each worker handled one initial load and six distinct warm requests. All 14 returned the expected action and target. The software clock exercised in-memory echo processing and output at 10 ms intervals. Counts of missed deadlines are scheduling observations. No audio hardware participated.

| Qwen threads | First request including load | Warm median | Missed ticks during first request | Missed ticks during six warm requests |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 38,336 ms | 734 ms | 103 | 0 |
| 3 | 19,678 ms | 547 ms | 10 | 6 |

Keep two threads as the default until live audio is measured. The small sequential sample and OS file caching limit comparisons of first requests. Model startup and paging remain risks. A session now reuses up to eight exact read-only interpretations. Model timing excludes the controller's routing time. Worker overhead includes startup and pipe overhead.

## Interruption and workflow checks

- The final kit passed all 20 automated tests using its own embedded Python. Coverage includes the single pending turn, stale worker replies, the read-only intent cache, stop-only recognition retries, visual targeting and installer upgrade, rollback, tamper detection and uninstall with small temporary payloads.
- [100 simulated interruptions on the final kit](phase6-takeover-final.csv) blocked every pending browser click. Fifty injected a stop condition and fifty changed the simulated foreground handle. There were no new selections. These trials cannot establish physical F12 p95.
- The six-workflow rehearsal used recorded commands and in-memory Windows speech. React, Find, Transfer and Redirect used the local Edge fixtures. The Notepad editor, desktop focus and confirmations were simulated. Redirect interrupted the initial search and selected only CAT-309.
- The [first voice interruption replay](phase6-interruptions.csv) blocked stale playback and actions in 20/20 trials. The recognizer heard 19/20 stop requests correctly. One was heard as “It's cop.” For short, otherwise unrecognized interruptions, the revised recognizer tries a stop-specific vocabulary. Only a stop intent can replace the original result. The [repeat replay](phase6-interruptions-retest.csv) recognized 20/20 with a software PCM cutoff p95 of 209.81 ms. This is speech onset to silencing the simulated output, not physical hotkey latency. The error was intermittent, so the repeat does not establish a general accuracy improvement.
- The [frozen kit replay](phase6-interruptions-final.csv) recognized all 20 stops. The software cutoff p95 was 229.81 ms. No stale actions occurred and all stale replies were blocked. The second transcription takes place after cancellation, so it cannot speed up playback cutoff.

## Mixed run

An early attempt ran model benchmarking concurrently with browser work. The catalog lookup timed out and the model controller attempted to close a still-running process. The follow-up changed the shutdown path, bounded the query lookup and separated the inference comparison from the mixed workload. The failed attempt is excluded from the subsequent run.

The [30-minute development run](phase6-mixed.json) completed 181 verified catalog commands and 90 simulated stops with zero missed stops. It alternated layouts, delayed controls and OCR in headless Edge using Tiny and Windows speech. The [stage breakdown](phase6-stages.csv) is for that run. All times start after the recorded command is available. The playback rows include completed replies only.

| Stage | Median ms | p95 ms |
| --- | ---: | ---: |
| Turn queue | 0.009 | 0.025 |
| Recognition | 808.54 | 1,195.28 |
| Rule routing | 0.083 | 0.133 |
| Dispatch and verification | 764.18 | 1,092.25 |
| Windows voice rendering | 56.11 | 144.79 |
| Playback queue | 4.18 | 9.51 |
| Simulated playback | 2,480.32 | 2,639.24 |

Command submission to queued reply took 2,583.2 ms at p95. The first visual lookup accounted for the sole turn above five seconds. It took 7,552.8 ms overall, including 6,742.1 ms in dispatch and verification. The sampled controller peak was 317.3 MiB, excluding Edge and other processes. Available system memory fell to 194 MiB. System page input reached 7,887.1 pages per second at p95. These machine-wide counters include unrelated activity and package assembly.

The software clock missed 4,862 of 180,004 scheduled ticks (2.70%). Device dropouts were not measured. The run preceded the final speech retry, used a headless browser and did not exercise a live microphone or measure physical takeover.

## Outstanding release gates

The six fixtures require 180 warm and 30 cold pairs. Zero external camera pairs are scored. No warm median, warm p95, cold median or success-rate comparison has been established for any fixture. Each fixture must qualify separately.

Remaining evidence includes 100 live stop and focus trials with zero new inputs and physical F12 p95 at most 50 ms, 30 minutes of live mixed use with audio hardware, complete installation and lifecycle testing on a clean Windows account, disconnected operation of all six workflows with spoken replies and reviewed network traces, and a [redistribution review](../../release/NOTICES.md). Use the [release procedure](../../release/VALIDATION.md) and repeat the final suite on the same frozen build. Development measurements collected during implementation cannot satisfy those gates.
