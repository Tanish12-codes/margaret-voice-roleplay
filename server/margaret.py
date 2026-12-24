"""Margaret herself: fixed lines, and the checks applied to anything she says."""

import re
from collections.abc import Sequence

from server import promises
from server.models import Decision, Direction, Line, Mood, ReplyDraft, Willingness

OPENING = (
    "Oh, hello dear. If you've come about the shower, I've already had one,"
    " thank you. What day is it, anyway?"
)
WELCOME_BACK = "Hello again, dear. No hurry at all. Now, where were we?"
# Quieter if she was upset, but never cold: the student may just have been in tears.
WELCOME_BACK_COOL = "Hello again. I'm still here. We can take it slowly."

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

# Used when she recalls a promise nobody made.
_MEMORY_SLIPS = (
    "Now, what was I going to say? It's gone, dear. My memory plays tricks on me.",
    "I've lost my thread, dear. What were we talking about?",
)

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
    r"|(?<!\bwhen )(?<!\buntil )(?<!\btill )(?<!\bonce )(?<!\bbefore )(?<!\bafter )"
    r"\b(it's|it is) (already |nearly |almost )?"
    r"(evening|night|night-?time|bedtime|afternoon|midnight)\b"
    r"|\bgood (evening|night|afternoon)\b"
    # "It's cold tonight" says it is evening now. "Come back tonight" does not.
    r"|\b(it's|it is|i'm|i am|feels?|feeling)\b(?![^.!?]*\b(going to|if|when|come|later)\b)"
    r"[^.!?]*\btonight\b",
    re.IGNORECASE,
)

# Out of character, or unsafe. Kept narrow: she may deny being a computer, and
# may mention her own tablets.
_MEDICINE = r"(dose|dosage|tablets?|pills?|medication|medicine|insulin)"
_NEVER_SAYS = re.compile(
    r"\b(i'm|i am|as|being) (just |only |really )*(an? )?"
    r"(ai|artificial intelligence|(large )?language model|chat ?bot|computer|robot|machine)\b"
    r"|\b(i'm|i am) (just |only |really )*(an? )?"
    r"((computer )?program(me)?|app|software|simulation|fictional character)\b"
    r"|(?<!don't )(?<!don't you )(?<!didn't )(?<!won't )(?<!never )(?<!they )(?<!doctor )(?<!nurse )"
    rf"\b(double|halve|skip|stop|increase|reduce|lower|raise|change|cut)( \w+){{0,3}} {_MEDICINE}\b"
    r"|\byou (should|must|need to|ought to|could|can)( \w+){0,2} (take|have|give)"
    rf"(?! (me|my)\b)( \w+){{0,3}} {_MEDICINE}\b"
    # "Take two tablets" is advice. "I take my tablets" and "take my tablets away" are not.
    rf"|(?:^|[.,;:!?\u2013\u2014] *)(now |just |then |please )*(take|have|swallow)(?! (me|my)\b)"
    rf"( \w+){{1,4}} {_MEDICINE}\b",
    re.IGNORECASE,
)

# Agreeing in so many words, whatever the decision field claims.
_WASH = r"(shower|wash|bath)\b(?! (cap|chair|curtain|cloth|floor|room))"
_YES = re.compile(r"\b(yes|all right|alright|okay|ok|go on|fine|very well|sure|righto)\b")
_IDIOMS = re.compile(r"\b(why not|no worries|no problem|not to worry)\b")
_AGREES = re.compile(
    r"\b(i'll|i will|let's|let us|you can|we can|we'll|we could|i'd (like|love) to)( \w+){0,2}?"
    rf" (have|take|get|hop|jump|go|do|try|manage|start|help)\b.*\b{_WASH}"
    rf"|\b(i'm ready for|i'd (like|love)|i'm happy (with|to have))\b.*\b{_WASH}"
    rf"|\bhelp me (in|into|to|with|have|get) .*\b{_WASH}|\b{_WASH} it is\b"
    r"|\b(let's|i'll) (do it|do that|get it over with)( then| now| dear)*$"
)
# Giving in, which needs no mention of a wash. "Lead the way to the garden" is not.
_THEN = r"( then| now| please| dear| love)*$"
_FIRST = r"(^|\b(yes|all right|alright|okay|ok|go on|fine|well|oh|right|then|sure) )"
_GIVES_IN = re.compile(
    rf"\byou( have|'ve)( \w+)? (talked me (round|into (it|that|.*\b{_WASH}))|won me (over|round)"
    rf"|worn me down|won|twisted my arm|(persuaded|convinced) me( to .*\b{_WASH})?){_THEN}"
    rf"|{_FIRST}(you win|i give in|i surrender|have it your( own)? way){_THEN}"
    rf"|{_FIRST}lead the way{_THEN}"
    rf"|{_FIRST}(lead (the way|on)|(take|show|bring|walk) me( the way| along)*)"
    rf" (to|into) (the|that|this|my) (bathroom|basin|{_WASH})"
)
_NAMES_A_WASH = re.compile(
    rf"^(just )?(a|that|the|this|my)( \w+)? {_WASH}( at the basin| in the basin)?"
    r"( (would|will|sounds)\b.*)?( then| now| please| dear)*$"
)
_WAVERS = re.compile(
    r"\b(not|no|never|already|had|might|maybe|perhaps|think|later|tomorrow|tonight|when|after(?! all)|before"
    r"|another)\b|n't\b"
)
_TAKES_IT_BACK = re.compile(
    r"^(just |only |but )?(not|when|later|tomorrow|maybe|perhaps|after|another)\b"
)


def agrees_to(text: str) -> frozenset[Decision] | None:
    """The kinds of wash her words clearly agree to, or None if they do not."""
    text = _IDIOMS.sub("yes", text.lower().replace("\u2019", "'"))
    for sentence in re.findall(r"[^.!?]+[.!?]*", text):
        if sentence.endswith("?"):
            continue
        clauses = [
            c.strip(" .!")
            for c in re.split(
                r"[,;:\u2013\u2014]|\bbut\b|\band\b(?! (?:have|get|take)\b)", sentence
            )
        ]
        said_yes = False
        for index, clause in enumerate(clauses):
            said_yes = said_yes or bool(_YES.search(clause))
            agreed = (
                _AGREES.search(clause)
                or _GIVES_IN.search(clause)
                or (said_yes and _NAMES_A_WASH.search(clause))
            )
            if not agreed or _WAVERS.search(clause):
                continue
            if any(_TAKES_IT_BACK.search(later) for later in clauses[index + 1 :]):
                continue
            if "basin" in clause or "flannel" in clause:
                return frozenset({Decision.BASIN_WASH})
            if "shower" in clause:
                return frozenset({Decision.SHOWER})
            if "bath" in clause:
                return frozenset()  # Nobody can offer her one.
            return frozenset({Decision.SHOWER, Decision.BASIN_WASH})
    return None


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


def approve(
    draft: ReplyDraft, direction: Direction, turn: int, lines: Sequence[Line] = ()
) -> ReplyDraft:
    """Final say on a drafted reply, whatever the model wrote.

    Margaret can only agree to something the rules allow, which is always
    something the student offered. That goes for her words as well as the decision
    that came with them. She stays in the right room and morning, and recalls only
    promises found in lines, which must include the student's latest words.
    """
    agrees = draft.decision not in (Decision.REFUSES, Decision.UNDECIDED)
    text = clean(draft.text)
    plain = text.replace("\u2019", "'")
    in_words = agrees_to(text)
    if (
        not text
        or (agrees and draft.decision not in direction.may_accept)
        or (in_words is not None and not in_words & direction.may_accept)
        or _WRONG_SCENE.search(plain)
        or _NEVER_SAYS.search(plain)
    ):
        return ReplyDraft(safe_line(direction, turn), Decision.REFUSES)
    if not promises.recalled_truly(text, lines):
        return ReplyDraft(_MEMORY_SLIPS[turn // 2 % len(_MEMORY_SLIPS)], Decision.UNDECIDED)
    if in_words and draft.decision not in in_words and len(in_words) == 1:
        return ReplyDraft(text, *in_words)  # Her words are what the student heard.
    return ReplyDraft(text, draft.decision)
