# Morpheus Skills

This package owns the task instructions that agents open as they work. An outside agent starts with the installed Runtime's `skills.discover` operation. It selects one task and opens it with `skills.read`, using the returned version and digest. Participation controls the user's involvement. The host checks authority for each requested effect.

| If you need to… | Open |
|---|---|
| Change what a skill asks an agent to do | [Playbook documents](catalog/playbooks/) |
| Change task names, contracts, tools or handoffs | [Skill catalog](catalog/playbooks.json) |
| Inspect progressive disclosure and release handling | [Foundry loader](src/foundry/progressive-loader.mjs) |
| Verify skill content and catalog digests | [Release regression tests](tests/release-digests.test.mjs) |
| Operate an installed project | [Studio operator guide](<D:/Opstead/Repos/cloud-studio/LOCAL-AGENT-RUNTIME.md>) |
