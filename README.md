# Morpheus Wire (umbrella)

This repo ties together the Morpheus Wire repos as git submodules.

## Clone everything
`git clone --recurse-submodules https://github.com/House-Epoch/morpheus-wire`  

## Update all to latest
`git submodule update --remote --merge`  

## Editing a sub-repo (two steps, always)
1. Commit and push inside the sub-repo.
2. In the umbrella: `git add <subfolder>; git commit -m "bump <subfolder>"; git push`.

## Sub-repos
- morpheus-cloud-mcp -> https://github.com/House-Epoch/morpheus-cloud-mcp
- morpheuswire-cloud-sdk -> https://github.com/House-Epoch/morpheuswire-cloud-sdk
- morpheuswire-homepage -> https://github.com/House-Epoch/morpheuswire-homepage
- morpheuswire-local-electron -> https://github.com/House-Epoch/morpheuswire-local-electron

