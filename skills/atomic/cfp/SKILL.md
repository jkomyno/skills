---
name: cfp
description: "Draft a conference talk proposal for a call for papers: title, abstract, elevator pitch, outline, speaker bio, audience level, and notes to organizers. Use for \"submit a talk\", \"CFP\", \"talk proposal\", \"help me get this talk accepted\", \"Sessionize form\", \"PaperCall submission\". Not for a talk script or blog post (editorial)."
disable-model-invocation: true
metadata:
  origin: original
  tags: writing, conference, talk, speaking
  keywords: call for proposals, meetup, lightning talk, workshop, selection committee, KubeCon, JSConf, devroom, keynote
---

# CFP

A reviewer reads a proposal as number 187 of 300, late at night. In one pass they must see what the talk is about, who it is for, and why this speaker can give it.

## Gather first

Ask for what is missing:

1. The conference: name, URL, tracks, audience, format and length, and whether review is blind.
2. The talk idea: the problem, the angle, and what was built, measured, or learned.
3. The speaker: role, relevant work, prior talks with recordings.

Read the call itself. Align with announced themes, and differ from talks the conference already ran.

## The package

Produce every part the form asks for. Sessionize and PaperCall ask for most of these. Custom forms ask for a subset.

1. **Title.** Specific over clever, under 80 characters, framed around what the audience gains. "From 12 s to 200 ms: debugging a slow query planner" beats "Scaling databases" or "My journey with X".
2. **Abstract, 150 to 400 words, public.** Open on a concrete problem the audience recognizes. Say what attendees will be able to do afterwards, with active verbs ("build", "debug", "evaluate"), not "learn about" or "gain insights". Give the specifics that show depth: technologies, scale, measured results. Use second person ("you will").
3. **Elevator pitch, about 300 characters.** Who learns what, by which approach, so they can do what.
4. **Outline, private.** Sections with minutes that add up to the slot. A lightning talk runs 5 to 10 minutes, a talk 25 to 45, a workshop 60 to 120.
5. **Notes to organizers, private, under 200 words.** Why this talk matters to this audience now, why this speaker, prior speaking with links, and flexibility on format.
6. **Speaker bio, 50 to 100 words, third person.** Current role, the expertise that matters for this talk, and one human detail. At most two sentences of credentials.
7. **Audience level.** Beginner, intermediate, or advanced, with one sentence of justification.

## Rules

- Never invent results, scale, numbers, prior talks, or credentials. Mark a gap and ask.
- No sales pitch, product marketing, or company promotion.
- Under blind review, keep every identifying detail out of the title, abstract, pitch, and outline. Put it only in the speaker fields.
- Replace passive voice and vague claims with the specific: "we reduced p99 latency from 12 s to 200 ms", not "we improved performance".
- Every sentence must answer "why would an attendee care?". Cut the ones that do not.
- When writing as Alberto, also follow the voice and fact rules of the `editorial` skill.

## Review before handing over

Check the draft as a reviewer would:

1. Relevance: it fits a track and the audience.
2. Clarity: the topic is clear from the title and first sentence.
3. Specificity: it promises concrete outcomes.
4. Novelty: it offers something a search engine does not.
5. Speaker fit: the bio and notes show this person can deliver it.

Offer two or three title and abstract variants when the user wants options. For several conferences, tailor the abstract to each audience instead of reusing it unchanged.
