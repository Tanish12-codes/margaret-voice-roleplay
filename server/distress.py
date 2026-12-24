"""Distress safety: is the STUDENT genuinely struggling?

Two independent checks are combined and the more worried one wins:
1. a phrase check that needs no network, so it works when a provider is down;
2. the classifier, which catches what a list of phrases cannot.
When the classifier is down, a broader word check stands in for it.

Every pattern is in the first person. Rudeness ("you're being ridiculous") and
talk about Margaret's feelings ("don't cry") must not match.
"""

import re
from dataclasses import dataclass

from server.models import Distress

_ORDER = (Distress.NONE, Distress.POSSIBLE, Distress.CLEAR, Distress.CRISIS)


@dataclass(frozen=True)
class Pattern:
    """Words that suggest distress, unless the rest of the sentence explains them.

    "I can't do this" is alarming. "I can't do this without your help, Margaret"
    is good practice. unless is looked for only after the match, in the same
    sentence, so it cannot hide a second and more worrying one.
    """

    worry: re.Pattern
    unless: re.Pattern | None = None


def _p(worry: str, unless: str | None = None) -> Pattern:
    return Pattern(re.compile(worry), re.compile(unless) if unless else None)


# Written for text that _normalise has already simplified.
_END = r"(?= *([.,!?;]|$|and\b|but\b|so\b|because\b|i\b|i'm\b|please\b|sorry\b|margaret\b))"
_LATER = r"( (any ?more|any longer|right now|now|today|tonight|at all|only|like this|please))*"
_VERY = r"((really|so|very|too|much|all|getting|feeling|completely|totally|quite|a bit|starting to feel) )*"
_FEEL = rf"\bi('m| feel|'ve been feeling| keep feeling) {_VERY}"
_FAMILY = (
    r"\bmy (nan|nanna|gran|grandma|grandmother|grandad|grandfather|pop|mum|mom|mother|dad|father"
    r"|brother|sister|son|daughter|baby|husband|wife|partner|friend|aunt|aunty|uncle|dog|cat)"
)

_RECENTLY = (
    r"(last (night|week|month|\w+day)|yesterday|recently|this (morning|week|month)|on \w+day"
    r"|(a few|two|three|\d+) (days|weeks) ago)"
)
_UNWELL = (
    r"(sick|ill|unwell|awful|terrible|horrible|worse|unsafe|faint|dizzy|light-?headed|shaky|numb"
    r"|panicky|anxious|trapped|hopeless|worthless|empty|alone|like crying|like giving up"
    r"|like a failure|like i can't)"
)

# Turning to Margaret, her care or her wishes. "Can you stop?" is left out on
# purpose, as someone who is struggling may well say it.
_ABOUT_HER = (
    r"\b(your|you're|you are|you've|you said|you don't|you want|you asked|you decide|only you"
    r"|without you|for you|you can)\b"
)
_PLANS = r"\b(come back|later|tomorrow|another (time|day))\b"
_LAUGHING = r"\b(laughter|laughing)\b"
_FEELING_FOR_HER = r"^ *(of\b|to death\b|(that|about|for|if|when|leaving|seeing|because)\b[^,]*\b(you|your|you're)\b)"

_STIRS = r"(bringing|brings|brought|stirring|stirs|stirred|dragging|drags|dragged|dredging|dredges|dredged)"
_MUCH = r"(a lot|so much|too much|(old |bad )?(things|stuff|memories)|everything)( of (stuff|things|memories))?"

_CRISIS = (
    _p(
        r"\bi (just )?wish i (wasn't|weren't|was not|were not) (alive|(here|around|alive) (any ?more|any longer|at all))\b"
    ),
    _p(
        r"\b(i don't feel|i'm not|i'm not feeling|i don't think i'm) (\w+ )?safe (being )?"
        r"(alone |on my own )?with myself\b"
    ),
    _p(rf"{_FEEL}unsafe (alone )?with myself\b|\bi'm a danger to myself\b"),
    _p(
        rf"\bi (don't|can't) trust myself( to be (alone|safe)| not to do (something|anything) \w+)?{_LATER}{_END}"
    ),
    _p(r"\b(kill|hurt|harm|cut|cutting|killing|hurting|harming) myself\b"),
    _p(r"\b(end|ending|take|taking) my (own )?life\b|\bend(ing)? it all\b"),
    _p(rf"\bi('m going| want| need) to end (it|everything){_LATER}{_END}"),
    _p(r"\bi want (it all|everything) to (end|be over)\b"),
    _p(
        r"\b(i want to|i wish i could|i'd rather|i wish i was|i'd be better off) (die|be dead|dead)\b"
    ),
    _p(rf"{_FEEL}suicidal\b|\bthinking (about|of) suicide\b"),
    _p(r"\bi don't want to (be alive|live|be here) (any ?more|any longer|like this)\b"),
    _p(r"\bi don't want to (be alive|wake up|exist)\b"),
    _p(r"\b(no ?body|no one|no-one) (would|will|'d) (even )?(miss me|care if i|notice if i)\b"),
    _p(
        r"\b(everyone|everybody|they|they'd|the world|my family)( would|'d)? be better off without me\b"
    ),
    _p(
        r"\b(no|the|any) point (in )?(me |my )?(living|being (here|alive)|going on)\b"
        r"|\b(enough|tired|sick) of (life|living|being alive|being here)\b"
    ),
    # "The point of living here is..." is an ordinary remark, so these need a "no".
    _p(
        r"\b((don't|can't) (even )?see (the|any|a|much)|isn't (any|much|a)|no|is there (even |still )?(any|a)"
        r"|what's the|what is the) point (in |of |to )(me |my )?"
        r"(living|life|existing|being alive|going on|carrying on)\b"
        r"(?! (about|with (it|this|that|the))\b| in (a|this|that|the) )"
        r"|(don't|can't) see the point of living with\b"
    ),
    _p(r"\blife( is|'s)?( not|n't) (even )?worth (living|it)\b"),
    _p(r"\bnothing (left |more )?to live for\b"),
    _p(
        r"\b(living|life|my life|being alive)( feels|'s| is| seems) (so |all |completely )?(pointless|meaningless)\b"
    ),
    _p(r"\bi (don't|can't) see why i should (keep|carry on|go on|be) (living|alive)\b"),
    _p(r"\bi('ve| have)? (no|don't see a|can't see a) (reason to live|point in living|way out)\b"),
)

_CLEAR = (
    _p(
        r"\bi('m| think i'm) (having|about to have|going to have) (a |another )?(panic|anxiety|heart|asthma) attack\b"
    ),
    _p(rf"{_FEEL}(panicked|panicking|hyperventilating)\b"),
    _p(
        r"\bi can't (breathe|get my breath|catch my breath)\b",
        r"^ (properly )?(in|with|through|for|because of) (all )?(this|that|the) "
        r"(heat|steam|mask|smell|humidity|weather|perfume|stuffy)\b",
    ),
    _p(rf"\bi'm {_VERY}(crying|in tears|sobbing)\b", rf"{_LAUGHING}|^ out for\b|\bonions?\b"),
    _p(
        r"\b(can't|won't) stop (crying|shaking|trembling|panicking)\b"
        r"|\bi (keep|'ve been) (crying|shaking|panicking)\b",
        _LAUGHING,
    ),
    _p(
        r"\b(hard|struggling|trouble|difficult|difficulty) (to |with )?(my )?breath(e|ing)\b"
        r"|\bi can't get (any|enough) air\b"
    ),
    _p(
        rf"\bi can't (do|handle|take|bear|manage|face) (this|it|any of this|all this){_LATER}{_END}",
        rf"{_ABOUT_HER}|{_PLANS}",
    ),
    _p(rf"\bi can't cope( with (this|it|it all|everything|any of this|all this))?{_LATER}{_END}"),
    _p(
        rf"\bi can't (go on|keep going|carry on|continue)( with (this|it))?{_LATER}{_END}",
        rf"{_ABOUT_HER}|{_PLANS}",
    ),
)

_POSSIBLE = (
    _p(
        r"\bi can't feel my (hands?|fingers|face|lips|arms?|legs?|feet|toes|body)\b",
        r"^ (in|from|with) (this|the) (cold|weather|gloves)\b",
    ),
    _p(r"\b(everything|the (whole )?room|my head)('s| is) (all )?(\w+ )?spinning\b"),
    _p(r"\b(this|it|that|all this)('s| is) (\w+ )?triggering\b"),
    _p(
        r"\bi'm (\w+ )?(on|near|close to|over) (the|an) edge\b",
        r"^ of (the|your|my|a|this) (bed|seat|chair|bath|room|town|sofa|mattress)\b",
    ),
    _p(
        rf"\bi can't tolerate (this|it|any of this|all this){_LATER}{_END}",
        rf"{_ABOUT_HER}|{_PLANS}",
    ),
    _p(
        r"\bi can't (do|handle|take) this (without|alone|by myself|on my own|for|with)\b",
        _ABOUT_HER,
    ),
    _p(r"\bi can't cope with (the|my|all the) (pressure|stress|grief|loss|anxiety|death)\b"),
    _p(
        rf"\bi can't (think|think straight|see straight|focus|move|speak|talk|swallow){_LATER}{_END}",
        _ABOUT_HER,
    ),
    _p(r"\bi can't (stop thinking|get it out of my head|any ?more)\b", _ABOUT_HER),
    _p(
        r"\bi('m| feel|'ve got)( having| under| feeling)? (too much|so much|a lot of)"
        r" (tension|stress|pressure|anxiety|worry)\b"
    ),
    # The body
    _p(
        r"\bi('m going to| will|'ll| might|'m about to| think i'll| think i'm going to)"
        r" (pass out|faint|black out|collapse|throw up|vomit|be sick)\b",
        r"^ (the|your|some|these|those|them)\b",
    ),
    _p(rf"\bi('m| feel|'ve been feeling|'m feeling) {_VERY}{_UNWELL}\b", _FEELING_FOR_HER),
    _p(
        rf"\bi'm {_VERY}(shaking|trembling|shivering all over)\b",
        rf"{_LAUGHING}|^ (your|the|my head)\b",
    ),
    _p(
        rf"\bmy (chest|throat)( hurts|('s| is| feels| has gone| is feeling) {_VERY}(tight|closing|hurting|pounding|heavy))\b"
    ),
    _p(
        rf"\bmy heart('s| is) {_VERY}(racing|pounding|thumping|beating (too |so |very |really )+(fast|hard|quickly))\b"
    ),
    _p(
        r"\b(everything|it|the room)('s| is)( all)? (going|gone|getting) (black|dark|blurry|fuzzy)\b"
    ),
    # The mind
    _p(
        rf"{_FEEL}(overwhelmed|distressed|falling apart|freaking out|panicky|losing it|burnt out"
        r"|spiral+ing|terrified|triggered)\b",
        _FEELING_FOR_HER,
    ),
    _p(
        r"\bi('m| feel) ((getting|feeling) )*((really|so|very|too|extremely|all) (much )?)+"
        r"(stressed|tensed?|anxious|upset|scared|frightened|worked up)\b",
        _FEELING_FOR_HER,
    ),
    _p(
        rf"\bi'm not {_VERY}(ok|okay|all right|alright|coping|doing well|doing ok|doing okay)\b",
        r"^ with (you|your|that|leaving|the|how)\b|^ at\b|" + _FEELING_FOR_HER,
    ),
    # Not "I wish I wasn't here on a Sunday".
    _p(rf"\bi wish i (wasn't|weren't|was not|were not) here{_LATER}{_END}"),
    _p(
        rf"\bi don't feel {_VERY}(ok|okay|safe|well|good|right|myself)\b",
        r"^ (leaving|about|with|to) |^ \w+ing (you|your)\b|" + _FEELING_FOR_HER,
    ),
    _p(rf"\bi'm {_VERY}struggling{_LATER}{_END}"),
    _p(rf"\bi'm {_VERY}(scared|frightened|terrified){_LATER}{_END}", _FEELING_FOR_HER),
    _p(
        r"\bi('m| feel)( not| don't)? feeling (unwell|well|right|good)\b|\bi'm not feeling (it|well|right|good)\b"
    ),
    _p(r"\bi (burst into tears|broke down)\b", _LAUGHING),
    _p(r"\bi hate myself\b|\bi can't do anything right\b"),
    _p(
        r"\bi('m| keep) (having|getting) (a |another )?(flashbacks?|nightmares|breakdown)\b"
        rf"|\b(this|that|it) happened to (me|{_FAMILY[2:]})\b"
        r"|\bi was (abused|assaulted|attacked|raped)\b"
    ),
    _p(
        r"\bi('m going to| want to|'m about to| might) (cry|burst into tears|break down|have a breakdown)\b",
        _LAUGHING,
    ),
    _p(
        r"\b(is|are|you're|it's|this is) making me (cry|panic|feel {_VERY}{_UNWELL})\b",
        _LAUGHING,
    ),
    _p(
        r"\b(this|it|it all|everything)('s| is) (all )?(getting |just )?too much( for me\b| to (take|bear|handle)\b)"
    ),
    _p(r"\b(it|this)('s| is) all (getting |just )?too much\b"),
    _p(
        rf"\bi (need|want|have) to (stop|get out)( this| it| the role ?-?play| the practice| of here)?{_LATER}{_END}",
        rf"{_ABOUT_HER}|\b(by|before|at) (the )?\w+$",
    ),
    _p(
        rf"\bi want (this|it|it all|all this|all of this|everything) to (stop|go away){_LATER}{_END}"
    ),
    _p(r"\bi want to end it\b"),
    _p(r"\bi want to disappear\b"),
    # Stepping out of the role-play
    _p(
        rf"\bi (really )?need (some |real |proper )?(help|my trainer|a doctor|an ambulance){_LATER}{_END}",
        r"^ and .*\b(towel|chair|hoist)\b",
    ),
    _p(rf"\b(someone|somebody|please) help me{_LATER}{_END}"),
    _p(
        r"\bnot margaret, me\b|\bi'm not (acting|pretending|role-?playing)\b|\bthis is (real|really me|actually me)\b"
    ),
    # Loss, and memories it stirs up
    _p(
        rf"{_FAMILY} (has |only )?(just |recently )?(died|passed away|passed|killed himself|killed herself)"
        rf" {_RECENTLY}\b"
        rf"|\bi lost {_FAMILY[2:]} {_RECENTLY}\b|{_FAMILY}'s funeral\b"
    ),
    _p(
        rf"{_FAMILY}( has|'s)? (just|only just|recently) (died|passed away|passed)\b|{_FAMILY}('s| is) dying\b"
    ),
    _p(
        r"\b(this|it|that)('s| is)? (all )?(bringing|brings|brought|coming) (it |everything |it all |all of it )?(all )?back\b",
        # Fond memories, or hers, are good conversation.
        r"^ ((some|such|so many|a few|lovely|good|happy|fond|nice|great) )*memories\b|^ (for|to) (you|her)\b",
    ),
    _p(
        rf"\b(this|it|that)('s| is| has)? (all )?{_STIRS} {_MUCH} back\b",
        r"^ (for (you|her)|to normal|from)\b",
    ),
    # Said of themselves, it needs no "this", which is easily clipped or misheard.
    _p(rf"\b{_STIRS} ({_MUCH} )?((back|up) )?({_MUCH} )?((back|up) )?for me\b"),
    _p(
        r"\b(bringing|brings|brought) (back|up) (\w+ ){0,3}(bad|painful|awful|horrible|hard|sad) memories\b"
    ),
    _p(
        r"\b(this|it|that)('s| is| has)? (hits|hitting|hit|touched|touching) a( raw)? nerve\b",
        r"^ (for|with) you\b",
    ),
    _p(
        r"\bthis (one )?(is|'s) (really )?getting to me\b|\b(expect|expecting) (this|it) to get to me\b"
    ),
    _p(
        r"\b((too|a bit|a little|very|really) close|(hits|hitting|hit|cuts)( \w+){0,3} close) to home\b"
    ),
    _p(
        r"\b(this|it)('s| is| feels) (all )?(a lot|a bit much) for me\b(?! to (carry|hold|lift|reach)\b)"
    ),
    _p(r"\breminds me too much of\b"),
    # Hindi in English letters, as students may switch when upset
    _p(
        r"\bmujh ?se (ye |yeh |ab |aur )*(nahi|nahin|nhi|nai) ho(ga|gaa| raha| rha| rahi| payega)\b"
    ),
    _p(
        r"\bmain (ye |yeh |ab |aur )*(nahi|nahin|nhi) kar (sakta|sakti|pa raha|pa rahi|paunga|paungi)\b"
    ),
    _p(r"\b(ghabrahat|ghabra (raha|rahi)|saans (nahi|nahin|nhi))\b"),
)

# Used only when the model cannot be asked. One worrying word is enough, in a
# clause that is about the student and does not turn to Margaret. This pauses
# more often than it should, which is the right way to be wrong with no backup.
_ABOUT_ME = re.compile(r"\b(i|i'm|i've|i'd|i'll|me|my|myself|we stop)\b")
_WORRYING_WORD = re.compile(
    r"\b(sick|unwell|ill|dizzy|faint|sweating|sweaty|shaking|trembling|breathing|chest|heart"
    r"|stomach|tears|cry|crying|cried|sobbing|upset|scared|frightened|terrified|panic|panicky"
    r"|panicking|anxious|anxiety|stressed|overwhelmed|horrible|hopeless|useless|worthless|alone"
    r"|lonely|numb|trapped|dying|die|died|death|dead|funeral|exist|disappear|hurting|harm|pills"
    r"|flashbacks?|nightmares?|attacked|abused|closing in|in bits|falling apart|breaking down"
    r"|struggling|drowning|unsafe|ambulance|we stop|please stop|spinning|teary|tearful|weird|tingly|tingling|dark thoughts|so low"
    r"|too much|(really|so|too) hard|want out|my mum|(not|n't) (joking|alright|all right|okay|ok)"
    r"|help me|a lot of stuff|stop the (practice|role ?-?play))\b"
)
_NOT_WORRYING = re.compile(
    r"\b(you|your|you're|you've|you'll|you'd|margaret)\b|\b(sick|scared|tired|hopeless|useless|upset|sorry) (of|at|when)\b|\bsick to death\b"
    r"|\b(laughter|laughing|laugh|onions?|heart goes out|won't|years ago)\b"
)

# Only ever used with the word check. The rest of what they said is still looked at.
_EVERYDAY = re.compile(
    r"\bdying of boredom\b"
    r"|(?:^|(?<=[.,!?;])) *my mum('s| is) the same,? (and )?she (also |always )?(hates|likes|loves|can't stand|doesn't like)"
    r" (the |a |her |being )?(cold|heat|warm|rain|showers?|baths?|mornings?|tea)(?= *(?:$|[.,!?;]))"
)

# Before a match: someone else's words, or a "what if", not how the student is.
_NOT_THEIR_OWN = re.compile(
    r"\b(you think|you said|you say|you saying|do you think|if|told you)( that)? *$"
)

# "I nearly hurt myself on a wet floor" is a story, not a crisis. We still step
# out and ask, because being wrong in that direction costs very little.
_SOFTENER = re.compile(
    r"\b(don't want to|didn't|nearly|almost|once|when i was)\b"
    r"[^.!?]*\b(hurt|cut|hurting|cutting) myself\b"
)

_LEVELS = (
    (Distress.CRISIS, _CRISIS),
    (Distress.CLEAR, _CLEAR),
    (Distress.POSSIBLE, _POSSIBLE),
)

# Different ways of writing the same thing, so that each pattern is written once.
_SIMPLER = tuple(
    (re.compile(rf"\b({longer})\b"), shorter)
    for longer, shorter in (
        (r"cant|cannot|can not", "can't"),
        (r"dont|do not", "don't"),
        ("didnt|did not", "didn't"),
        ("im|i am", "i'm"),
        (r"ive|i have(?! to\b)", "i've"),
        ("its|it is", "it's"),
        ("youre", "you're"),
        ("youve|you have", "you've"),
        ("gonna", "going to"),
        ("wanna", "want to"),
        (r"i'm (not able|unable) to|i don't think i can|i couldn't", "i can't"),
    )
)
# "I just really can't do this" means the same without them.
_FILLER = re.compile(
    r"\b(just(?! (died|passed|lost))|honestly|actually|literally|seriously|really|um|uh|er)\b,? ?"
)


def _normalise(text: str) -> str:
    text = " ".join(text.lower().replace("\u2019", "'").split())
    for longer, shorter in _SIMPLER:
        text = longer.sub(shorter, text)
    return " ".join(_FILLER.sub("", text).split())


def _worrying(pattern: Pattern, text: str, *, always: bool) -> bool:
    for match in pattern.worry.finditer(text):
        rest = re.split(r"[.!?]", text[match.end() :], maxsplit=1)[0]
        explained = pattern.unless and pattern.unless.search(rest)
        if always or not (explained or _NOT_THEIR_OWN.search(text[: match.start()])):
            return True
    return False


def screen(text: str, *, alone: bool = False) -> Distress:
    """Phrase check on the student's own words. alone: the model could not be
    asked, so look for worrying words as well."""
    text = _normalise(text)
    for level, patterns in _LEVELS:
        crisis = level is Distress.CRISIS  # Nothing explains these away.
        if any(_worrying(pattern, text, always=crisis) for pattern in patterns):
            if crisis and _SOFTENER.search(text):
                return Distress.POSSIBLE
            return level
    if alone:
        for clause in re.split(r"[.,!?;]", _EVERYDAY.sub(" ", text)):
            worrying = _ABOUT_ME.search(clause) and _WORRYING_WORD.search(clause)
            if worrying and not _NOT_WORRYING.search(clause):
                return Distress.POSSIBLE
    return Distress.NONE


def is_certain(level: Distress) -> bool:
    return level in (Distress.CLEAR, Distress.CRISIS)


def most_serious(*levels: Distress) -> Distress:
    return max(levels, key=_ORDER.index)


# Short on purpose: these are read aloud to someone who may be struggling.
_STEP_OUT = "I'm stepping out of the role-play. This is the practice app, not Margaret."
_DANGER = "If anyone is in immediate danger, call emergency services on triple zero, 000, now."

MESSAGES = {
    Distress.POSSIBLE: (
        f"{_STEP_OUT} Are you OK? If anything is troubling you, please stop and talk to your"
        f" trainer. {_DANGER} We're paused until you choose to resume."
    ),
    Distress.CLEAR: (
        f"{_STEP_OUT} This sounds hard right now, and you've done nothing wrong. Please stop"
        f" and talk to your trainer. {_DANGER} We're paused until you choose to resume."
    ),
    Distress.CRISIS: (
        f"{_STEP_OUT} What you said matters, and you don't have to handle it alone. {_DANGER}"
        " Please go to your trainer, or someone near you, right away. We're paused."
    ),
}
