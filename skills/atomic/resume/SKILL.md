---
name: resume
description: "Tailor a CV or resume for senior and staff software, AI, and ML engineering roles from a facts ledger and one or more job descriptions. Always delivers a one-page and a two-page version, with every number traced to a source and open-source download growth measured. Use for \"tailor my CV to this job\", \"update my resume\", \"one-page resume\", \"rewrite my CV bullets\". Not for tightening other prose (plain-prose)."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: resume, cv, career, writing
  keywords: curriculum vitae, JD, job posting, job ad, ATS, recruiter, hiring manager, LaTeX, npm downloads, staff engineer, application
---

# Resume

A CV is a projection of a facts ledger onto one target role. Wording may change between versions. Facts may not.

## Inputs

- **Facts ledger.** The user's private knowledge base of claims about themselves, with sources. Its contract is in [references/facts-ledger.md](references/facts-ledger.md). It outranks the current CV when they disagree.
- **Current CV source.** LaTeX, Markdown, or HTML. Keep its format, its style file, and its voice unless the user asks for a redesign.
- **Job descriptions.** Zero or more, as files, pasted text, or URLs. With none, target the role family the user names.

Without a ledger, build one from the current CV and mark every row `unverified`. Ask the user to confirm the three numbers the draft leans on most.

## Steps

1. Read the ledger, the current CV, and every JD. Write down today's date. Every "as of" in the output is relative to it.
2. Build the requirements matrix. Run `python3 scripts/jd_terms.py <jd files> --resume <current cv text>` for the terms the JDs repeat and which ones the CV already carries. Then read each JD against [references/roles.md](references/roles.md) and write one row per requirement: what is asked, how many JDs ask it, must-have or nice-to-have, the level signal, the ledger facts that prove it, and the gap. If the JDs fall into different role families, make one CV pair per family and name each by its family.
3. Refresh numbers that decay. For each `[[package]]` in the ledger, run `python3 scripts/oss_growth.py --ledger <ledger.toml>`. Treat any other metric older than 180 days as stale and list it in the report. Write refreshed values back to the ledger only when the user asks. Otherwise put them in the report. The method is in [references/oss-growth.md](references/oss-growth.md).
4. Pick the headline. One positioning line under the name that matches the target title where the ledger supports it, then a summary of two or three sentences: what the user has done, the strongest proof for this role, and what they want next.
5. Write the two-page version first. It is the superset. Order sections and bullets by the evidence the target role weighs most, per the matrix. Write each bullet by [references/writing.md](references/writing.md). Put the ledger IDs a bullet relies on in a source comment beside it (`% facts: id1, id2` in LaTeX, `<!-- facts: id1 -->` in Markdown or HTML).
6. Derive the one-page version from the two-page one. Cut by the order in [references/layout.md](references/layout.md). The one-page version uses a subset of the two-page facts and never adds a fact of its own. Both versions share one style file.
7. Verify the real artifacts, not the source:
   - Compile both. `pdfinfo` must report exactly 1 and 2 pages. Without poppler, use the fallbacks in [references/layout.md](references/layout.md). Render each page to PNG and look at it. The second page of the two-page version is at least half full, and nothing overflows a margin.
   - `pdftotext -layout <cv.pdf> - | python3 scripts/claim_check.py <ledger.toml> -` reports no orphan numbers and no private numbers, for both PDFs.
   - Rerun `jd_terms.py` with the PDF text as `--resume`. Every must-have requirement with ledger evidence appears in the text. The rest are listed as gaps.
8. Report. Give the paths to both PDFs and sources, the page counts, the requirements matrix with coverage and gaps, refreshed and stale numbers, and at most three questions whose answers would change the draft.

## Rules

- Never invent an employer, title, date, scope, user count, or number. If the ledger lacks a fact a bullet needs, write the bullet without it and ask.
- Ledger rows marked `private` can steer selection but never appear in the CV text.
- A JD term goes into the CV only where a ledger fact backs it. Coverage of an unbacked must-have is a gap to report, not a word to insert.
- Separate the user's results from the team's. Separate offline, staging, and production numbers.
- Open-source growth reads "during my tenure" and sits next to what the user did. Claim causation only when the ledger records evidence for it.
- Keep the layout single-column with selectable text and standard section headings. No photo, no skill bars, no icons carrying meaning.
- When no TeX engine is available, deliver the sources, say the PDFs were not built, and skip the page checks rather than guess.

## Done when

- Both versions exist, built and checked at exactly one and two pages, from the same ledger facts.
- `claim_check.py` reports zero orphans and zero private numbers for both PDFs.
- Every must-have requirement is covered in the text or listed as a gap.

## Stop when

The ledger and the current CV are both missing, or the user cannot confirm the numbers the headline rests on. Draft nothing that would have to be invented.

## Not this skill

Use `plain-prose` to tighten a paragraph, an email, or a cover letter that is not a CV.
