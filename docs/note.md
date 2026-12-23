# Margaret voice role-play: design note

**Status: draft.** This prototype is **not clinically validated** and **has not been reviewed by aged care trainers**. Its feedback is a prompt for discussion with a trainer, not an assessment.

## Design choices

- **Hold to talk.** The student controls when they are heard, and recording is blocked while Margaret speaks. This is simpler and more reliable than open-microphone turn taking.
- **Rules decide, the model speaks.** Gemini, with Groq as backup, labels the student's approach and words Margaret's lines. Ordinary code sets her trust and mood and decides whether she may agree.
- **A respectful "no" can be a good result.** Agreeing to the shower is never presented as the goal.
- **Distress leaves the role-play completely.** A phrase check and the model both look for it, and the more worried one wins. The screen, wording and voice all change, and the student is pointed to their trainer. Rudeness alone should not trigger it.
- **Safety text never waits long for sound.** In testing, the safety message first took 13.6 seconds to arrive. Its audio is now prepared when a session starts, and the server waits at most 1.5 seconds for it before sending the text alone. The browser then reads it aloud.
- **Little is kept.** Sessions live in memory only. There are no accounts and no database.

## Evidence behind the design

These sources informed the design. None of them tested this prototype.

- **Margaret must be able to hold a "no".** In a small study of a dementia simulator with 14 experts, "too agreeable" was a criticism in 5 of the 20 turns they commented on [1]. So she can agree only after a worry is eased and a real choice is offered.
- **Feedback is part of the practice.** Among 94 novice counsellors, those given practice with feedback improved at reflecting and asking questions. Those given practice alone did not, and their empathy fell [2]. They were not care students, so this may not carry over.
- **How bathing is offered matters.** After staff training in person-centred bathing, verbal and physical behaviours fell by 18.6% among 240 residents with dementia [3]. This supports letting students offer a wash at the basin, or another time.
- **Consent and dignity are expected practice.** Australia's strengthened Quality Standards call for choice about how and when intimate care is given (1.2), and for informed consent and support with decisions (1.3) [4].

## Limitations

- Distress detection can miss real distress or pause without need. It does not replace a trainer nearby.
- Accents, quiet speech and noise may cause transcription errors, which then affect the reply and the feedback.
- One scenario, in English. A server restart ends every session.
- What students say goes to Deepgram, Gemini and, when used, Groq, so students must not share real personal details.

## Cost per session

The app adds up provider usage at list prices and shows the total under "Show how it works".
Measured average: **TODO**. Session length and number of turns: **TODO**. Typical reply time: **TODO**.

## Next steps

1. **Trainer review** of the scenario, distress wording and feedback, before any student relies on them.
2. **Expressive voice**, so that Margaret's worry or warmth can be heard as well as read.
3. **Live, interruptible audio**, so that either person can cut in, as in a real conversation.

## Sources

1. Gangaraju et al. (2026), [arXiv 2603.29856](https://arxiv.org/abs/2603.29856), Table 2.
2. Louie et al. (2025), [arXiv 2505.02428](https://arxiv.org/abs/2505.02428).
3. Bathing Without a Battle trial, *J Am Geriatr Soc* (2014), [PMC5584541](https://pmc.ncbi.nlm.nih.gov/articles/PMC5584541/).
4. Aged Care Quality and Safety Commission, [Outcome 1.2](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/dignity-respect-and-privacy) and [Outcome 1.3](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/choice-independence-and-quality-life).
