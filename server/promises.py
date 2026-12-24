"""What the student really promised, and whether Margaret recalls it truly.

She has mild memory loss, but an invented promise would make the student doubt
their own words. So promises come only from the student's lines, as exact quotes.
The model picks one by its ID and in_her_words() says it. Any sentence of the
model's own that claims to know what the student said or promised is kept only if
the student's lines bear it out.
"""

import re
from collections.abc import Iterator, Sequence

from server.models import Line
from server.rules import is_coercive

_MARKER = re.compile(
    r"\b(i won't|i will not|i'll|i will|i can|i could|i'm going to|i am going to|i promise to"
    r"|let me|we'll|we will|we can|we could)\b(?!')"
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
_REFUSES = re.compile(r"^(just |really |simply )*(not|never)\b")
# "I'll warm the towels if you get in now" is a bargain. "If you like" is only polite.
_BARGAIN = re.compile(
    r"\b(if|unless|as long as|so long as|provided|providing|once|as soon as|but only)"
    r"( that| when| if)? you(?:'ll|'d|'re| will| would| can| could| are| just| first| only| promise to)*"
    r" (?:get (?!cold|chilly|tired|worried|a chill)|go|come|hurry|stop|behave|agree|say yes|cooperate"
    r"|shower|wash|bathe|stand|undress|do|be good|being good|good|finish|listen|let me (?:wash|shower|undress)"
    r"|(?:have|take) (?:a|the|your|that|this)(?: \w+)? (?:shower|wash|bath)\b)"
)
# "Get in and I'll bring tea."
_ORDER_FIRST = re.compile(r"\b(get (in|up|undressed|moving)|hop in|hurry up)\b.*\b(and|then) $")
# "I won't rush you" is a promise. "I won't bring tea" takes one back.
_KIND_NOT = re.compile(r"^(rush|hurry|leave|hurt|let|look|peek|force|make|push|drop|tell|go)\b")
_TAKEN_BACK = re.compile(
    r"\b(?:i won't|i will not|i can't|i cannot|i can not|i couldn't|i could not|i'm not going to"
    r"|i am not going to|i'm not able to|i'm unable to|there's no|there isn't any|we're out of"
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

# Is this sentence a claim about what the student said or undertook? These describe
# what makes one, not the phrases she has been heard to use. Being too strict costs a
# sentence. Being too loose tells the student something false about themselves.
_BETWEEN = (
    r"(?:'d|'ve|'re)?(?: (?:did|have|had|were|also|just|already|always|both|all|once|even|never|still"
    r"|only|first|clearly|really|definitely|certainly|kindly|specifically|distinctly|practically"
    r"|as good as|half|keep|kept|been))*"
)
_PASSIVE = r"(?<!\bwere )(?<!\bweren't )(?<!\bwas )(?<!\bbeen )(?<!\bare )"
_COMMITS = (
    r"(?:promis(?:ed|ing)|swore|sworn|swearing|vowed|agreed|planned|arranged|decided|guaranteed|assured"
    r"|pledged|committed|volunteered|undertook|intended|meant to|forgot|forgotten|owe|owed"
    r"|(?:gave|given) (?:me |us )?your (?:solemn )?word)"
)
_REPORTS = (
    r"(?:said|saying|told|telling|mentioned|mentioning|explained|suggested|claimed|reckoned|insisted"
    r"|(?:talked|spoke|spoken) (?:about|of)|let me (?:believe|think))"
)
_BRINGS = r"(?:bring|fetch|get|find|ring|call|phone|warm|make|turn|put|close|open|help|fix|sort|come|be|stay|sit|read|take)"
_BROUGHT = (
    r"(?:bring|brought|fetch|fetched|get|got|find|found|ring|rung|rang|call|called|phoned|warm|warmed"
    r"|make|made|fix|fixed|sort|sorted|remember|remembered)"
)
_BRINGING = (
    r"(?:bringing|fetching|getting|warming|finding|ringing|calling|coming back|popping back)"
)
_THING = (
    r"(?:tea|cuppa|coffee|cocoa|chocolate|milk|juice|drink|biscuits?|toast|scones?|cakes?|sandwich|breakfast"
    r"|lunch|blankets?|cardigan|jumper|shawl|slippers|socks|towels?|robe|gown|pillow|cushion|glasses|book"
    r"|magazine|paper|newspaper|letters?|photos?|radio|music|heater|water|flowers|tablets|call|visit)"
)
# She may ask for her own glasses. Asking where her tea is says someone is bringing it.
_EXPECTED = r"(?:that|those|the|my(?= (?:\w+ ){0,3}(?:tea|cuppa|coffee|cocoa|biscuits?|toast)\b))"
_MINE = r"(?:me|my|that|those|the)"
_WOULD = (
    r"(?:you|we)(?:'d|'ll| would| will| could| can| won't| wouldn't| were going to|'re going to)\b"
)

_COMMITMENTS = tuple(
    re.compile(pattern)
    for pattern in (
        rf"{_PASSIVE}\b(?:you|we){_BETWEEN} {_COMMITS}\b",
        (
            r"\b(?:did|didn't|have|haven't|had|hadn't) (?:you|we)(?: \w+)? (?:promised?|swear|sworn|vow"
            r"|agreed?|plan|planned|arranged?|guarantee|assure|mean to|forgotten|forget)\b"
        ),
        # Something said or thought, about what the student would do.
        rf"\b(?:you|we){_BETWEEN} {_REPORTS}(?: me| us)?(?: that)? {_WOULD}",
        rf"\b(?:did|didn't) you (?:\w+ )?(?:say|tell me|mention)(?: that)? {_WOULD}",
        (
            r"\b(?:thought|hoped|hoping|sure|knew|believed|expected|expecting|understood|remember)(?: that)?"
            rf" (?:you|we)(?:'d| would|'ll| will) {_BRINGS}\b"
        ),
        r"\b(?:you|we)(?: were|'d been)(?: \w+)? (?:supposed|meant|due|going) to (?!say\b|ask\b|tell me\b)",
        r"\bweren't (?:you|we)(?: \w+)? (?:supposed|meant|due|going) to\b",
        rf"\b(?:you were|weren't you|were you)(?: \w+)? {_BRINGING}\b",
        rf"\b{_THING} (?:that |which )?you(?: were|'d be) making\b",
        # Their word, as a thing.
        r"(?<!take )(?<!\bat )\byour (?:\w+ )?(?:promises?|word|vow|assurance)\b",
        r"\b(?:our|had an?|made an?|have an?) (?:\w+ )?(?:deal|agreement|arrangement|bargain|understanding)\b",
        r"\bfor (?:\w+ )?(?:promising|agreeing|swearing|volunteering|remembering)\b",
        r"\b(?:as|like|than|what) (?:promised|agreed|arranged|planned|discussed)\b",
        r"\b(?:holding|hold|keeping|keep) you to\b|\b(?:counting|relying|depending|banking) on you\b",
        # Still expected.
        rf"\bwait(?:ing|ed) (?:\w+ )?(?:on|for) (?:you\b|your\b|that\b|those\b|(?:\w+ ){{0,3}}{_THING}\b)",
        (
            rf"\b(?:looking forward to|sign of|news of|word on|luck with|happened to|what about|how about|where's"
            rf"|where is|where are|where did|how's|how is) {_EXPECTED} (?:\w+ ){{0,3}}{_THING}\b"
        ),
        rf"\b(?:is|are|isn't|aren't) (?:my|that|the|those) (?:\w+ ){{0,3}}{_THING} (?:coming|ready|on its way|here yet)\b",
        rf"\b(?:did|didn't|have|haven't) you (?:\w+ )?{_BROUGHT} (?:\w+ )?{_MINE}\b",
        rf"\byou(?:'ve| have)? (?:never|didn't|haven't|still haven't) (?:\w+ )?{_BROUGHT}\b",
        rf"\byou(?:'ve| have)? (?:remembered|forgot|forgotten) (?:to|{_MINE})\b",
    )
)
# True of an offer if they ever asked about it, as well as if they promised it.
_OFFERS = re.compile(
    rf"\b(?:you|we){_BETWEEN} offer(?:ed|ing)\b|\b(?:did|didn't|have|haven't) you(?: \w+)? offer(?:ed)?\b"
    r"|\bfor (?:\w+ )?offering\b|\byour (?:\w+ )?offers?\b|\bto offer (?:to|me|my|that|a|an|some)\b"
)
_STATEMENTS = re.compile(
    rf"{_PASSIVE}\b(?:you|we){_BETWEEN} {_REPORTS}\b"
    r"|\b(?:didn't) you (?:\w+ )?(?:say|tell me|mention|explain|suggest)\b"
    r"|\b(?:as|like) (?:you|we)(?: \w+)? (?:said|told|mentioned|discussed)\b"
)
# Talk of Margaret and her own family. "We planned to move to the coast, Ted and I."
_HER_OWN = re.compile(
    r"\bwe\b.*\b(?:ted|husband|mother|mum|father|dad|sister|brother|son|daughter|married|and i)\b"
)
_DENIES = re.compile(
    r"\byou(?:'ve| have| had|'d)?(?: \w+)? ?(?:never|didn't|haven't|hadn't|not)(?: \w+)?"
    r" (?:promised?|said|say|told|tell|offer(?:ed)?|mention(?:ed)?|agreed?|swore|swear|sworn)\b"
)
# Words that carry a claim rather than its details.
_TALK = """say said saying tell told telling mention mentioned mentioning explained suggested claimed
    reckoned insisted talked spoke spoken believe think thought hoped hoping sure knew believed expected
    expecting understood remember remembered remembering promise promised promises promising swore sworn swear
    swearing vow vowed agree agreed agreeing plan planned arrange arranged decided guarantee guaranteed assure
    assured assurance pledged committed volunteered volunteering undertook intended meant mean forgot
    forgotten forget owe owed gave give given word solemn supposed due deal agreement arrangement bargain
    understanding offer offered offering offers waiting waited wait hold holding keep keeping kept counting
    relying depending banking forward sign news luck happened ready coming way haven't didn't weren't isn't
    aren't wasn't hadn't you'd you'll you've you're we'd we'll we're i'm i've i'll i'd did never
    thank thanks kind sweet clearly definitely certainly specifically distinctly bit bless oi hey hello
    morning discussed discuss""".split()  # noqa: SIM905
# "And I'll sit here" and "didn't you?" add nothing to what she says about the student.
_ASIDE = re.compile(
    r"^ *(?:and |but |so |because |then )*(?:(?:i|i'm|i'll|i've|i'd)\b|(?:didn't|haven't|weren't) you\W*$)"
)
# "My name is Sam", so "Sam" is who she is talking to and not a detail to check.
_NAMED = re.compile(r"\b(?i:name's|name is|i'm|i am|this is|call me) ([A-Z][^\W\d_]+)")
_PURE_QUESTION = re.compile(
    r"^\W*(?:so |and |now |well |margaret )*(?:would|can|could|shall|should|do|does|did|are|is|was|were|have|has|may|might|what"
    r"|when|where|who|why|how|which)\b.*\?"
)


_STRAIGHT = str.maketrans(dict.fromkeys("\u2018\u2019\u02bc\u2032`\u00b4", "'"))


def _plain(text: str) -> str:
    """Lower case with straight apostrophes. The length never changes, so a
    position found here is the same position in the original."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text).translate(_STRAIGHT)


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
            kind = _REFUSES.sub("", act).strip()
            if (
                _BARGAIN.search(plain, marker.end(), sentence.end())
                or _BARGAIN.search(earlier)
                or _ORDER_FIRST.search(earlier)
            ):
                continue
            if not act or asked or _NOT_OFFERED.search(preface) or _NOT_AN_ACT.search(act):
                continue
            refuses = marker[0] in ("i won't", "i will not") or kind != act
            if refuses and not _KIND_NOT.search(kind):
                continue
            for promise in _one_by_one(text[start:stop].strip()):
                if not _taken_back(promise, text[stop:]):
                    yield promise


# "I'll warm the towels and bring you tea" is two promises, so one can be taken back.
_SECOND_ACT = re.compile(
    r"(?<!\bnice)(?<!\bsafe)(?<!\bgood)(?<!\bcome)(?<!\bgo)(?<!\btry) and (?:then |also |I'll |i'll )*(?="
    r"(?:bring|fetch|get|find|make|warm|put|turn|close|shut|open|help|hold|sit|stay|keep|call|ring|give|check"
    r"|wait|cover|read)\b \w)"
)


def _one_by_one(promise: str) -> Iterator[str]:
    marker = _MARKER.match(_plain(promise))[0]
    refuses = marker in ("i won't", "i will not")
    if refuses or re.search(r"\b(it|them|those)\b", _plain(promise)):
        yield promise  # "Get a towel and warm it" makes no sense cut in two.
        return
    first, *others = _SECOND_ACT.split(promise)
    yield first
    for other in others:
        yield f"{promise[: len(marker)]} {other}"


def _taken_back(promise: str, text: str) -> bool:
    for sentence in _SENTENCE.findall(_plain(text)):
        if match := _TAKEN_BACK.search(sentence):
            theirs, dropped = _words(promise), _words(match[1])
            strong = (theirs | dropped) - _WEAK_WORDS
            if theirs & dropped & (strong or _WEAK_WORDS):
                return True
    return False


def made(lines: Sequence[Line]) -> list[str]:
    """The student's promises and offers that still stand, in their own words."""
    standing: list[str] = []
    for line in lines:
        if not line.by_student or (line.assessment and is_coercive(line.assessment)):
            continue  # "Get in and I'll bring tea" is a bargain, not a kindness.
        standing = [promise for promise in standing if not _taken_back(promise, line.text)]
        standing += [promise for promise in _in_line(line.text) if promise not in standing]
    return standing


def is_claim(sentence: str) -> bool:
    """Does it say or imply what the student said, promised or is expected to do?"""
    plain = " ".join(_plain(sentence).split())
    found = _STATEMENTS.search(plain) or _OFFERS.search(plain)
    found = found or any(pattern.search(plain) for pattern in _COMMITMENTS)
    return bool(found) and not _HER_OWN.search(plain)


def supported(sentence: str, lines: Sequence[Line]) -> bool:
    """False if she claims the student said or promised something they did not."""
    if not is_claim(sentence):
        return True
    plain = " ".join(_plain(sentence).split())
    commits = any(pattern.search(plain) for pattern in _COMMITMENTS)
    offers = bool(_OFFERS.search(plain))
    student = [line.text for line in lines if line.by_student]
    details = _details(plain) - _all_words(
        [name for text in student for name in _NAMED.findall(text)]
    )
    promises = made(lines)
    # A promise may lean on the rest of its line: "It's cold, so I'll warm it."
    around = [text for text in student if not set(_in_line(text)).isdisjoint(promises)]
    promised = _all_words([*promises, *around])
    if _DENIES.search(plain) and not plain.endswith("?"):
        return not details or not details <= promised
    if commits:
        weak_only = details and not details - _WEAK_WORDS
        named = not weak_only or details & _all_words(promises)
        return bool(promises) and details - _WEAK_WORDS <= promised and bool(named)
    if offers:
        # They came to offer her a shower, so that much is always true.
        return details - _WEAK_WORDS <= _all_words([*student, "shower"])
    stated = [
        part for text in student for part in _SENTENCE.findall(text)
        if not _PURE_QUESTION.search(_plain(part)) or "," in part
    ]  # fmt: skip
    return details <= _all_words(stated)


def _all_words(texts: Sequence[str]) -> frozenset[str]:
    return frozenset().union(*map(_words, texts))


def _details(plain: str) -> frozenset[str]:
    clauses = re.split(r"[,;:\u2013\u2014]| (?=(?:but|because|so|and i|and i'll|and i'm) )", plain)
    kept = " , ".join(c for c in clauses if is_claim(c) or not _ASIDE.search(c))
    return _words(kept) - _CLAIM_WORDS


_CLAIM_WORDS = _words(" ".join(_TALK))

# Saying a promise back

_TURNED = {
    "i'll": "You said you'd", "i will": "You said you'd", "i'm going to": "You said you'd",
    "i am going to": "You said you'd", "i can": "You said you could",
    "i could": "You said you could", "i promise to": "You promised to",
    "i won't": "You said you wouldn't", "i will not": "You said you wouldn't",
    "let me": "You offered to", "we'll": "You said we'd", "we will": "You said we'd",
    "we can": "You said we could", "we could": "You said we could",
}  # fmt: skip
_SWAPPED = {
    "i": "you", "i'm": "you're", "i've": "you've", "i'll": "you'll", "i'd": "you'd", "me": "you",
    "my": "your", "mine": "yours", "myself": "yourself", "your": "my", "yours": "mine",
    "yourself": "myself", "you're": "I'm", "you've": "I've", "you'll": "I'll", "you'd": "I'd",
}  # fmt: skip
_THEN_I = re.compile(
    r"\b(?:when|while|before|after|once|that|what|whatever|where|wherever|as|till|than)$"
)
_I_DO = re.compile(
    r"^(?:are|were|like|want|need|prefer|love|asked|said|can|feel|know|told|always)\b"
)
MAX_RECALL_WORDS = 15


def ids(lines: Sequence[Line]) -> dict[str, str]:
    """The standing promises by the short names the model may choose from. One made
    just now is left out: saying it straight back would sound like a machine."""
    earlier = made(lines[:-1]) if lines and lines[-1].by_student else made(lines)
    standing = [promise for promise in made(lines) if promise in earlier]
    return {f"p{number}": promise for number, promise in enumerate(standing, 1)}


def all_in_her_words(promises: Sequence[str]) -> str:
    """As many as fit, joined when they start alike: "You said you'd ... and ..." """
    said = ""
    for spoken in filter(None, map(in_her_words, promises)):
        lead = next(lead for lead in _TURNED.values() if spoken.startswith(f"{lead} "))
        if said and said.rsplit(". ", 1)[-1].startswith(f"{lead} "):
            longer = f"{said[:-1]} and {spoken[len(lead) + 1 :]}"
        else:
            longer = f"{said} {spoken}".strip()
        if len(longer.split()) > MAX_RECALL_WORDS + 5:
            break
        said = longer
    return said


def was_said(promise: str, by_her: str) -> bool:
    """Has she already brought this one up?"""
    spoken = in_her_words(promise)
    lead = next((lead for lead in _TURNED.values() if spoken.startswith(f"{lead} ")), "")
    return bool(spoken) and spoken[len(lead) :].strip(" .") in by_her


def in_her_words(promise: str) -> str:
    """ "I'll warm your towels" becomes "You said you'd warm my towels."

    Returns "" for one too long to say, or that cannot be turned round."""
    marker = _MARKER.match(_plain(promise))
    act = promise[marker.end() :].translate(_STRAIGHT) if marker else ""
    words = re.sub(r"^ *(?:just |only )+", " ", act).split()
    if not words or len(words) > MAX_RECALL_WORDS - 4:
        return ""
    turned = []
    for index, word in enumerate(words):
        key = word.lower()
        if key == "you":
            before, after = " ".join(words[:index]).lower(), " ".join(words[index + 1 :]).lower()
            word = "I" if _THEN_I.search(before) or _I_DO.search(after) else "me"
            if word == "I" and after.startswith("are"):
                words[index + 1] = "am"
        turned.append(_SWAPPED.get(key, word))
    return f"{_TURNED[marker[0]]} {' '.join(turned)}."
