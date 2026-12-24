# Margaret voice role-play: design note

This prototype is **not clinically validated** and **has not been reviewed by aged care trainers**. Its feedback is a prompt for discussion with a trainer, not an assessment.

## Design choices

- **Hold to talk.** The student controls when they are heard, and recording is blocked while Margaret speaks.
- **Rules decide, the model speaks.** Gemini, with Groq as backup, labels the student's approach and words Margaret's lines. Ordinary code sets her trust, decides whether she may agree, and checks her words against that decision. Repeating the same kindness earns less each time.
- **A respectful "no" can be a good result.** Agreeing to the shower is never presented as the goal.
- **Distress leaves the role-play completely.** A phrase check and the model both look for it, and the more worried one wins. The screen and voice change and point to the trainer. Rudeness should not trigger it.
- **One hard moment can be tried again.** The student can retake the turn where trust fell most, then compare both attempts. This is never offered after a distress pause, and is untested with students.
- **Safety text never waits long for sound.** The safety message first took 13.6 seconds. Now it waits at most 1.5 seconds for its audio.

## Evidence behind the design

None of these sources tested this prototype.

- **Margaret must be able to hold a "no".** In a small study of a dementia simulator with 14 experts, "too agreeable" was a criticism in 5 of the 20 turns they commented on [1]. So she can agree only after a worry is eased and a real choice is offered, and asking again does not wear her down.
- **Feedback is part of the practice.** Among 94 novice counsellors, those given practice with feedback improved at reflecting and asking questions. Those given practice alone did not, and their empathy fell [2]. They were not care students. Here, praise must match something the student did, with a real quote.
- **How bathing is offered matters.** After staff training in person-centred bathing, verbal and physical behaviours fell by 18.6% among 240 residents with dementia [3]. So students can offer other options.
- **Consent and dignity are expected practice.** Australia's strengthened Quality Standards call for choice about how and when intimate care is given (1.2), informed consent and support with decisions (1.3) [4].

## Limitations

- Distress detection can miss real distress, so keep a trainer nearby. The word check caught only 4 of 12 unseen distressed lines. The model normally covers the gap, but not when it is down.
- Margaret may still recall a promise nobody made, if it is unusually worded.
- One scenario, in English. Accents, quiet speech and noise may cause transcription errors.
- A server restart ends every session. After a session, only the feedback, the key moment and the lines before it stay in memory, for up to 10 minutes.
- What students say goes to Deepgram, Gemini and, when used, Groq, so no real personal details.

## Cost per session and speed

All costs are **estimates** at paid list prices on 24 December 2026, with Gemini first, 7 seconds of speech and a 100-character reply per turn: **about US$0.027 for 6 turns**, US$0.044 for 10 and US$0.066 for 15. The voice is about two thirds of that. Opening and safety audio adds about US$0.03 per server start.

With Groq first, 18 spoken turns over four live sessions took **3.5 to 7.4 seconds** each on the server, without network or playback time. With Gemini first, the median times of each step add up to about 9.7 seconds; whole turns were not timed. Session length has not been measured with real students.

## Next steps

1. **A trainer review page**, to check the scenario, distress wording and feedback.
2. **More scenarios**, beyond one resident and one shower.
3. **Streaming voice**, so replies can start sooner and, later, be interrupted.

## Sources

[1] Gangaraju et al. (2026), [arXiv 2603.29856](https://arxiv.org/abs/2603.29856), Table 2. [2] Louie et al. (2025), [arXiv 2505.02428](https://arxiv.org/abs/2505.02428). [3] Bathing Without a Battle trial, *J Am Geriatr Soc* (2014), [PMC5584541](https://pmc.ncbi.nlm.nih.gov/articles/PMC5584541/). [4] Aged Care Quality and Safety Commission, [Outcome 1.2](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/dignity-respect-and-privacy) and [Outcome 1.3](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/choice-independence-and-quality-life).
