---
name: ml
description: "Pick the route for ML: PyTorch and torch training, datasets, DataLoader, mixed precision, checkpoints, reproducibility, CUDA and GPU memory; LLM finetune or tune with LoRA, QLoRA, PEFT, and SFT adapters; GRPO, RLVR, reinforcement learning with verifiable rewards, and reward design for math or unit-test answers; LLM inference speed in tok/s for vLLM, SGLang, or llama.cpp, KV cache, and speculative decoding; and an overnight autonomous optimization goal, scorer, holdout eval, and defenses against cheating or reward hacking. Use for \"finetune\", \"training\", \"tok/s\", \"the eval got gamed\"."
metadata:
  origin: original
  tags: ml, training, fine-tuning, inference, pytorch
  routes: pytorch-patterns, peft-fine-tuning, grpo-rlvr-training, inference-optimisation, lfd-design
---

# ML

Machine-learning work splits by what is being optimized: the model's weights, the serving speed, or an agent's target. Pick the route, load it, and follow it.

| When | Load |
| --- | --- |
| Writing or reviewing PyTorch: models, training and validation loops, datasets, checkpoints, mixed precision, reproducibility | `pytorch-patterns` |
| Supervised fine-tuning of an LLM with adapters: LoRA, QLoRA, DoRA, adapter merging and serving | `peft-fine-tuning` |
| Reinforcement learning where success is checkable: GRPO, RLVR, reward functions, reward hacking | `grpo-rlvr-training` |
| Making a model server faster: decode or prefill tok/s, TTFT, KV cache, speculative decoding | `inference-optimisation` |
| Setting up a long autonomous optimization loop, or patching one that cheated its metric | `lfd-design` |

A route is loaded by reading `../<name>/SKILL.md` relative to this file, for example `../peft-fine-tuning/SKILL.md`. Do not guess what a route says from its name.

Fine-tuning usually runs in order: `peft-fine-tuning` for supervised fine-tuning first, then `grpo-rlvr-training` once the model sometimes succeeds. A training bug with a stack trace is still `build`'s `debug-loop` first.
