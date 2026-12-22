# Phase 5 acceptance results

Windows 11, 22 December 2026. The live suite used local Edge pages, the Qt overlay and a session-owned Notepad draft.

## Live outline and selection

The test compared the preview window's bounds, excluding its five logical pixels of padding, with the Search button's Windows UI Automation rectangle. Each value is the largest difference across the four edges in physical pixels. The test allows three pixels. The second layout moved and resized the Edge window, rearranged the controls and delayed the search results.

| Edge device scale | Standard layout | Moved layout | Visual selection |
| --- | ---: | ---: | --- |
| 100% | 0 px | 1 px | Harbor Inventory passed |
| 125% | 1 px | 1 px | Harbor Inventory passed |
| 150% | 1 px | 1 px | Harbor Inventory passed |

The standard layout used named controls without invoking OCR. The moved layout used unnamed canvas results. Scale changes applied to Edge only. Multi-monitor transitions and changes to Windows display scaling were outside this run.

## Voice and cancellation

- The default WASAPI duplex stream ran for 0.6 seconds with push-to-talk released and zero reported dropouts.
- Whisper Tiny decoded the recorded Find prompt. Jarvis displayed the transcript, selected Harbor Inventory (CAT-104) using OCR and queued a Windows speech reply in **2,764 ms**. This single measurement starts at submission of the complete recording with the model and catalog already loaded. It excludes speaking time, microphone capture and output device latency.
- Separate transfer and confirmation commands wrote Orchard Maintenance to the scratch draft. The readback matched. The Qt Stop button cancelled the task and silenced queued playback.

## Regression checks

- All 20 live executor tasks passed. Switching focus after resolving the editor blocked the attempted write and left both fields unchanged.
- All eight headless Edge tests passed. They cover invalidation on focus and document changes, delayed and relocated controls, ambiguous names, short viewports, all seven OCR titles, blank labels, and changes during recognition or immediately before dispatch.

These are local functional checks. The paired camera benchmark against Skydive remains unscored.
