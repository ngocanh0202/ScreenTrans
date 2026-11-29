#!/usr/bin/env bash
# Use the release tag on a tagged build and its highest stable ancestor on a preview build.
set -euo pipefail
pattern='^v(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)$'
if [[ "$GITHUB_REF_TYPE" == tag ]]; then
  if [[ ! "$GITHUB_REF_NAME" =~ $pattern ]]; then
    echo "A stable release requires a vMAJOR.MINOR.PATCH tag" >&2
    exit 1
  fi
  printf '%s\n' "$GITHUB_REF_NAME"
else
  git tag --merged HEAD --sort=-version:refname | awk -v re="$pattern" '$0 ~ re && !found { print; found=1 } END { if (!found) print "v0.0.0" }'
fi
