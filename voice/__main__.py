"""Run offline voice control with local English speech models."""

import argparse

from .session import Session
from .audio import Audio
from reasoning.router import fixed, normalize
from reasoning.store import load, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["tiny", "base"])
    parser.add_argument("--overlay", action="store_true", help="Show transcript, targets and Stop")
    parser.add_argument("--profile", action="store_true", help="Save local stage timings at exit")
    parser.add_argument("--endurance", action="store_true", help="Record local resource and audio counters")
    parser.add_argument("--threads", type=int, choices=(2, 3), default=2, help="Qwen CPU threads")
    parser.add_argument("--trial", help="Prepare a scheduled Jarvis fixture from schedule.csv")
    parser.add_argument("--windows-voice", action="store_true", help="Use installed Windows speech")
    parser.add_argument("--hands-free", action="store_true", help="Use speech detection with echo cancellation")
    settings = parser.add_mutually_exclusive_group()
    settings.add_argument("--remember", nargs=2, metavar=("SETTING", "VALUE"),
                          help="Save model tiny/base or voice kokoro/windows, then exit")
    settings.add_argument("--save-shortcut", nargs=2, metavar=("NAME", "COMMAND"),
                          help="Save a known non-writing command for 'shortcut NAME', then exit")
    args = parser.parse_args()
    trial = None
    try:
        if args.trial:
            from .trials import scheduled
            trial = scheduled(args.trial)
        if args.remember:
            save(*args.remember)
            return
        if args.save_shortcut:
            name, text = args.save_shortcut
            workflow = fixed(text)
            if workflow is None:
                parser.error("Choose a known command, such as 'find Harbor Inventory'")
            save("shortcut " + normalize(name), workflow)
            return
        preferences, shortcuts = load()
    except ValueError as error:
        parser.error(str(error))
    print("Loading offline speech models…", flush=True)
    size = args.model or preferences.get("model", "tiny")
    windows_voice = args.windows_voice or preferences.get("voice") == "windows"
    audio = Audio(args.hands_free)
    audio.timings.enabled = args.profile or args.endurance

    def start(overlay=None):
        Session(audio, size, windows_voice, shortcuts, overlay=overlay, threads=args.threads).run(
            trial, args.endurance)

    if args.overlay:
        from executor.overlay import run_overlay
        run_overlay(audio.guard, start)
    else:
        start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Voice session ended.")
