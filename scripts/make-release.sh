#!/usr/bin/env bash
# Build release assets and publish a GitHub release.
#
#   scripts/make-release.sh v0.3.0 [--artifacts /srv/minepanel/artifacts] [--notes-file notes.md] [--draft]
#
# Produces in dist/:
#   minepanel-<tag>.tar.gz                  application source (git archive of HEAD)
#   minepanel-auth-artifacts-<tag>.tar.gz   prebuilt login-mod adapters (catalog.json + jars/)
#   install.sh                              installer/updater pinned to <tag>
#   SHA256SUMS
# then uploads them with `gh release create`.
set -euo pipefail
cd "$(dirname "$0")/.."

TAG="${1:?usage: make-release.sh <tag> [--artifacts DIR] [--notes-file FILE] [--draft]}"; shift
ARTIFACTS="${PANEL_DATA:-/srv/minepanel}/artifacts"
NOTES=""
DRAFT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --artifacts) ARTIFACTS="$2"; shift 2 ;;
    --notes-file) NOTES="$2"; shift 2 ;;
    --draft) DRAFT="--draft"; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done

command -v gh >/dev/null || { echo "gh (GitHub CLI) is required" >&2; exit 1; }
REPO="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
VERSION_PY="$(sed -n "s/^__version__ = '\(.*\)'/\1/p" manager/__init__.py)"
[ "v$VERSION_PY" = "$TAG" ] || { echo "manager/__init__.py version ($VERSION_PY) does not match $TAG" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "Working tree is not clean" >&2; exit 1; }
[ -f "$ARTIFACTS/catalog.json" ] || { echo "No catalog.json in $ARTIFACTS (run deploy/build-auth.sh first)" >&2; exit 1; }

rm -rf dist && mkdir -p dist
git archive --format=tar.gz --prefix=minepanel/ -o "dist/minepanel-$TAG.tar.gz" HEAD
tar -czf "dist/minepanel-auth-artifacts-$TAG.tar.gz" -C "$ARTIFACTS" catalog.json jars
sed -e "s#@REPO@#$REPO#g" -e "s#@VERSION@#$TAG#g" install.sh > dist/install.sh
chmod +x dist/install.sh
( cd dist && sha256sum minepanel-"$TAG".tar.gz minepanel-auth-artifacts-"$TAG".tar.gz install.sh > SHA256SUMS )

git tag -a "$TAG" -m "MinePanel $TAG" 2>/dev/null || true
git push origin "$TAG"

notes_args=(--generate-notes)
[ -n "$NOTES" ] && notes_args=(--notes-file "$NOTES")
gh release create "$TAG" dist/* --title "MinePanel $TAG" "${notes_args[@]}" $DRAFT
echo "Released $TAG: https://github.com/$REPO/releases/tag/$TAG"
