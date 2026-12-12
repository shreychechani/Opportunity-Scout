# Learning path

The full guide is the "Opportunity Scout — Build and learn guide" doc. This file is the short
version that lives with the code.

## Read the code in this order

1. `scout/models.py`: the shapes of the data. Everything else moves these around.
2. `scout/sources/lever.py` and `tests/test_sources.py`: a pure parser and its fixture test.
3. `scout/filters.py`: why cheap rules come before expensive models.
4. `scout/llm.py`: the gateway, forced tool use for JSON, the token meter, the fake model.
5. `scout/prompts/score.md` and `scout/steps.py: score()`: prompt + schema + validation.
6. `scout/steps.py: _call()`: retry once with the validation error.
7. `scout/steps.py: draft()` and `critique()`: generate, check, rewrite once.
8. `scout/steps.py: find_contact()` and `llm.py: AnthropicLLM.agent()`: a bounded tool loop.
9. `scout/pipeline.py: run()`: the whole workflow, with collaborators passed in.
10. `scout/deliver.py`: Telegram buttons and why polling is enough.
11. `scout/evals.py`: a golden set as a regression test for prompts.
12. `.claude/`: how the same steps run as Claude Code subagents, skills and commands.

## Core references

- Building effective agents (Anthropic): https://www.anthropic.com/engineering/building-effective-agents
- Tool use with Claude: https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview
- Claude Code subagents: https://code.claude.com/docs/en/sub-agents
- Claude Code hooks: https://code.claude.com/docs/en/hooks
- Claude Code skills: https://code.claude.com/docs/en/skills
- Model Context Protocol: https://modelcontextprotocol.io
- Pydantic: https://docs.pydantic.dev
- Telegram Bot API: https://core.telegram.org/bots/api
