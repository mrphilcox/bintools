# Prompt Templates

This directory contains shared prompt fragments used by other prompts.

`generator-template.md` defines the common contract for generated sample target
programs. Format-specific prompts in `prompts/test-data-generators/` should be
combined with this contract when asking a coding agent to generate a script.

Template changes should preserve the repository's validation constraints:
generated programs must be deterministic, use only the Python standard library,
read from stdin, write to `argv[1]`, and keep stdout empty on success.

The test-data generator prompts are intentionally self-contained copies of this
contract. When changing the common contract, update the generator prompts to
keep them synchronized.