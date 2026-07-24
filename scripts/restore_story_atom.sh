#!/bin/sh
set -eu

# Must stay in lockstep with the vendors/story_atom gitlink (see git ls-tree HEAD
# vendors/story_atom) and Dockerfile ARG STORY_ATOM_REF.
# dd783f9 = morpheus after six-dir sublocation views + camera_facing_direction
# (replaces pre-six-dir bcb0457 which only produced north/south/west/east).
story_atom_ref="${STORY_ATOM_REF:-dd783f915edefdd6a18079f3755e060ba40d4242}"
story_atom_dir="/app/vendors/story_atom"

if [ -f "${story_atom_dir}/storyatom/__init__.py" ]; then
  echo "story_atom submodule already present"
  # Surface the pin in build logs so deploy drift is obvious.
  if [ -f "${story_atom_dir}/.story_atom_pin" ]; then
    echo "story_atom pin file: $(cat "${story_atom_dir}/.story_atom_pin")"
  fi
  exit 0
fi

echo "story_atom submodule missing; cloning morpheus @ ${story_atom_ref}"
rm -rf "${story_atom_dir}"

# Railway Metal builders expose service variables as build arguments. Keep the
# token handling in this helper so the Dockerfile build log only shows the
# helper invocation, not an expanded secret-bearing RUN command.
token="${GITHUB_TOKEN:-${GH_TOKEN:-}}"
if [ -z "${token}" ]; then
  echo "FATAL: vendors/story_atom empty and GITHUB_TOKEN not set." >&2
  echo "Railway does not checkout git submodules; set GITHUB_TOKEN on web/worker." >&2
  exit 1
fi

git clone --depth 1 -b morpheus \
  "https://x-access-token:${token}@github.com/houseepoch/story-atom.git" \
  "${story_atom_dir}"
unset token

git -C "${story_atom_dir}" fetch --depth 1 origin "${story_atom_ref}" \
  && git -C "${story_atom_dir}" checkout -q "${story_atom_ref}" \
  || echo "warn: using morpheus tip (pin checkout failed)"
# Record resolved SHA before stripping .git (image has no submodule metadata).
resolved="$(git -C "${story_atom_dir}" rev-parse HEAD 2>/dev/null || echo "${story_atom_ref}")"
printf '%s\n' "${resolved}" > "${story_atom_dir}/.story_atom_pin"
echo "story_atom restored at ${resolved}"
rm -rf "${story_atom_dir}/.git"

test -f "${story_atom_dir}/storyatom/__init__.py" \
  || { echo "FATAL: vendors/story_atom still missing after fetch" >&2; exit 1; }

# Fail closed if the restored tree is still the legacy four-view location agent
# (deploy drift would reintroduce north/south/west/east-only prompts).
if ! grep -q "northwest_view" "${story_atom_dir}/agent_prompts/location_agent.md" 2>/dev/null; then
  echo "FATAL: restored story_atom lacks six-dir northwest_view in location_agent.md" >&2
  echo "Bump STORY_ATOM_REF / Dockerfile ARG to vendors/story_atom gitlink (six-dir pin)." >&2
  exit 1
fi
