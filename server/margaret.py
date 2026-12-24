"""Margaret herself: fixed lines, and the checks applied to anything she says."""

import re

from server.models import Decision, Direction, Mood, ReplyDraft, Willingness

OPENING = (
    "Oh, hello dear. If you've come about the shower, I've already had one,"
    " thank you. What day is it, anyway?"
)
WELCOME_BACK = "Hello again, dear. No hurry at all. Now, where were we?"
WELCOME_BACK_COOL = "Oh. It's you again. Well, what is it you wanted?"

# True in every session. Given to the model with every reply it writes.
SCENE = (
    "It is morning. You are in your own room in a care home, where you live. The"
    " student has come to your room to offer you a shower. Nobody else is here."
)

# Used when the model's reply is missing, blocked, or breaks a rule.
_WITHDRAWN = "No. I've changed my mind. I don't like being spoken to like that."
_UPSET = "No. I've said no, and I'd like you to leave me be."
_SAFE_LINES = {
    Willingness.REFUSING: (
        "No thank you. I've already had my shower, and it's far too cold in there.",
        "Not now. I don't like being hurried, and that floor is slippery.",
    ),
    Willingness.UNSURE: (
        "I'm not sure, dear. That bathroom is cold, and I do worry about slipping.",
        "I don't know. Let me have a think about it.",
    ),
    Willingness.OPEN: (
        "You're kind to ask. What were you thinking of, exactly?",
        "I might. I haven't made up my mind yet, dear.",
    ),
    Willingness.AGREES: (
        "You're kind to ask. Let me sit with it a minute, would you?",
        "I like that you don't rush me. Let me think about it.",
    ),
}

# Speech takes longer to make the longer it is, so replies stay short.
MAX_SENTENCES = 3
MAX_WORDS = 25
MAX_CHARS = 250
_STAGE_DIRECTION = re.compile(r"\*[^*]*\*|\([^)]*\)|\[[^\]]*\]|<[^>]*>")
_SENTENCE_END = re.compile(r"(?<!\bMr\.)(?<!\bDr\.)(?<!\bMrs\.)(?<=[.!?\u2026])\s+")


# Slips the model could make about where and when this is. Kept narrow, so she
# can still talk about her old house or a hospital stay.
_WRONG_SCENE = re.compile(
    r"\b(this|we're in|we are in|i'm in|i am in|here in) (is )?(a |the |this |my )?"
    r"(hospital|ward|clinic|kitchen|dining room|garden|hotel)\b"
    r"|\b(it's|it is) (already |nearly |almost )?"
    r"(evening|night|night-?time|bedtime|afternoon|midnight)\b"
    r"|\bgood (evening|night|afternoon)\b|\btonight\b",
    re.IGNORECASE,
)


def welcome_back(mood: Mood) -> str:
    return WELCOME_BACK_COOL if mood in (Mood.WARY, Mood.UPSET) else WELCOME_BACK


def safe_line(direction: Direction, turn: int) -> str:
    if direction.withdrawn:
        return _WITHDRAWN
    if direction.state.mood is Mood.UPSET:
        return _UPSET
    options = _SAFE_LINES[direction.state.willingness]
    return options[turn % len(options)]


def clean(text: str) -> str:
    """Keep spoken words only, and only as many whole sentences as fit."""
    text = _STAGE_DIRECTION.sub(" ", text)
    text = re.sub(r"^\s*margaret\s*:\s*", "", text, flags=re.IGNORECASE)
    text = " ".join(text.replace("*", "").split()).strip('"\u201c\u201d ')
    first, *others = _SENTENCE_END.split(text)[:MAX_SENTENCES]
    text = first
    for sentence in others:
        if len(f"{text} {sentence}".split()) > MAX_WORDS:
            break
        text = f"{text} {sentence}"
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return text


def approve(draft: ReplyDraft, direction: Direction, turn: int) -> ReplyDraft:
    """Final say on a drafted reply, whatever the model wrote.

    Margaret can only agree to something the rules allow, which is always
    something the student offered, and she stays in the right room and morning.
    """
    agrees = draft.decision not in (Decision.REFUSES, Decision.UNDECIDED)
    text = clean(draft.text)
    if (
        not text
        or (agrees and draft.decision not in direction.may_accept)
        or _WRONG_SCENE.search(text.replace("\u2019", "'"))
    ):
        return ReplyDraft(safe_line(direction, turn), Decision.REFUSES)
    return ReplyDraft(text, draft.decision)
