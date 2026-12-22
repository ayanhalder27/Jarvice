"""Run offline voice control with local English speech models."""

import argparse

from .session import Session
from .audio import Audio
from reasoning.router import fixed, normalize
from reasoning.store import load, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["tiny", "base"])
    parser.add_argument("--windows-voice", action="store_true", help="Use installed Windows speech")
    parser.add_argument("--hands-free", action="store_true", help="Use speech detection with echo cancellation")
    settings = parser.add_mutually_exclusive_group()
    settings.add_argument("--remember", nargs=2, metavar=("SETTING", "VALUE"),
                          help="Save model tiny/base or voice kokoro/windows, then exit")
    settings.add_argument("--save-shortcut", nargs=2, metavar=("NAME", "COMMAND"),
                          help="Save a known non-writing command for 'shortcut NAME', then exit")
    args = parser.parse_args()
    try:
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
    Session(Audio(args.hands_free), size, windows_voice, shortcuts).run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Voice session ended.")
