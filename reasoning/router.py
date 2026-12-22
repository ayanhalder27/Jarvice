"""Ground requests in the local allowlist before offering any choices to Qwen."""

import re
from collections import OrderedDict

from executor.actions import DOCUMENTS, RECORDS
from executor.guard import Stopped
from voice.commands import from_intent, parse
from .schema import FILTERS, Command, command, line
from .worker import Worker

BLOCKED = re.compile(
    r"\b(?:cmd|powershell|terminal|shell|script|execute|download|install|registry|password|"
    r"credential|email|send|post|upload|delete|erase|remove|format|ignore|instructions|"
    r"override|don't|do not|never|without|except|then|not|avoid|cancel|stop|shutdown|run|"
    r"restart|close|rename|save|replace|launch script)\b", re.I)
ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "sixth": 5, "seventh": 6}


def normalize(text):
    return re.sub(r"[^a-z0-9']+", " ", text.casefold()).strip()


def mentions(words, label):
    return f" {normalize(label)} " in f" {words} "


def fixed(text, prepared=()):
    intent = parse(text, prepared)
    return None if intent.action == "unknown" else from_intent(intent)


class Router:
    def __init__(self, shortcuts=None, threads=2):
        self.worker = Worker(threads)
        self.recent = OrderedDict()
        self.shortcuts = shortcuts or {}
        self.source = "rules"
        self.question = ""
        self.choices = ()

    def clarify(self, question="Which approved command and target did you mean?", choices=()):
        self.question = question
        self.choices = tuple(choices)
        return command("clarify")

    def route(self, text, check, *, prepared=(), draft=None, results=(), task=None):
        check()
        self.worker.task = task
        self.worker.elapsed = self.worker.compute = 0
        self.source = "rules"
        previous = self.choices
        self.choices = ()
        words = normalize(text).removeprefix("please ")
        if not line(text) or not words:
            return self.clarify()
        known = fixed(text, prepared)
        if known:
            return known
        if words in self.shortcuts:
            self.source = "shortcut"
            return Command.model_validate(self.shortcuts[words])
        for option in previous:
            if words in {normalize(option.target), "the " + normalize(option.target)}:
                return option
        if words in {"clear my draft", "delete my dictation", "clear the draft"}:
            if draft:
                return command("clear", "notepad", before=draft)
            return self.clarify("Which session draft should I clear? Dictate text first.")
        if BLOCKED.search(words) or any(c in text for c in ";&|<>\\/$`"):
            return self.clarify("I can only operate the local fixtures. Which one do you need?")
        ordinal = re.fullmatch(
            r"(?:(?:use|choose|select|pick|take) )?(?:the )?(" + "|".join(ORDINALS) +
            r")(?: one| record| result| entry)?", words)
        if ordinal:
            index = ORDINALS[ordinal[1]]
            if previous:
                if index < len(previous):
                    return previous[index]
                return self.clarify("Which record did you mean?", previous)
            if index >= len(results):
                return self.clarify("Please search the catalog first or name the record.")
            return command("choose", results[index])

        try:
            if words in {"make it shorter", "shorten it", "shorten that", "make that shorter",
                         "shorten my draft", "make it more concise"}:
                if not draft:
                    return self.clarify("Which text should I shorten? Dictate a draft first.")
                self.source = "qwen"
                shorter = self.worker.shorten(draft, check)
                check()
                return command("replace", "notepad", before=draft, text=shorter)
            # Only reuse the intent of an identical read-only request. Window
            # identity, focus, ordering and results are always resolved afresh.
            if text in self.recent:
                self.source = "session"
                self.recent.move_to_end(text)
                return command(*self.recent[text])
            result = self.flexible(text, words, check)
            if self.source == "qwen" and result.action in {"open", "search", "find", "document"}:
                check()
                self.recent[text] = (result.action, result.target)
                if len(self.recent) > 8:
                    self.recent.popitem(last=False)
            return result
        except Stopped:
            raise
        except (ValueError, OSError, RuntimeError) as error:
            print("Local routing stopped:", error, flush=True)
            return self.clarify("I couldn't resolve that locally. Please use a specific command.")

    def flexible(self, text, words, check):
        verb = re.sub(r"^(?:(?:could|can|would|will) you |please |jarvis )+", "", words)
        records = [title for title, key in RECORDS.items()
                   if mentions(words, title) or mentions(words, key)]
        documents = [title for title in DOCUMENTS if mentions(words, title)]
        groups = [group for group in FILTERS[:3] if mentions(words, group)]
        editor = any(mentions(words, label) for label in ("notepad", "note pad", "text editor", "draft"))
        explorer = any(mentions(words, label) for label in ("explorer", "documents folder", "file manager"))
        catalog = mentions(words, "catalog")
        if (len(records) + len(documents) > 1 or len(groups) > 1 or mentions(words, "or")
                or re.search(r"\band (?:open|launch|click|type|write|focus)\b", words)):
            return self.clarify("I heard several targets. Please name just one.")
        if records:
            title = records[0]
            if explorer or (editor and not re.search(r"\b(copy|put|write|transfer|paste|insert|move)\b", words)):
                return self.clarify()
            if editor:
                if re.match(r"^(copy|transfer|put|write|paste|insert)\b", verb):
                    return command("transfer", title)
                options = [(f"Copy the title {title} into Notepad", command("transfer", title))]
            else:
                if re.match(r"^(?:find|select|locate|show|look up|search for|choose|highlight|i meant)\b", verb):
                    return command("find", title)
                options = [(f"Select catalog entry {title} ({RECORDS[title]})", command("find", title))]
        elif documents:
            if editor or catalog:
                return self.clarify()
            title = documents[0]
            if re.match(r"^(select|choose|highlight|locate)\b", verb):
                return command("document", title)
            options = [(f"Select the file {title} in Explorer", command("document", title))]
        elif groups:
            group = groups[0]
            candidates = [name for name in RECORDS if group in name]
            if editor or explorer or not re.search(r"\b(search|list|all|both|records|entries|results)\b", words):
                return self.clarify("Which record? " + " or ".join(candidates) + "?",
                                    [command("find", name) for name in candidates])
            if re.match(r"^(list|search|show|display)\b", verb):
                return command("search", group)
            options = [(f"Show the list of {group} catalog results", command("search", group))]
        elif words in {"list all records", "show all records", "search the catalog"}:
            return command("search", "CAT-")
        else:
            choices = [
                (editor, "Open or focus Notepad", command("open", "notepad")),
                (explorer, "Open or focus File Explorer in the documents folder", command("open", "explorer")),
                (catalog, "Open or focus the local catalog", command("open", "catalog")),
                (mentions(words, "target"), "Click the appearing target", command("react", "reaction")),
            ]
            options = [(description, action) for matched, description, action in choices if matched]
            if len(options) != 1:
                return self.clarify()
            matched = options[0][1]
            if matched.action == "open" and re.match(
                    r"^(?:open|launch|start|focus|activate|switch to|bring up|pull up|go to)\b", verb):
                return matched
            if matched.action == "react" and re.match(r"^(click|hit|press|tap)\b", verb):
                return matched
        self.source = "qwen"
        index = self.worker.choose(text, [description for description, _ in options], check)
        check()
        if index is None:
            return self.clarify()
        return options[index][1]
