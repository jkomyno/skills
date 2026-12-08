---
name: using-exe-dev
description: "Operate exe.dev virtual machines over SSH: create, list, and delete VMs, connect, copy files, and find the right docs page. Use for exe.dev, exe VMs, *.exe.xyz hosts, \"ssh exe.dev\", or exe.dev infrastructure."
disable-model-invocation: true
metadata:
  origin: original
  tags: exe-dev, vm, ssh, hosting
  requires-cli: ssh
---

# Using exe.dev

exe.dev runs Linux VMs that are managed entirely over SSH. Its documentation is the source of truth. This skill only says where to look and how to avoid the common SSH traps. The upstream skill repository publishes no license, so its text is linked here and not copied.

## Find the docs first

- Index: https://exe.dev/docs.md. Start here and follow links as needed.
- Everything in one page (very large): https://exe.dev/docs/all.md. Fetch it only when the index does not lead to the answer.
- The CLI describes itself: `ssh exe.dev help` lists commands and `ssh exe.dev help <command>` explains one. Prefer it over memory for flags and output.

## Two SSH destinations

- `ssh exe.dev <command>` talks to the control lobby: VM lifecycle, sharing, and configuration. It is not a shell, so scp, sftp, and arbitrary commands do not work there.
- `ssh <vm>.exe.xyz` connects to the VM itself: a normal shell, scp, sftp, and port forwarding.

When the lobby supports JSON output, ask for it (`--json`) so an agent can parse the result. Confirm the VM name with the user before deleting anything.

## Non-interactive shells

- A first connection to a new host can block on the host-key prompt with no visible output. Use `-o StrictHostKeyChecking=accept-new` once for a new VM.
- If scp or sftp fails, check that the target is `<vm>.exe.xyz` and not `exe.dev`.
- If the wrong key is offered, pin it in `~/.ssh/config` for `exe.dev` and `*.exe.xyz` with `IdentitiesOnly yes` and an `IdentityFile`.
