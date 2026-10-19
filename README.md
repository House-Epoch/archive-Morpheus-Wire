# Story Atom (umbrella)

This repo ties together the Story Atom repos as git submodules.

## Clone everything
`git clone --recurse-submodules https://github.com/House-Epoch/story-atom`  

## Update all to latest
`git submodule update --remote --merge`  

## Editing a sub-repo (two steps, always)
1. Commit and push inside the sub-repo.
2. In the umbrella: `git add <subfolder>; git commit -m "bump <subfolder>"; git push`.

## Sub-repos
- story-atom-local -> https://github.com/House-Epoch/story-atom-local.git
- storyatom-cloud-mcp -> https://github.com/House-Epoch/storyatom-cloud-mcp
- storyatom-research -> https://github.com/House-Epoch/storyatom-research

