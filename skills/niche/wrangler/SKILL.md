---
name: wrangler
description: "Use the Cloudflare wrangler CLI for Workers without breaking anything: check the installed version and logged-in account, dry-run before deploying, confirm production with the user, and never print secrets. Use for deploying a Worker, wrangler errors, or tailing logs."
disable-model-invocation: true
metadata:
  origin: original
  tags: cloudflare, workers, deploy, cli
  requires-cli: wrangler
---

# Wrangler

Wrangler changes often. The installed binary's help output and the official Cloudflare docs are the source of truth, and your memory is not. Do not state a flag, a config key, or the meaning of an error code from memory. Look it up, then act.

## Before acting

1. Run `wrangler --version` and note the result. If the docs and the help output disagree, trust the help output for what this machine can do.
2. Run `wrangler whoami`. Confirm the account is the one the user means. If several accounts are listed or none is logged in, stop and ask.
3. Run `wrangler <command> --help` for every command you are about to use, and read the flags from that output.
4. Read the project's Wrangler config as it stands. To change it, look the key up in the docs for this version first.

## Deploying

5. Run `wrangler deploy --dry-run` first. Read what it reports and compare it with what the user asked for. Anything unexpected is a reason to stop.
6. Tell the user the target environment and the account. For production, get an explicit yes for that environment before the real deploy. "Deploy it" with no environment named is not confirmation.
7. Run the real deploy once. If it fails, read the whole error, look the code up in the docs, and change one thing before retrying. Do not retry in a loop.

## Reading logs

Use `wrangler tail` to watch a deployed Worker's live logs. Logs can contain request data, so treat them as sensitive, quote only the lines that matter, and stop the stream once you have them.

## Secrets

- Never print, echo, log, or commit the value of a secret or token.
- Do not read local environment files aloud or paste their contents into the conversation. Refer to a secret by name.
- Do not put a secret in a command line, where it lands in shell history. Get the command shape from `wrangler <command> --help` and let the user enter the value at the prompt in their own terminal.

## Stop when

- `wrangler whoami` shows a different account from the one intended, or no account.
- The help output does not match the command you planned.
- The dry run shows a change the user did not ask for.

## Done when

- The version and account are stated in your report.
- The dry run was read before any deploy.
- The user confirmed the environment before a production deploy.
- No secret value appears anywhere in the transcript.
