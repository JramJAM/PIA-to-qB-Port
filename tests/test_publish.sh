#!/usr/bin/env bash
# Exercise the publication path in a disposable directory with a shell-only gh stub.
set -euo pipefail
script="$PWD/scripts/publish.sh"
export BUILD_TAG=20240131 GITHUB_SHA=sample GITHUB_REPOSITORY=example/sample
sandbox=$(mktemp -d)
cd "$sandbox"
mkdir -p dist/packages remote
export remote="$sandbox/remote" TMPDIR="$sandbox"
printf 'windows' > "dist/packages/PIA to qB Port-Windows-$BUILD_TAG.zip"
printf 'linux' > "dist/packages/PIA to qB Port-Linux-$BUILD_TAG.tar.gz"
(cd dist/packages && sha256sum ./*.zip ./*.tar.gz | sed 's|  ./|  |' > SHA256SUMS)
function gh() {
    case "$1 $2" in
        "api repos/example/sample") echo public ;;
        "api repos/example/sample/commits/"*) echo sample ;;
        "api --paginate") echo "${existing_tag:-}" ;;
        "release create") cp ./*.zip ./*.tar.gz SHA256SUMS "$remote/" ;;
        "release download") cp "$remote"/* "$5/" ;;
        "release edit") touch "$remote/published" ;;
        *) exit 2 ;;
    esac
}
export -f gh
if existing_tag=$BUILD_TAG bash "$script"; then exit 1; fi
if GITHUB_SHA=wrong bash "$script"; then exit 1; fi
test ! -e "$remote/published"
bash "$script"
test -e "$remote/published"
