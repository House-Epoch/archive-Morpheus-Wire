#!/bin/sh
set -eu

story_atom_dir="/app/vendors/story_atom"
pin_file="/app/vendors/STORY_ATOM_REF"

# Single pin source: vendors/STORY_ATOM_REF, which tests keep equal to the
# submodule gitlink and which core.vendor_pins reads at runtime. A deploy
# variable STORY_ATOM_REF still overrides it (that is the documented escape
# hatch, and also the documented way this has drifted before -- see
# docs/01-architecture/Story Atom Runner.md). Never bake a second default here.
story_atom_ref="${STORY_ATOM_REF:-}"
if [ -z "${story_atom_ref}" ]; then
  if [ -f "${pin_file}" ]; then
    story_atom_ref="$(tr -cd '0-9a-fA-F' < "${pin_file}")"
  fi
fi
case "${story_atom_ref}" in
  [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]*) ;;
  *)
    echo "FATAL: no Story Atom pin: STORY_ATOM_REF is unset and ${pin_file} is missing or malformed." >&2
    exit 1
    ;;
esac
ref_stamp="${story_atom_dir}/.story_atom_ref"

# Identity is not runnability. Every other check here answers "is this the
# right commit?"; none answers "does this parse on the interpreter that will
# run it?".
#
# Story Atom is developed on 3.12 (see its AGENTS.md) and, since
# docs/01-architecture/Reliability Contract.md rule 7, so is this image. While the
# image was on 3.11, 3.12-only f-string syntax (PEP 701) took down every
# atom_outline job at `import storyatom.package.outline` more than once. The
# compile check stays: it is the only honest guard if the two ever drift again.
#
# This cannot be caught from a 3.12 machine. ast.parse(feature_version=(3,11))
# does NOT reject it -- 3.12 changed the f-string tokenizer, not the grammar,
# and feature_version only gates grammar. Compiling with the real interpreter
# is the only honest check, so do it here, where the interpreter and the bytes
# that ship are both the production ones. A bad pin then fails the build
# instead of failing every job that touches the vendor.
verify_story_atom_compiles() {
  echo "checking story_atom parses on $(python -V 2>&1)"
  if ! python -m compileall -q "${story_atom_dir}/storyatom"; then
    echo "FATAL: story_atom ${story_atom_ref} does not compile on $(python -V 2>&1)." >&2
    echo "The vendor must parse on this image's interpreter. Fix it upstream and re-pin." >&2
    exit 1
  fi
}

# The installed ref, however this tree got here. `.git` is stripped after a
# clone (below) to keep the runtime image small, so the stamp file is the only
# durable record; a real submodule checkout still has `.git` to ask.
installed_ref=""
if [ -f "${ref_stamp}" ]; then
  installed_ref="$(cat "${ref_stamp}" 2>/dev/null || echo "")"
elif [ -d "${story_atom_dir}/.git" ]; then
  installed_ref="$(git -C "${story_atom_dir}" rev-parse HEAD 2>/dev/null || echo "")"
fi

# "The package exists" is NOT "the pinned version exists". Treating it as such
# let a stale vendor tree -- a Railway checkout that did populate the submodule,
# a cached layer, an older STORY_ATOM_REF build arg -- survive every rebuild
# while the wire went on sending it phase names it had never heard of. Live on
# 2026-08-04: stage 3 died with `argparse` exit 2 on `--phases cut` and
# `--phases pages` because the image still carried a pre-per-scope Story Atom
# whose PHASE_ORDER had neither.
if [ -f "${story_atom_dir}/storyatom/__init__.py" ] \
  && [ "${installed_ref}" = "${story_atom_ref}" ]; then
  echo "story_atom present at pinned ref ${story_atom_ref}"
  # Also gate the reuse path: a cached layer or a Railway checkout that did
  # populate the submodule reaches production without ever being cloned here.
  verify_story_atom_compiles
  exit 0
fi

if [ -f "${story_atom_dir}/storyatom/__init__.py" ]; then
  echo "story_atom present at '${installed_ref:-unknown}' but pin is ${story_atom_ref}; re-cloning"
else
  echo "story_atom submodule missing; cloning main @ ${story_atom_ref}"
fi
rm -rf "${story_atom_dir}"

# Railway Metal builders expose service variables as build arguments. Keep the
# token handling in this helper so the Dockerfile build log only shows the
# helper invocation, not an expanded secret-bearing RUN command.
token="${GITHUB_TOKEN:-${GH_TOKEN:-}}"
if [ -z "${token}" ]; then
  echo "FATAL: vendors/story_atom empty and GITHUB_TOKEN/GH_TOKEN not set." >&2
  echo "Railway does not checkout git submodules; set GITHUB_TOKEN or GH_TOKEN on web/worker." >&2
  exit 1
fi

# Story Atom's integration line for this repo is main. The historical
# `morpheus` branch is weeks behind and must not be the clone default.
git clone --depth 1 -b main \
  "https://x-access-token:${token}@github.com/House-Epoch/story-atom.git" \
  "${story_atom_dir}"
unset token

# The pin may already be the main tip, in which case the explicit fetch is
# redundant and may fail harmlessly. What matters is where HEAD ends up.
git -C "${story_atom_dir}" fetch --depth 1 origin "${story_atom_ref}" 2>/dev/null \
  && git -C "${story_atom_dir}" checkout -q "${story_atom_ref}" 2>/dev/null \
  || echo "warn: direct pin fetch failed; checking whether the clone tip is the pin"

head_ref="$(git -C "${story_atom_dir}" rev-parse HEAD 2>/dev/null || echo "")"
if [ "${head_ref}" != "${story_atom_ref}" ]; then
  # Shipping the morpheus tip when the pin is unreachable is exactly the silent
  # version drift this script exists to prevent. Fail the build instead.
  echo "FATAL: story_atom is at '${head_ref:-unknown}', expected pin ${story_atom_ref}." >&2
  exit 1
fi

printf '%s\n' "${story_atom_ref}" > "${ref_stamp}"
rm -rf "${story_atom_dir}/.git"

test -f "${story_atom_dir}/storyatom/__init__.py" \
  || { echo "FATAL: vendors/story_atom still missing after fetch" >&2; exit 1; }
verify_story_atom_compiles
echo "story_atom installed at ${story_atom_ref}"
