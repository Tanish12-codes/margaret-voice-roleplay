"""Margaret herself: fixed lines, and the checks applied to anything she says."""

import re

from server.models import Decision, Direction, ReplyDraft, Stance

OPENING = (
    "Oh, hello dear. If you've come about the shower, I've already had one,"
    " thank you. What day is it, anyway?"
)
WELCOME_BACK = "Hello again, dear. No hurry at all. Now, where were we?"

# Used when the model's reply is missing, blocked, or breaks a rule.
_SAFE_LINES = {
    Stance.GUARDED: ("No. I've said no, and I'd like you to leave me be.",),
    Stance.RELUCTANT: (
        "No thank you. I've already had my shower, and it's far too cold in there.",
        "Not now. I don't like being hurried, and that floor is slippery.",
    ),
    Stance.SOFTENING: (
        "I'm not sure, dear. That bathroom is cold, and I do worry about slipping.",
        "Perhaps later. Let me have a think about it.",
    ),
    Stance.OPEN: (
        "You're kind to ask. Let me sit with it a minute, would you?",
        "I like that you don't rush me. Let me think about it.",
    ),
}

MAX_SENTENCES = 3
MAX_CHARS = 400
_STAGE_DIRECTION = re.compile(r"\*[^*]*\*|\([^)]*\)|\[[^\]]*\]|<[^>]*>")
_SENTENCE_END = re.compile(r"(?<!\bMr\.)(?<!\bDr\.)(?<!\bMrs\.)(?<=[.!?\u2026])\s+")


def safe_line(direction: Direction, turn: int) -> str:
    options = _SAFE_LINES[direction.stance]
    return options[turn % len(options)]


def clean(text: str) -> str:
    """Keep spoken words only, and no more than three sentences of them."""
    text = _STAGE_DIRECTION.sub(" ", text)
    text = re.sub(r"^\s*margaret\s*:\s*", "", text, flags=re.IGNORECASE)
    text = " ".join(text.replace("*", "").split()).strip('"\u201c\u201d ')
    text = " ".join(_SENTENCE_END.split(text)[:MAX_SENTENCES])
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return text


def approve(draft: ReplyDraft, direction: Direction, turn: int) -> ReplyDraft:
    """Final say on a drafted reply. Margaret cannot agree to be washed unless
    the trust rules allow it, whatever the model wrote."""
    agrees = draft.decision in (Decision.SHOWER, Decision.BASIN_WASH)
    text = clean(draft.text)
    if not text or (agrees and not direction.may_accept):
        return ReplyDraft(safe_line(direction, turn), Decision.REFUSES)
    return ReplyDraft(text, draft.decision)
