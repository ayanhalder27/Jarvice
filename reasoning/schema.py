"""The controller owns task identity and derives all execution contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from executor.actions import DOCUMENTS, RECORDS

Action = Literal["open", "react", "document", "find", "search", "choose", "transfer",
                 "dictate", "replace", "clear", "stop", "confirm", "clarify"]
FILTERS = ("Harbor", "Orchard", "Lantern", "CAT-")


def line(value):
    return bool(value.strip()) and value.isprintable() and len(value) <= 240


def contract(action, target, arguments):
    if not arguments:
        if action == "open" and target in {"catalog", "explorer", "notepad"}:
            return "approved window", "focused " + target
        if action == "react" and target == "reaction":
            return "local reaction fixture", "correct target clicked"
        if action == "document" and target in DOCUMENTS:
            return "session folder", "selected " + DOCUMENTS[target]
        if action == "search" and target in FILTERS:
            return "local catalog", "results for " + target
        if target in RECORDS:
            if action == "find":
                return "local catalog", "selected " + RECORDS[target]
            if action == "choose":
                return "unchanged results", "selected " + RECORDS[target]
            if action == "transfer":
                return "confirmed blank draft", "draft equals " + target
        if action in {"stop", "confirm", "clarify"} and target == "controller":
            return "current turn", action
    if target == "notepad" and all(line(value) for value in arguments.values()):
        if action == "dictate" and set(arguments) == {"text"}:
            return "confirmed blank draft", "draft equals supplied text"
        if action == "replace" and set(arguments) == {"before", "text"}:
            if len(arguments["text"]) < len(arguments["before"]):
                return "confirmed unchanged draft", "draft equals shorter text"
        if action == "clear" and set(arguments) == {"before"}:
            return "confirmed unchanged draft", "empty draft"
    raise ValueError("Unsupported action, target or arguments")


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, revalidate_instances="always")

    action: Action
    target: str
    arguments: dict[str, str]
    precondition: str
    expected_result: str

    @model_validator(mode="after")
    def validate_contract(self):
        if contract(self.action, self.target, self.arguments) != (self.precondition, self.expected_result):
            raise ValueError("Invalid precondition or result")
        return self


def command(action, target="controller", **arguments):
    before, after = contract(action, target, arguments)
    return Command(action=action, target=target, arguments=arguments,
                   precondition=before, expected_result=after)
