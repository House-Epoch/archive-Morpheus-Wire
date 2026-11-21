# Morpheus Wire and Story Atom archive

The archive branch is `archive-Morpheus-Wire`. Browse each source's default-branch files under `repositories/`. The archive commit graph retains the original commit objects. `remote-inventory.json` maps source branch, tag and pull-request refs to their original Git object IDs. The historical submodule pin index records additional commits needed by older checkouts.

## Restore a source repository

Clone this archive, then run the following from its root with Git and Python 3 installed. Use a new destination path.

```sh
git clone --single-branch --branch archive-Morpheus-Wire https://github.com/House-Epoch/archive-Morpheus-Wire.git
cd archive-Morpheus-Wire
python restore.py story-atom ../restored-story-atom.git
git clone ../restored-story-atom.git ../restored-story-atom
```

The bare restoration contains each recorded ref under its original name. The working clone opens the source's original default branch. The archive also retains historical submodule commits. Old submodule URLs may resolve to renamed repositories. To recover a pinned working tree independently of those URLs, create a new clone of this archive and check out the pin's original commit ID there. Repository visibility and collaborators are administered separately on GitHub.
