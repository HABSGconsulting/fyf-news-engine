"""Private distributor notes, written after the public story is out.

Kept apart from the story pass so that a failure here never delays a story, and so
that nothing written for the distributor is ever part of the public files.
"""
from typing import List

from pydantic import BaseModel, Field, field_validator

from src.ai.gemini_client import _figures_in, _load_prompt, _number, _rows, get_router
from src.ai.router import BadReply
from config.settings import DESK_BATCH_SIZE


class Call(BaseModel):
    who: str
    why: str = ""


class Action(BaseModel):
    when: str = "This week"
    do: str


class Question(BaseModel):
    q: str = ""
    a: str = ""


class DeskNote(BaseModel):
    angle: str = Field(min_length=10)
    why_now: str = ""
    call_these: List[Call] = Field(default_factory=list)
    actions: List[Action] = Field(min_length=1)
    opener: str = ""
    ask: List[str] = Field(default_factory=list)
    client_question: Question = Field(default_factory=Question)
    avoid: str = ""
    message_en: str = ""
    message_hi: str = ""

    @field_validator("call_these", "actions", "ask", mode="before")
    @classmethod
    def at_most_three(cls, v):
        return v[:3] if isinstance(v, list) else []


def story_facts(title: str, lines: list, figures: list) -> str:
    """What the distributor pass is allowed to know: the published, checked story."""
    parts = [title, *[t for t in lines if t], *[f"{f.value}: {f.label}" for f in figures]]
    return "\n".join(parts)


def run_desk_pass(entries: list) -> tuple:
    """entries: {url: story id, title, facts}. Returns ({story id: note}, left_over_entries)."""
    notes, left = {}, []
    system_prompt = _load_prompt("desk_system_prompt.txt")
    for start in range(0, len(entries), DESK_BATCH_SIZE):
        batch = entries[start:start + DESK_BATCH_SIZE]
        lines = []
        for i, entry in enumerate(batch):
            lines += [f"[ITEM {i}]", entry["facts"], ""]

        def parse(reply, batch=batch):
            out = {}
            for position, row in enumerate(_rows(reply, "notes")):
                index = _number(row, position, len(batch))
                if index is None or not 0 <= index < len(batch):
                    continue
                try:
                    note = DeskNote.model_validate(row)
                except ValueError as e:
                    print(f"  [DESK] item {index} unusable: {str(e)[:160]}")
                    continue
                # A message that goes to clients must not carry a figure the story does not
                known = _figures_in(batch[index]["facts"])
                if not _figures_in(note.message_en) <= known:
                    note.message_en = ""
                if not _figures_in(note.message_hi) <= known:
                    note.message_hi = ""
                out[index] = note
            if not out:
                raise BadReply("no usable notes")
            return out

        result = get_router().generate("desk", system_prompt, "\n".join(lines), parse) or {}
        for i, entry in enumerate(batch):
            if i in result:
                notes[entry["url"]] = result[i].model_dump()
            else:
                left.append(entry)
    return notes, left
