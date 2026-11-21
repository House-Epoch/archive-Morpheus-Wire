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

## Owner recovery supplements

The GitHub record index lists captured items by ID. The encrypted GitHub supplement contains the exported issues, pull requests, conversations, reviews, deployment records, workflow run metadata and available artifact ZIPs. These exports support offline inspection. They do not recreate GitHub service identities or settings.

To read a supplement, use Python with the `cryptography` package on the original Windows user profile that created the archive. Its Windows Data Protection key unlocks the encrypted package. Keep that profile and its key backup accessible. To use an independently backed-up package key elsewhere, set `MORPHEUS_ARCHIVE_RECOVERY_KEY` to its URL-safe Base64 Fernet key in that process.

```sh
python recover_private.py owner-recovery/github-records github-records.tar.gz
```

The recovery command checks the complete decrypted file against its recorded SHA-256 digest. Inspect the resulting tar archive in a private location.

## Unpublished work and service records

`local-product-code/recovery.json` maps reviewed working files and historical changes to content under `local-product-code/file-contents/`. `mixed-product-files/` records the source of each selected file from a shared repository.

The `unpublished-base` supplement contains a Git bundle and manifests for staged, unstaged and untracked product files. The `service-history` supplement contains the exported deployment statuses and reviewed CI logs for the four service repositories. The `lucid-lines-records` supplement contains the older Lucid Lines archive's GitHub metadata. Use each directory name with `recover_private.py`. After extracting the unpublished supplement in a private directory, restore its Git bundle using:

```sh
git clone --mirror local-product-preservation.bundle local-product-preservation.git
git -C local-product-preservation.git fsck --full
```

The recovered clone preserves original commits by their IDs. File manifests identify local file states and reviewed exclusions. GitHub does not return configured secret values. Selected CI logs have sensitive assignments redacted. Access to services, original repository URLs, deployment identities and secrets are outside the Git restoration.

To restore all captured original unpublished commits and stashes, decrypt `unpublished-base`, `unpublished-history` and `unpublished-addendum` into a single private directory. Name each resulting tar file after its supplement, for example `unpublished-base.tar.gz`. From the archive clone, run:

```sh
python restore_unpublished.py . ../decrypted-supplements ../restored-unpublished.git
```

The tool restores the bundles in dependency order, reconstructs reference objects, checks each recorded original commit and runs a full Git integrity check. The tar files also contain working-file manifests. For formerly unlinked worktrees, the manifest records the original blob ID for each captured file, including working copies with Windows line endings. The original Git staging state was unavailable for those directories.

[Source outcomes](SOURCE-OUTCOMES.md) lists the exact disposition of every source repository. [Verification receipts](verification.json) record the tested archive revision, the unpublished-work restore checks and each deleted repository ID. The `local-ref-names` owner supplement preserves the additional original branch and tag names found in local checkouts and backups.
