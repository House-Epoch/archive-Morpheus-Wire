# Local Story Vault

A Story Atom vault is a self-describing filesystem orchestration.

## Canonical record
**path + filename + document = record**

- Directory path is structural type and orchestration shape.
- Filename is canonical machine address and follows the Story Atom cid grammar.
- Markdown document is semantic content.
- Wikilinks/cids are graph references.
- No database or JSON projection is authoritative. Any index is disposable and rebuildable from the vault.

An agent given only this vault must be able to discover what work is eligible, which context it may read, which paths it owns, and what files it must create or modify.

Start at [[_orchestration/START]].