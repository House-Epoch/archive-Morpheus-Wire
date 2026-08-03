#!/bin/sh
set -eu

story_atom_ref="${STORY_ATOM_REF:-e962bcf9f1d837fa04006b2077e13eb1acb4a2c5}"
story_atom_dir="/app/vendors/story_atom"

if [ -f "${story_atom_dir}/storyatom/__init__.py" ]; then
  echo "story_atom submodule already present"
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
rm -rf "${story_atom_dir}/.git"

test -f "${story_atom_dir}/storyatom/__init__.py" \
  || { echo "FATAL: vendors/story_atom still missing after fetch" >&2; exit 1; }
