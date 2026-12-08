---
name: grpo-rlvr-training
description: "GRPO and RLVR reinforcement learning with TRL: composite rewards from math, schema, or sandboxed execution verifiers, a reward inspection gate before training, GPU memory sizing for vLLM rollouts, and DAPO, Dr.GRPO, or GSPO when entropy collapses or rewards get hacked."
disable-model-invocation: true
metadata:
  origin: adapted
  tags: reinforcement-learning, grpo, trl, llm
  keywords: RL, policy optimization, reward design, unit test reward, MoE, post-training, reward hacking
---

# GRPO and RLVR training

Use this when the target behavior has a verifiable pass/fail signal. Demonstrations of the right output call for supervised fine-tuning instead (`peft-fine-tuning`), and preference pairs between two acceptable outputs call for DPO-style preference optimization. The rule of thumb: **DPO for taste, GRPO for reasoning.**

**Input:** a verifier for the target task (code executor, test suite, schema checker, or grader).
**Output:** a validated GRPO config, meaning the kwarg values in [references/grpo-memory.md](references/grpo-memory.md) and reward functions from [references/reward-functions.md](references/reward-functions.md), not free-form advice.

## When RL applies

GRPO with RLVR pays off only when task success is **algorithmically checkable**: a unit test passes, a parser accepts the output, a tool call matches an expected schema, a math answer matches a ground truth. If grading needs human judgment or a subjective rubric, build and calibrate an eval harness and judge first; that is not a reason to skip straight to RL.

Before opening a GRPO run, confirm the model can **sometimes** succeed on the task already. RL sharpens an existing capability by reweighting toward the samples that already work; it does not install a capability from zero.

- **The model never succeeds, even at low temperature across many samples:** the gap is format or task understanding, not policy refinement. Do supervised fine-tuning first (`peft-fine-tuning`) and return once the base success rate is nonzero.
- **The model succeeds sometimes, inconsistently:** this is the GRPO sweet spot. Proceed to the recipe.

## The recipe

The reference recipe is TRL's `GRPOTrainer` with vLLM-backed generation:

```python
from trl import GRPOConfig, GRPOTrainer

grpo_args = GRPOConfig(
    output_dir="./outputs-grpo",
    use_vllm=True,
    vllm_mode="colocate",       # single GPU; "server" for multi-GPU
    num_generations=8,          # floor: fewer starves the group-relative baseline
    learning_rate=5e-7,         # settled range for GRPO
    beta=0.01,                  # KL coefficient vs the reference policy
    per_device_train_batch_size=8,
    gradient_accumulation_steps=4,
    bf16=True,
    logging_steps=10,
    seed=3407,
)

trainer = GRPOTrainer(
    model=SFT_CHECKPOINT,
    args=grpo_args,
    reward_funcs=[format_reward, correctness_reward],   # references/reward-functions.md
    train_dataset=prompts,       # prompt-only: GRPO generates its own completions
    processing_class=tokenizer,
)

trainer.train()
```

- **`vllm_mode="colocate"`** runs generation and training on the same GPU, the default for a single-GPU box. **`vllm_mode="server"`** points at a separate vLLM server process and is the multi-GPU path.
- **`num_generations` of 8 or more** is a floor: the advantage estimate is relative to the group mean, and fewer samples per prompt give a noisy baseline.
- **Reward is composite:** a format reward (did the output parse or match the required structure) plus a correctness reward (did the answer verify). A well-formed wrong answer and a malformed one should not score the same.
- **`learning_rate=5e-7`** and **`beta=0.01`** are the starting point. Deviate only after the base run is stable and reward-inspected.

Memory sizing by model size class, vLLM sleep mode, optimizer-state tactics, and long-context chunking: [references/grpo-memory.md](references/grpo-memory.md).

## The inspection rule

**Run the reward function against 50 to 100 sampled outputs and read the results yourself before the training run starts.** This is a gate, not a one-time sanity check.

If the reward's judgment disagrees with a human reading of that sample, fix the reward function first. Training against an uninspected reward, or tuning hyperparameters to compensate for one that silently scores the wrong thing, is how a run reward-hacks: the model optimizes cleanly toward the wrong target, and nothing in the training loop looks broken.

Complete reward functions to inspect against (exact match, schema validation, unit-test execution, a length-penalty wrapper, and a rubric-as-reward judge pattern): [references/reward-functions.md](references/reward-functions.md).

## Variant selection

Plain GRPO is the default. Reach for a variant only when its failure mode shows up:

| Failure mode | Variant | Why |
|---|---|---|
| Entropy collapse or degenerate long chain-of-thought | **DAPO** | Decouples the clip bounds and relaxes the KL penalty that over-regularizes exploration on long reasoning traces |
| Reward or output length trends up regardless of quality | **Dr.GRPO** | Removes GRPO's length-normalization bias so reward tracks correctness, not length |
| Training a mixture-of-experts model | **GSPO** | Moves the importance-sampling ratio to the sequence level; per-token ratios are unstable under MoE routing, so it is required here |

## Vision-language RL

Treat VLM RL as a research spike, not a variant of the recipe. Tooling is fragmented across ms-swift and EasyR1-derived forks with no one-line TRL path, and naive text-only GRPO on a VLM tends to reward-hack: the model optimizes the text reasoning trace while ignoring the image, learning to sound right without looking.
