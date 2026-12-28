#!/usr/bin/env bash
set -euo pipefail
cd dist/packages
tag=${BUILD_TAG:?}
repo="repos/${GITHUB_REPOSITORY:?}"
check_refs() {
    [[ $(gh api "$repo" --jq .visibility) == public ]]
    [[ $(gh api "$repo/commits/$tag" --jq .sha) == "$GITHUB_SHA" ]]
    [[ $(gh api "$repo/commits/main" --jq .sha) == "$GITHUB_SHA" ]]
}
check_refs
# Never overwrite a published release or resume an unverified draft.
existing=$(gh api --paginate "$repo/releases" --jq '.[].tag_name')
if grep -Fxq "$tag" <<< "$existing"; then
    echo "Release or draft already exists for $tag" >&2
    exit 1
fi
# GitHub converts spaces in asset names to periods.
for file in *.zip *.tar.gz; do
    mv -- "$file" "${file// /.}"
done
sed -i 's/  PIA to qB Port-/  PIA.to.qB.Port-/' SHA256SUMS
sha256sum --strict -c SHA256SUMS
gh release create "$tag" --draft --verify-tag --title "$tag" --generate-notes ./*.zip ./*.tar.gz SHA256SUMS
verify_downloads() {
    local destination
    destination=$(mktemp -d)
    gh release download "$tag" --dir "$destination"
    cmp SHA256SUMS "$destination/SHA256SUMS"
    (cd "$destination" && sha256sum --strict -c SHA256SUMS)
}
verify_downloads
check_refs
gh release edit "$tag" --draft=false
verify_downloads
