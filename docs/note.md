# Margaret voice role-play: design note

This prototype is **not clinically validated** and **not reviewed by aged care trainers**. Its feedback is for discussion with a trainer, not an assessment.

## Design choices

- **Rules decide, the model speaks.** Gemini, with Groq as backup, reads the student's approach and words the replies. Ordinary code sets Margaret's trust and whether she may agree.
- **"No" can be a good result.** Agreeing to the shower is never the goal, and Margaret can keep refusing.
- **Distress stops the role-play** and points to the trainer. A word check and the model both look for it.
- **A hard moment can be tried again**, except after a distress pause.

## Evidence (none of it tested this prototype)

- Experts called a dementia simulator "too agreeable" in 5 of 20 turns they commented on ([Gangaraju 2026](https://arxiv.org/abs/2603.29856)).
- Among 94 novice counsellors, practice with feedback improved skills; practice alone did not ([Louie 2025](https://arxiv.org/abs/2505.02428)).
- After staff training in bathing care, 240 residents' verbal and physical behaviours fell 18.6% ([PMC5584541](https://pmc.ncbi.nlm.nih.gov/articles/PMC5584541/)).
- Australia's Quality Standards expect [dignity](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/dignity-respect-and-privacy) and [informed consent](https://www.agedcarequality.gov.au/strengthened-quality-standards/individual/choice-independence-and-quality-life).

## Limitations

- Distress can be missed, so keep a trainer nearby. The word check alone caught 4 of 12 unseen lines.
- Margaret may still mention a promise nobody made: the check stopped 28 of 30 unseen examples, which the developer wrote.
- One scenario, in English, not tested with students. Accents and noise may cause errors.
- Speech goes to Deepgram, Gemini and Groq, so use no real personal details.

## Cost per session

**About US$0.027 for 6 turns**, estimated from list prices on 24 December 2026 for 7 seconds of speech a turn, plus US$0.03 per server start. Live replies took **3.5 to 7.4 seconds** on the server with Groq first (18 turns), and **4.1 to 13.4** with Gemini first (9 turns).

## Next steps

Trainer review and a small supervised pilot come first, then streaming voice for quicker replies, shared session storage, and more scenarios. The README's ["Scaling this up"](../README.md#scaling-this-up) section has the full order.
