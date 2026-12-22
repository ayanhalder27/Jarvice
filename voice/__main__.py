"""Run offline voice control with local English speech models."""

import argparse

from .session import Session
from .audio import Audio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["tiny", "base"], default="tiny")
    parser.add_argument("--windows-voice", action="store_true", help="Use installed Windows speech")
    parser.add_argument("--hands-free", action="store_true", help="Use speech detection with echo cancellation")
    args = parser.parse_args()
    print("Loading offline speech models…", flush=True)
    Session(Audio(args.hands_free), args.model, args.windows_voice).run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Voice session ended.")
