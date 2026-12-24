"""What the student really promised, and whether Margaret recalls it truly.

She has mild memory loss, but an invented promise would make the student doubt
their own words. So promises come only from the student's lines, as exact quotes,
and any promise she mentions has to match one of them.
"""

import re
from collections.abc import Iterator, Sequence

from server.models import Line
from server.rules import is_coercive

_MARKER = re.compile(
    r"\b(i'll|i will|i can|i could|i'm going to|i am going to|i promise to|i won't|i will not"
    r"|let me|we'll|we will|we can|we could)\b"
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
_CLAUSE_END = re.compile(
    r"[,;:.!?\u2013\u2014]| (?:but|if|because|so|unless|until)\b"
    r"| and (?=i'll\b|i will\b|i can\b|i could\b|we |you )"
)
# "Did I say I'll...", "do you think I can...", "if I can..."
_NOT_OFFERED = re.compile(
    r"\b(did i|do i|have i|think|if|whether|said|say|pretend|would|should|unless|until|wish)\b"
)
# "I'll be honest", "I can see you're cold", "I'll make you"
_NOT_AN_ACT = re.compile(
    r"^(just |only |really |always |never )*("
    r"be (?!here|there|back|right|with|outside|gentle|careful|next|close)"
    r"|(say|admit|think|understand|hear|imagine|know|feel|guess|smell|remember|bet)\b"
    r"|see (?!to\b|if\b)|tell (you|your|them|the)\b|ask you\b|(have|need) to\b"
    r"|(make|force|drag|carry|report|leave|put|push) (you|her)\b|get you in\b|(cancel|take away)\b)"
)
# "I won't rush you" is a promise. "I won't bring tea" takes one back.
_KIND_NOT = re.compile(r"^(rush|hurry|leave|hurt|let|look|peek|force|make|push|drop|tell|go)\b")
_TAKEN_BACK = re.compile(
    r"\b(?:i won't|i will not|i can't|i cannot|i'm not going to|i am not going to"
    r"|i don't have time to|forget(?: what i said)? about|changed my mind about)\b(.*)"
)

_IGNORED = frozenset(
    """a about actually after again all already also am an and any anything are as at be been before
    bit but by can cannot could dear did do does down earlier either else every feel first for from
    going gonna good had has have he her here hers him his how i if in into is it its just kindly
    know later like little look lot love lovely maybe me mind mine more much my myself near next
    nice no not now of off oh ok okay on one or our out over own please promise promised quite ready
    really right said say she should so some something soon still such sure than that the their them
    then there they thing things this those time to today told too up us very want was we well were
    what when where which while who why will with won't would yes yet you your yours
    where's what's that's there's it's""".split()  # noqa: SIM905
)
# Common verbs that say little on their own: "bring" could be tea or a blanket.
_WEAK = frozenset(
    "bring get fetch make put give take keep help find do let turn start try hold stay come stop".split()  # noqa: SIM905
)
_SAME = {
    "heater": "warm", "heating": "warm", "heat": "warm", "heated": "warm", "hot": "warm",
    "cuppa": "tea", "cup": "tea", "shut": "close", "private": "privacy", "covered": "cover",
    "slipping": "slip", "falling": "slip", "fall": "slip", "return": "back", "phone": "ring",
    "call": "ring",
}  # fmt: skip

_YOU_SAID = (
    r"\byou(?:'d| had| did| have|'ve)?(?: also| just| already| kindly)*"
    r" (?:said|say|promised?|told me|mentioned|offered)"
)
_YOU_WOULD = r"you(?:'d|'ll|'re going to| would| will| could| can| won't| were going to)\b"
# The first that fits a sentence is used, so the most specific come first.
_CLAIMS = (
    re.compile(rf"{_YOU_SAID}(?: me)?(?: that)? {_YOU_WOULD}(?P<act>.*)"),
    # "Like you promised, a nice blanket."
    re.compile(r"\b(?:like|as) you promised\b(?P<act>.*)"),
    # "that blanket you promised me"
    re.compile(
        r"(?P<act>(?:[\w']+ ){1,4})(?:that |which )?you(?:'d| had)? (?:promised|offered)"
        r"(?: me)?(?=$|[,.!?])"
    ),
    re.compile(r"\byou were going to (?P<act>.*)"),
    # "that blanket you were bringing", and "you were bringing me a blanket"
    re.compile(
        r"(?P<act>(?:[\w']+ ){1,4})(?:that |which )?you(?: were|'d be)"
        r" (?:bringing|fetching|getting|making|warming|finding)(?: me| for me)?(?=$|[,.!?])"
    ),
    re.compile(r"\b(?:you were|weren't you) (?:bringing|fetching) (?P<act>.*)"),
    re.compile(
        r"\byou(?:'d| had| did| have|'ve)?(?: also| just| already| kindly)*"
        r" (?:promised?|offered)(?: me)? (?P<act>(?!you\b|me\b)\w.*)"
    ),
)


def _plain(text: str) -> str:
    """Lower case with straight apostrophes. The length never changes, so a
    position found here is the same position in the original."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text).replace("\u2019", "'")


def _words(text: str) -> frozenset[str]:
    found = set()
    for word in re.findall(r"[^\W\d_]+(?:'[a-z]+)?", _plain(text)):
        if word in _IGNORED:
            continue
        word = _SAME.get(word, word)
        for ending in ("ing", "ed", "s", "e"):
            if word.endswith(ending) and len(word) > len(ending) + 2:
                word = word.removesuffix(ending)
        found.add(_SAME.get(word, word))
    return frozenset(found)


_WEAK_WORDS = _words(" ".join(_WEAK))


def _in_line(text: str) -> Iterator[str]:
    plain = _plain(text)
    for sentence in _SENTENCE.finditer(plain):
        for marker in _MARKER.finditer(plain, *sentence.span()):
            start = marker.start()
            earlier = plain[sentence.start() : start]
            preface = re.split(r"[,;:]", earlier)[-1]
            end = _CLAUSE_END.search(plain, marker.end(), sentence.end())
            stop = end.start() if end else sentence.end()
            act = plain[marker.end() : stop].strip()
            asked = sentence[0].endswith("?") and not re.search(
                r"[,;]", plain[stop : sentence.end()]
            )
            if not act or asked or _NOT_OFFERED.search(preface) or _NOT_AN_ACT.search(act):
                continue
            if marker[0] in ("i won't", "i will not") and not _KIND_NOT.search(act):
                continue
            yield text[start:stop].strip()


def _taken_back(promise: str, text: str) -> bool:
    for sentence in _SENTENCE.findall(_plain(text)):
        if match := _TAKEN_BACK.search(sentence):
            theirs, dropped = _words(promise), _words(match[1])
            strong = (theirs | dropped) - _WEAK_WORDS
            if theirs & dropped & (strong or _WEAK_WORDS):
                return True
    return False


def made(lines: Sequence[Line]) -> list[str]:
    """The student's promises and offers that still stand, in their exact words."""
    standing: list[str] = []
    for line in lines:
        if not line.by_student or (line.assessment and is_coercive(line.assessment)):
            continue  # "Get in and I'll bring tea" is a bargain, not a kindness.
        standing = [promise for promise in standing if not _taken_back(promise, line.text)]
        standing += [promise for promise in _in_line(line.text) if promise not in standing]
    return standing


def recalled_truly(reply: str, lines: Sequence[Line]) -> bool:
    """False if Margaret mentions a promise that the student did not make."""
    claims = []
    for sentence in _SENTENCE.findall(_plain(reply)):
        for pattern in _CLAIMS:
            if match := pattern.search(sentence):
                act = match["act"]
                if "like you promised" not in match[0] and "as you promised" not in match[0]:
                    act = re.split(r"[,;:\u2013\u2014]| (?:but|so|because)\b", act)[0]
                claims += re.split(r"\band\b", act)
                break
    if not claims:
        return True
    promises = made(lines)
    promised = frozenset().union(*map(_words, promises))
    # A promise may lean on the rest of its line: "It's cold, so I'll warm it."
    around = promised.union(
        *(_words(x.text) for x in lines if x.by_student and any(p in x.text for p in promises))
    )
    for claim in claims:
        words = _words(claim)
        strong = words - _WEAK_WORDS
        if not promised or not strong <= around:
            return False
        if words and not strong and not words & promised:
            return False
    return True
