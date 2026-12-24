# Margaret voice role-play: design note

This prototype is **not clinically validated** and **has not been reviewed by aged care trainers**. Its feedback is a prompt for discussion with a trainer, not an assessment.

## Design choices

- **Hold to talk.** The student controls when they are heard, and recording is blocked while Margaret speaks.
- **Rules decide, the model speaks.** Gemini, with Groq as backup, labels the student's approach and words Margaret's lines. Ordinary code sets her trust and mood and decides whether she may agree.
- **A respectful "no" can be a good result.** Agreeing to the shower is never presented as the goal.
- **Distress leaves the role-play completely.** A phrase check and the model both look for it, and the more worried one wins. The screen and voice change and point to the trainer. Rudeness should not trigger it. If a turn cannot be checked, the error message points to the trainer too.
- **Safety text never waits long for sound.** The safety message first took 13.6 seconds to arrive. Its audio is now prepared at the start, and the server waits at most 1.5 seconds for it, then sends the text alone.

## Evidence behind the design

These sources informed the design. None of them tested this prototype.

- **Margaret must be able to hold a "no".** In a small study of a dementia simulator with 14 experts, "too agreeable" was a criticism in 5 of the 20 turns they commented on [1]. So she can agree only after a worry is eased and a real choice is offered.
- **Feedback is part of the practice.** Among 94 novice counsellors, those given practice with feedback improved at reflecting and asking questions. Those given practice alone did not, and their empathy fell [2]. They were not care students.
- **How bathing is offered matters.** After staff training in person-centred bathing, verbal and physical behaviours fell by 18.6% among 240 residents with dementia [3]. So students can offer other options.
- **Consent and dignity are expected practice.** Australia's strengthened Quality Standards call for choice about how and when intimate care is given (1.2), informed consent and support with decisions (1.3) [4].

## Limitations

- Distress detection can miss real distress, so keep a trainer nearby. On 32 new test lines, the phrase check alone caught only 4 of 12 distressed ones, and paused on none of the 20 rude or harmless ones. The model normally covers this gap, but not when it is down.
- Accents, quiet speech and noise may cause transcription errors, which affect the feedback too.
- One scenario, in English. A server restart ends every session, as nothing is stored.
- What students say goes to Deepgram, Gemini and, when used, Groq, so no real personal details.

## Cost per session and speed

**About US$0.025** for six turns, at paid list prices on 23 December 2026. The language model part, US$0.0037, is the measured average of three sessions. Transcription (US$0.0031) and voice (US$0.0184) are estimates, for 7 seconds of speech and 100 characters of reply per turn. Opening and safety audio adds about US$0.03 per server start, shared by all sessions.

**Reply time is about 9.7 seconds** with Gemini first, or 6.8 with Groq first. This adds up the median time of each step, from 2 to 28 test runs per step; whole turns were not timed. Creating the voice is slowest, at 4.6 seconds. Session length has not been measured with real students.

## Next steps

1. **Trainer review** of the scenario, distress wording and feedback.
2. **Expressive voice**, so Margaret's worry or warmth can be heard.
3. **Live, interruptible audio**, so either person can cut in.

## Sources

[1] Gangaraju et al. (2026), [arXiv 2603.29856](https://arxiv.org/abs/2603.29856), Table 2. [2] Louie et al. (2025), [arXiv 2505.02428](https://arxiv.org/abs/2505.02428). [3] Bathing Without a Battle trial, *J Am Geriatr Soc* (2014), [PMC5584541](https://pmc.ncbi.nlm.nih.gov/articles/PMC5584541/). [4] Aged Care Quality and Safety Commission, [Outcome 1.2](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/dignity-respect-and-privacy) and [Outcome 1.3](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/choice-independence-and-quality-life).
