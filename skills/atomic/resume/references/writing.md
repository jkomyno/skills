# Writing the content

## The headline

- **Positioning line.** Under the name, one line naming the role family and the user's sharpest strength, for example "ML engineer for LLM inference and evaluation".
- **Summary.** Two or three sentences. Past work, the strongest proof for this role with a number or a link, and the direction the user wants next. First person is fine when the user's existing CV uses it.
- **Technical strengths.** One line, five to eight technologies the JD asks for and the ledger proves. Everything else appears inside bullets.

## A bullet

- Lead with the result or the shipped thing, then how, then scope. Pick at most three of: result, what, how, need, downstream impact, context, keyword. A fourth turns the bullet into jargon.
- Apply the "so what" test. Remove the result. If the sentence still feels complete, the result was missing.
- Give every number its anchor: a baseline, a denominator, a window, or an environment. "p95 inference latency fell from 820 ms to 310 ms at 50 requests/s on one A100" beats "made inference 2.6× faster".
- Prefer `N×` over percentages past 10×. "+24,900%" is harder to read than "250×".
- Attach a count to collective nouns where the ledger has one: teams, apps, users, contributors, cases.
- Name technologies where they did the work. "Moved nightly feature generation from pandas to Spark on Kubernetes" places all three terms in context.
- Link the noun that a reader would want to verify: the package, the PR, the benchmark, the talk page.

## Order and length

- The first bullet under each role is the one the reader remembers. Put the strongest match to the requirements matrix there.
- Three to five bullets for the current or most relevant role, one to three for the others. Earlier roles can be one line of prose each.
- One line per bullet where possible. A two-line bullet should fill most of its second line.

## Words

- Use plain, specific verbs: built, shipped, led, designed, cut, ported, measured, replaced, migrated.
- Avoid "responsible for", "helped", "assisted", "involved in", "worked on". They hide ownership.
- Cut self-description: "passionate", "proven", "results-driven", "team player", "detail-oriented". Show the trait with a fact.
- Do not list soft skills. A bullet about mentoring or leading a release proves them.

## Structure

- Standard headings ("Experience", "Open source", "Projects", "Speaking", "Education") or headings that group by evidence type when the user prefers them.
- One date format throughout, month and year (`Mar 2023 -- Jun 2025`).
- Promotions inside one employer: one employer line, titles stacked with their own dates.
- Drop office suites, generic tools, and technologies the target role does not care about.

## Evidence behind these rules

Algorithmic writing help on resumes raised hires in a field experiment with about half a million job seekers on an online labor market ([NBER w30886](https://www.nber.org/papers/w30886)). Recruiters scan the top and the left edge first ([Nielsen Norman Group on F-pattern reading](https://www.nngroup.com/articles/f-shaped-pattern-reading-web-content-discovered/)). Most percentage claims about applicant tracking systems come from vendor blogs without published methods. Treat them as folklore and do not cite them to the user.
