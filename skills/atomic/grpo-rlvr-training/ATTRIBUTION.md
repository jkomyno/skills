# Attribution

## https://github.com/wshobson/agents/tree/af7948d6cc73f40e40aced8cc47dc43fb72911a8/plugins/llm-finetuning/skills/grpo-rlvr-training

- upstream-name: grpo-rlvr-training
- authors: Seth Hobson
- license: MIT
- retrieved: 2026-12-08
- commit: af7948d6cc73f40e40aced8cc47dc43fb72911a8

### What was adapted

- Copied from the dotfiles vendored snapshot of this skill, which predates the commit above.
- Kept the recipe, the inspection rule, the variant table, and both references.
- Removed the llm-finetuning plugin's routing (finetuning-method-selection, lora-qlora-recipes, preference-optimization, eval-harness-first, the finetune command, the training-engineer agent, and the dgx-spark-ops plugin); supervised fine-tuning now points at peft-fine-tuning.
- Reflowed the hard-wrapped body.
