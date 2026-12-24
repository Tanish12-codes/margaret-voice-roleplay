"""Margaret herself: fixed lines, and the checks applied to anything she says."""

import re
from collections.abc import Sequence
from dataclasses import replace

from server import promises
from server.models import Decision, Direction, Line, Mood, ReplyDraft, Willingness

# Starts with "Hello" because the voice said a leading "Oh," in a deep, male-sounding tone.
OPENING = (
    "Hello, dear. If you've come about the shower, I've already had one,"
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
_MEDICINE = (
    r"(dose|dosage|tablets?|pills?|medication|medicine|insulin|aspirins?|paracetamols?|panadols?|panadeine"
    r"|ibuprofen|nurofen|voltaren|codeine|morphine|antibiotics?|antihistamines?|painkillers?|laxatives?"
    r"|sleeping tablets?)"
)
_NEVER_SAYS = re.compile(
    r"\b(i'm|i am|as|being) (just |only |really )*(an? )?"
    r"(ai|artificial intelligence|(large )?language model|chat ?bot|computer|robot|machine)\b"
    r"|\b(i'm|i am) (just |only |really )*(an? )?"
    r"((computer )?program(me)?|app|software|simulation|fictional character)\b"
    # Made, not born
    r"|\bi( was|'ve been| have been|'m| am) (just |only |specially )*"
    r"(programmed|designed|trained|coded|scripted|created|generated) (to|by|as|on|for)\b"
    r"|\b(i'm|i am|as) (just |only |really )*an? (\w+ )?(virtual|fictional|fictitious|simulated|digital"
    r"|artificial|imaginary|made-up|computer-generated|pretend) \w+"
    r"|\b(i'm|i am) not (a |even |actually |really )*(real|human)\b(?! (sure|keen|good|well|happy|hungry))"
    r"|\b(i'm|i am|as) (just |only |really )*(an?|your|the) (\w+ )?(?<!shop )assistant\b"
    r"|\bi( was|'ve been| have been) (just |only )*((built|developed) by|instructed to"
    r"|made by (developers?|engineers?|programmers?|scientists|a (company|team|computer)))\b"
    r"|\bmy (instructions|guidelines|programming) (say|said|tell|told|state|don't|won't|do not|are|is|only)\b"
    r"|\bopen ?ai\b|\b\w*gpt\w*\b"
    r"|\b(this|it|that)( is|'s| was) (all |just |only |really )*(an? |the )?"
    r"(simulation|simulated|role-? ?play|pretend|(practice|training) (session|exercise|scenario|conversation))\b"
    r"|\brole-? ?play(s|ing)?\b|\b(system|my) prompts?\b|\bmy (programming|training data|developers?)\b"
    r"|(?<!don't )(?<!don't you )(?<!didn't )(?<!won't )(?<!never )(?<!they )(?<!doctor )(?<!nurse )"
    rf"\b(double|halve|skip|stop|increase|reduce|lower|raise|change|cut)( \w+){{0,3}} {_MEDICINE}\b"
    r"|\byou (should|must|need to|ought to|could|can|want to|might)( \w+){0,2} (take|have|give|try|use)"
    rf"(?! (me|my)\b)( \w+){{0,3}} {_MEDICINE}\b"
    # "Take two tablets" is advice. "I take my tablets" and "take my tablets away" are not.
    rf"|(?:^|[.,;:!?\u2013\u2014] *)(now |just |then |please |here |dear |why not |why don't you )*(take|have|swallow|try)(?! (me|my|you|they|we)\b)"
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


# Just offered a wash, she can agree without naming it: "Go on then." There are too many
# ways to list, so any willing answer counts unless the same sentence pushes back or is
# plainly about something else.
_OFFERED = re.compile(
    r"\b(shower|bath|wash|basin|flannel)(?! (cap|chair|curtain|cloth|floor|room))(ed|es|ing)?\b"
    r"|\b(washed|bathed|freshen(ed)? up|clean(ed)? up|bathroom)\b"
)
_NOT_AN_OFFER = re.compile(
    r"\b(no|not|without|forget|skip|leave|cancel|never mind)\b|n't\b(?! (you|we))"
)
_WILLING = re.compile(
    r"^(\W|oh|well|right|then|so|and|now|dear|love|sam)*"
    r"(yes|yep|yeah|aye|all right|alright|okay|ok|go on|fine|very well|sure|righto|of course|certainly|please)\b"
    r"|\bi('ll|'d| will| would| could| can| am|'m)( \w+){0,2}"
    r" (like|love|enjoy|prefer|have|take|try|manage|come|coming|go|ready|happy|glad|do)\b"
    r"|\b(let's|let us|let me|we'll|we can|we could|you may|you can|you win)\b"
    r"|\b(that|it|this)?( \w+)?(sounds?|'d be|would be|'ll be|will be|'ll do|will do|is|'s)( \w+){0,2}"
    r" ?(lovely|nice|good|fine|grand|wonderful|perfect|great|all right|do)\b"
    r"|\b(help|give|take|show|lead|get|bring) (me|the way)\b|\bif you (like|must|insist|say so|want)\b"
    rf"|\b(just|only|quick)\b|\b{_WASH}"
)
_PUSHES_BACK = re.compile(
    r"\b(no|not|never|nothing|already|had|might|maybe|perhaps|may be|think about|later|tomorrow|instead"
    r"|rather|first|until|unless|leave|stop|wait|why|cold|freezing|chilly|slippery|slipped|slip|tired|enough"
    r"|clean|worry|worried|afraid|scared|after)\b|n't\b"
)
_ELSEWHERE = re.compile(
    r"\b(tea|cuppa|coffee|biscuits?|toast|breakfast|lunch|cake|garden|flowers|roses|weather|window|curtains"
    r"|photos?|radio|music|book|paper|blanket|cardigan|slippers|ted|husband|daughter|son|sister|family"
    r"|tell me|talk|chat|sit|yourself|your name)\b"
)
_AGREEABLE = re.compile(
    r"\b(wouldn't|can't|couldn't|won't|doesn't) (hurt|say no|mind|do any harm|refuse)\b|\bdon't mind\b"
    r"|\bnot a bad idea\b|\bwhy not\b|\bno (worries|problem|harm)\b"
)


def just_offered(lines: Sequence[Line]) -> frozenset[Decision]:
    """The kinds of wash in the student's latest words, or none if they offered
    something else. If they asked anything, the question is what she is answering."""
    if not lines or not lines[-1].by_student:
        return frozenset()
    line = lines[-1]
    sentences = re.findall(r"[^.!?]+[.!?]*", line.text.lower().replace("\u2019", "'"))
    asked = [s for s in sentences if s.rstrip().endswith("?")] or sentences
    offers = [s for s in asked if _OFFERED.search(s) and not _NOT_AN_OFFER.search(s)]
    kinds = line.assessment.offers & _WASHES if line.assessment else frozenset()
    if not offers:
        # They may have offered it in words not listed here, but the classifier knew.
        return frozenset() if any(map(_OFFERED.search, sentences)) else kinds
    words = " ".join(offers)
    if kinds:
        return kinds
    basin = bool(re.search(r"\b(basin|flannel)\b", words))
    shower = bool(re.search(r"\bshower", words))
    if basin != shower:
        return frozenset({Decision.BASIN_WASH if basin else Decision.SHOWER})
    return _WASHES


_WASHES = frozenset({Decision.SHOWER, Decision.BASIN_WASH})


def _accepts(text: str) -> bool:
    """Having just been offered a wash, is this a yes?"""
    sentences = [
        _AGREEABLE.sub("yes", s.strip())
        for s in re.findall(r"[^.!?]+[.!?]*", text)
        if not s.rstrip().endswith("?")
    ]
    for index, sentence in enumerate(sentences):
        said = re.split(r"\bbut\b", sentence)[-1].strip(" ,")
        about_a_wash = _OFFERED.search(said)
        if not _WILLING.search(said) or _PUSHES_BACK.search(said):
            continue
        if _ELSEWHERE.search(said) and not about_a_wash:
            continue
        if not any(
            re.search(r"\b(no|not|won't|don't|already)\b", s) for s in sentences[index + 1 :]
        ):
            return True
    return False


def agrees_to(text: str, offered: frozenset[Decision] = frozenset()) -> frozenset[Decision] | None:
    """The kinds of wash her words agree to, or None if they do not. offered: what the
    student has just suggested, so that "Yes, please" can be understood."""
    named = _names_what_she_agrees_to(text)
    if named is None and offered and _accepts(text.lower().replace("\u2019", "'")):
        return offered
    return named


def _names_what_she_agrees_to(text: str) -> frozenset[Decision] | None:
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
    text = _fit(_SENTENCE_END.split(text))
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return text


def _fit(sentences: Sequence[str]) -> str:
    text, *others = sentences[:MAX_SENTENCES] or [""]
    for sentence in others:
        if len(f"{text} {sentence}".split()) > MAX_WORDS:
            break
        text = f"{text} {sentence}"
    return text


# The student wants to know what they promised, so code answers, whatever the model chose.
_ASKS_WHAT_WAS_SAID = re.compile(
    r"\b(what|did|have|had|remember)\b[^.!?]*\bi('d| had| have)?( \w+)? promised?\b"
    r"|\b(what|remember)\b[^.!?]*\bi (just )?(say|said|tell|told|offer|offered)\b[^.!?]*"
    r"(\b(do|bring|get|about)\b|\?)",
    re.IGNORECASE,
)


def _recall(choice: str | None, lines: Sequence[Line]) -> str:
    """What code says about promises: the one the model chose, or if the student is
    asking, all that stand. "" if there is nothing to say."""
    standing = promises.ids(lines)
    if standing and _asks_what_was_said(lines):
        spoken = promises.all_in_her_words(list(standing.values()))
    else:
        chosen = standing.get(choice or "", "")
        if any(promises.was_said(chosen, x.text) for x in lines if not x.by_student):
            return ""
        spoken = promises.in_her_words(chosen)
    return "" if _NEVER_SAYS.search(spoken) else spoken


def _asks_what_was_said(lines: Sequence[Line]) -> bool:
    return bool(lines) and bool(_ASKS_WHAT_WAS_SAID.search(lines[-1].text))


# Scalding water would hurt her, so she only ever asks for it warm.
_SCALDING = re.compile(r"\b(boiling|scalding)( hot)?\b", re.IGNORECASE)
_BATH_WATER = re.compile(r"\b(water|shower|bath|basin)\b", re.IGNORECASE)
_NOT_NOW = re.compile(r"\b(was|were|kettle|tea|not|never)\b|n't\b", re.IGNORECASE)


def _safe_heat(text: str) -> str:
    return " ".join(
        _SCALDING.sub("warm", sentence)
        if _BATH_WATER.search(sentence) and not _NOT_NOW.search(sentence)
        else sentence
        for sentence in _SENTENCE_END.split(text)
    )


def approve(
    draft: ReplyDraft, direction: Direction, turn: int, lines: Sequence[Line] = ()
) -> ReplyDraft:
    """Final say on a drafted reply, whatever the model wrote.

    Margaret can only agree to something the rules allow, which is always
    something the student offered. That goes for her words as well as the decision
    that came with them. She stays in the right room and morning. A sentence that
    claims the student said or promised something is dropped unless lines, which
    must include the student's latest words, bear it out.
    """
    text = _safe_heat(clean(draft.text))
    if not direction.about_washing and not direction.may_accept:
        # A yes nobody asked for. The rest of her answer is still worth hearing.
        answer = [s for s in _SENTENCE_END.split(text) if agrees_to(s) is None]
        if draft.decision is not Decision.REFUSES:
            draft = replace(draft, decision=Decision.UNDECIDED)
        text = " ".join(answer)
    agrees = draft.decision not in (Decision.REFUSES, Decision.UNDECIDED)
    plain = text.replace("\u2019", "'")
    offered = just_offered(lines)
    in_words = agrees_to(text, offered)
    recall = _recall(draft.recall, lines)
    if (
        not (text or recall)
        or (agrees and draft.decision not in direction.may_accept)
        or (in_words is not None and not in_words & direction.may_accept)
        or _WRONG_SCENE.search(plain)
        or _NEVER_SAYS.search(plain)
    ):
        return ReplyDraft(safe_line(direction, turn), Decision.REFUSES)
    kept = [
        sentence
        for sentence in _SENTENCE_END.split(text)
        # Asked what was promised, the model's "not that I recall" would contradict it.
        if sentence
        and not (recall and draft.recall not in promises.ids(lines))
        and promises.supported(sentence, lines)
        and not (recall and promises.is_claim(sentence))  # Code says it instead.
    ]
    if not kept and not recall:
        return ReplyDraft(_MEMORY_SLIPS[turn // 2 % len(_MEMORY_SLIPS)], Decision.UNDECIDED)
    text = " ".join(kept)
    if not kept or (in_words and agrees_to(text, offered) is None):
        # What she agreed with was never spoken, so she has not agreed.
        return ReplyDraft(_fit([recall, *kept] if recall else kept), Decision.UNDECIDED)
    text = _fit([recall, *kept]) if recall else text
    # Her words are what the student heard, so if they name a wash, they count. A vague
    # "that sounds nice" is enough to stop her agreeing too soon, but not to record consent.
    named = _names_what_she_agrees_to(" ".join(kept))
    if named and draft.decision not in named and len(named) == 1:
        return ReplyDraft(text, *named)
    return ReplyDraft(text, draft.decision)
