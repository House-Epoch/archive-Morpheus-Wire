# Push the branch & open the PR

The work is committed as a single clean commit on `feat/background-visual-revival`
(parent = your current `dev` @ `d767057`). It's delivered as a git **bundle** so
there are no line-ending surprises — the commit objects are pristine LF.

I couldn't push from here (this session has no GitHub credentials and the repo is
private), so run these on your machine where git + GitHub auth already work.

> Run from the repo root:
> `C:\Users\thriv\Documents\Project Box\Morpheus Wire Environments\morpheuse-wire`

## PowerShell

```powershell
# 0. Clear the stale git lock if present (harmless if it isn't there)
if (Test-Path .git\index.lock) { Remove-Item .git\index.lock -Force }

# 1. Pull the prepared branch out of the bundle (no network needed)
git fetch ".\BV_REVIVAL.bundle" feat/background-visual-revival:feat/background-visual-revival

# 2. Push it to GitHub
git push -u origin feat/background-visual-revival
```

## Open the PR

If you have the GitHub CLI:

```powershell
gh pr create --base dev --head feat/background-visual-revival `
  --title "Revive constrained per-frame background_visual (happenings-only overlay)" `
  --body-file BV_REVIVAL_PR.md
```

Otherwise open this compare URL and click **Create pull request** (the description
text is in `BV_REVIVAL_PR.md` — paste it in):

```
https://github.com/houseepoch/morpheuse-wire/compare/dev...feat/background-visual-revival?expand=1
```

## Subscribe to it

- As the PR **author** you're auto-subscribed (you'll get review/comment notifications).
- To be explicit, open the PR → right sidebar → **Notifications → Subscribe**.
- `gh` alternative: `gh pr view feat/background-visual-revival --web` then Subscribe.

## Verify (optional)

```powershell
git log --oneline dev..feat/background-visual-revival   # one commit: 41d226d
```

## Cleanup (after pushing)

These are scratch deliverables, not part of the PR — delete them once you're done:

```powershell
Remove-Item BV_REVIVAL.bundle, BV_REVIVAL.diff, BV_REVIVAL_PR.md, BV_REVIVAL_PUSH_STEPS.md
```

`BV_REVIVAL.diff` is just the human-readable diff if you want to eyeball the change
before pushing.
