# Phase 6 evaluation

**Experimental. No Skydive parity claim.** The evaluation PC runs Windows 11 Pro build 22621 on a four-core Intel Core i5-7500 with Intel HD Graphics 630 and 7.88 GiB of RAM. The local fixture browser was Edge 159.0.4402.72.

## Build

The frozen offline kit ID is `c6f40a3dc715582d01bc`. The SHA-256 digest of its manifest is `c6f40a3dc715582d01bc56d31dcb378962d6c1733ce2fff0d96d91fe1777a678`. The manifest covers 6,108 payload files plus the installer launcher and offline guide. It includes CPython 3.12.10, 36 pinned distributions, the application, fixtures and model files. The model origins and checksums are in the kit's `payload/models.json`. The kit stays on the evaluation PC outside Git.

## Inference with the software audio clock

The [thread comparison](phase6-threads.csv) ran two threads first, followed by three. Each worker handled one initial load and six distinct warm requests. All 14 returned the expected action and target. The software clock exercised in-memory echo processing and output at 10 ms intervals. Counts of missed deadlines are scheduling observations. No audio hardware participated.

| Qwen threads | First request including load | Warm median | Missed ticks during first request | Missed ticks during six warm requests |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 38,336 ms | 734 ms | 103 | 0 |
| 3 | 19,678 ms | 547 ms | 10 | 6 |

Keep two threads as the default until live audio is measured. The small sequential sample and OS file caching limit comparisons of first requests. Model startup and paging remain risks. A session now reuses up to eight exact read-only interpretations. Model timing excludes the controller's routing time. Worker overhead includes startup and pipe overhead.

## Interruption and workflow checks

- [100 simulated interruptions](phase6-takeover.csv) blocked every pending browser click. Fifty injected a stop condition and fifty changed the simulated foreground handle. There were no new selections. These trials cannot establish physical F12 p95.
- The six-workflow rehearsal used recorded commands and in-memory Windows speech. React, Find, Transfer and Redirect used the local Edge fixtures. The Notepad editor, desktop focus and confirmations were simulated. Redirect interrupted the initial search and selected only CAT-309.
- All 19 automated tests passed. They include stale task and worker rejection, newest-turn scheduling, read-only cache behavior, OCR and permission checks, installer lifecycle tests with small temporary payloads, and rejection of incomplete release evidence.

## Mixed run

An early attempt ran model benchmarking concurrently with browser work. The catalog lookup timed out and the model controller attempted to close a still-running process. The follow-up changed the shutdown path, bounded the query lookup and separated the inference comparison from the mixed workload. The failed attempt is excluded from the subsequent run.

## Outstanding release gates

The six fixtures require 180 warm and 30 cold pairs. Zero external camera pairs are scored. No warm median, warm p95, cold median or success-rate comparison has been established for any fixture. Each fixture must qualify separately.

Remaining evidence includes 100 live stop and focus trials with zero new inputs and physical F12 p95 at most 50 ms, 30 minutes of live mixed use with audio hardware, complete installation and lifecycle testing on a clean Windows account, disconnected operation of all six workflows with spoken replies and reviewed network traces, and a [redistribution review](../../release/NOTICES.md). Use the [release procedure](../../release/VALIDATION.md) and repeat the final suite on the same frozen build. Development measurements collected during implementation cannot satisfy those gates.
