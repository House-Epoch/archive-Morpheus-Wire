# Filesystem contract

## Identity grammar
Named: `<prefix>_<slug>.md`
Ordinal: `<prefix>_<NNNN>.md`
Owned: `<prefix>_<owner>_<slug>.md`
Owned sequence: `<prefix>_<owner-cid>_<NNNN>.md`

## Authority
The directory determines structural class. The filename determines canonical address. The document determines semantic value. A cid is stable and references use the cid, not display titles.

## Write semantics
Create one file per item. Do not create an aggregate payload where individual records are required. Existing records may only be modified by their owner or an explicitly declared patch writer. Human-authored content is never silently overwritten.

## UI contract
A UI may discover records by directory and prefix, parse Markdown/frontmatter, follow cid/wikilink references, and derive progress from filesystem presence. UI caches are projections only.