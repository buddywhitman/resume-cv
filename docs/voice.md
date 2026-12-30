---
type: note
title: "voice"
---

# Copy and voice

The onboarding voice is the house style: plain, specific, and it says what the answer changes.
Marketing copy follows it. Source: design brief, "Copy and voice".

1. Say what the system does in the reader's terms: "read from the employer's own careers site",
   not "crawled", "indexed" or "ATS ingestion".
2. Every number has a definition and a date nearby.
3. An estimate says "estimate" in words, not only in a tag.
4. No slang, and no absolutes ("every", "the second", "all") unless the claim is measured.
5. A button states the result ("Apply on AMD's site", "Save job"), not the mechanism.

| Before | After |
|---|---|
| Apple and Google aren't posting there bro. | Many employers only post on their own careers site. We read those sites directly. |
| Every listing on the internet. Filtered to the few that actually fit you. | Open roles read from employers' own career pages, filtered to the ones you can apply for. |
| 59% MATCH | Meets 3 of 4 asks |

`tests/test_copy_voice.py` fails on slang and the mechanism words above in the English dictionary
(`I18N.en`); add a word there when a rule needs teeth, and fix the copy rather than the test.
