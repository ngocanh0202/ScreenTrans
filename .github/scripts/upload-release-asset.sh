#!/usr/bin/env bash

set -euo pipefail

version=$(bash .github/scripts/build-version.sh)
asset="$1"
draft=$(gh release view "$version" --repo "$GITHUB_REPOSITORY" --json isDraft --jq '.isDraft')
if [[ "$GITHUB_REF_TYPE" != tag || "$draft" != true ]]; then
  echo "::error::Stable assets must be uploaded to the draft release for the tag being built."
  exit 1
fi
gh release upload "$version" "$asset" --repo "$GITHUB_REPOSITORY" --clobber
