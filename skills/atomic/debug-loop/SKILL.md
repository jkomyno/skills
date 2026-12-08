---
name: debug-loop
description: "Find and fix the cause of a bug: reproduce it, test one hypothesis at a time, shrink the failing case, and keep the reproduction as a test. Use for errors, exceptions, stack traces, crashes, 500s, timeouts, flaky or failing tests, and \"it worked yesterday\". Not for reshaping working code (safe-refactor)."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: debugging, bug, error, stack-trace, crash
  keywords: intermittent, hangs, regression, broken, wrong output, passes locally, root cause, troubleshoot, investigate, slow, fails sometimes
---

# Debug loop

Aim for a fix that targets the cause and is proven by a test that failed before and passes after.

## Steps

1. Reproduce. Get one command that fails every time. Write down the command, the input, the expected result, and the actual result. For a flaky failure, run it in a loop and record the failure rate.
2. Read the failure in full: the error message, the exception type, and the stack trace. Start with the lowest frame that is your code. Separate what the output proves from what you are assuming.
   If the failure crosses components, capture each boundary's inputs, outputs, and effective configuration in one reproduction. Redact sensitive values. Start investigating at the first boundary where the observed state diverges from the expected state.
3. State one hypothesis in a sentence, with a prediction: "If the cache key ignores locale, then the same request in `de` returns the `en` page."
4. Test the prediction with the cheapest probe: a print, an assertion, a debugger stop, or `git bisect` for a regression. Run it and record the outcome.
5. If the prediction failed, discard the hypothesis. Do not patch around it. Form the next one from what the probe showed.
6. Shrink the failing case. Remove input, config, and code until the smallest version still fails. Re-run after each removal.
7. Fix the cause, not the symptom. A try/catch, retry, or null guard that hides a bad state is a symptom fix unless that behaviour is the contract. Search for the same pattern elsewhere.
8. Keep the reproduction. Turn the shrunk case into a test. Confirm it fails without the fix and passes with it, then run the surrounding suite.
9. Remove every probe: prints, temporary files, debug flags.

## Rules

- Change one thing between runs. Two changes at once teach nothing.
- After two failed hypotheses in a row, stop guessing. Re-read the path from input to failure and check the assumptions: versions, environment, which file actually runs.
- Write down unrelated bugs you meet. Do not fix them in this change.

## Done when

- The original reproduction passes.
- A new test fails without the fix and passes with it.
- The diff contains no probe code.
- You can state the root cause in one sentence.

## Stop when

You cannot reproduce the failure after a fair effort, or the fix needs a design decision. Report what you ruled out, what you observed, and the question that blocks you.

## Not this skill

Use `safe-refactor` to restructure code that already behaves correctly.
