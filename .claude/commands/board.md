---
description: Hold a three-seat board meeting on a US company's shareholder ballot
argument-hint: TICKER [ITEM] [--saved]
allowed-tools: Bash(uv run board:*)
---

If the arguments contain `--saved`, run `uv run board $ARGUMENTS` from the project folder and show the output exactly as printed, in a code block.

Otherwise run `uv run board $ARGUMENTS --room`. It opens the council room in the browser and comes back within seconds, while the meeting carries on there. Then say only this, and stop: "The board is meeting. Type here to speak." Do not check on the meeting or run anything else.

If the command stops with an error, show the error and say what would fix it.
