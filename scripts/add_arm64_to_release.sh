#!/usr/bin/env bash
#
# Add a linux/arm64 image to a release that was published for linux/amd64 only.
#
# Releases built before build-and-push.sh became multi-platform have a
# single-platform amd64 image under their tags. This script builds arm64 from
# the release's git tag and republishes each tag as a multi-platform tag whose
# amd64 entry is the existing image, byte for byte (same digest). Nothing is
# rebuilt for amd64.
#
# Usage:
#   ./scripts/add_arm64_to_release.sh VERSION --base IMAGE@sha256:DIGEST [--test-tag TAG]
#
#   VERSION     The release, e.g. 7.2.1. Its git tag vVERSION is built.
#   --base      The python:3.10-slim release the amd64 image was built from,
#               by digest (the Dockerfile's FROM tag has moved since). The
#               script refuses to publish unless the arm64 image has the same
#               Python version, the same `pip freeze --all` and the same kato/
#               files as the amd64 image.
#   --test-tag  Publish the multi-platform image under TAG only, and leave
#               every existing tag as it is. Use this first.
#
# Tags updated without --test-tag: VERSION, and each of MAJOR.MINOR, MAJOR and
# latest that currently points at the same amd64 image as VERSION. A tag that
# has moved on to a later release is left alone.
#
# Environment:
#   KATO_IMAGE    Image name (default: ghcr.io/sevakavakians/kato)
#   KATO_BUILDER  Buildx builder (default: kato-multiarch, docker-container driver)

set -euo pipefail

IMAGE="${KATO_IMAGE:-ghcr.io/sevakavakians/kato}"
BUILDER="${KATO_BUILDER:-kato-multiarch}"
BASE_IMAGE="python:3.10-slim"
VERSION=""
BASE_REF=""
TEST_TAG=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --base) BASE_REF="$2"; shift 2 ;;
        --test-tag) TEST_TAG="$2"; shift 2 ;;
        -*) echo "Unknown option: $1"; exit 1 ;;
        *) VERSION="$1"; shift ;;
    esac
done
if [[ -z "$VERSION" || "$BASE_REF" != *@sha256:* ]]; then
    sed -n '2,30p' "$0"
    exit 1
fi

REPO_ROOT=$(git rev-parse --show-toplevel)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# Print the platforms of a tag as "os/arch=digest" lines; a single-platform
# manifest prints one line for its own config's platform.
platforms() {
    docker buildx imagetools inspect "$1" --raw | python3 -c '
import json, sys, subprocess, hashlib
raw = sys.stdin.buffer.read(); m = json.loads(raw)
if "manifests" in m:
    for x in m["manifests"]:
        p = x.get("platform", {})
        print("%s/%s=%s" % (p.get("os"), p.get("architecture"), x["digest"]))
else:
    cfg = json.loads(subprocess.run(["docker", "buildx", "imagetools", "inspect", sys.argv[1], "--format", "{{json .Image}}"],
                                    capture_output=True, check=True).stdout)
    print("%s/%s=sha256:%s" % (cfg["os"], cfg["architecture"], hashlib.sha256(raw).hexdigest()))
' "$1"
}

# Python version, pip freeze and kato/ file hashes of an image, by digest.
fingerprint() {
    docker run --rm --platform "$2" --entrypoint sh "$1" -c \
        'python -c "import sys; print(sys.version.split()[0])"; pip freeze --all 2>/dev/null; cd /app && find kato -type f | LC_ALL=C sort | xargs sha256sum'
}

echo "== Release ${IMAGE}:${VERSION}"
CURRENT=$(platforms "${IMAGE}:${VERSION}")
echo "$CURRENT"
if [[ $(echo "$CURRENT" | grep -vc '^unknown/') -ne 1 || "$CURRENT" != linux/amd64=* ]]; then
    echo "Error: ${IMAGE}:${VERSION} is not a single linux/amd64 image; nothing to add."
    exit 1
fi
AMD64_DIGEST=${CURRENT#linux/amd64=}

TARGETS=()
if [[ -n "$TEST_TAG" ]]; then
    TARGETS=("$TEST_TAG")
else
    TARGETS=("$VERSION")
    IFS='.' read -r MAJOR MINOR _ <<< "$VERSION"
    for tag in "${MAJOR}.${MINOR}" "${MAJOR}" latest; do
        if [[ "$(platforms "${IMAGE}:${tag}" 2>/dev/null || true)" == "linux/amd64=${AMD64_DIGEST}" ]]; then
            TARGETS+=("$tag")
        else
            echo "Leaving ${IMAGE}:${tag} alone: it no longer points at ${VERSION}."
        fi
    done
fi

echo ""
echo "== Building linux/arm64 from git tag v${VERSION} on ${BASE_REF}"
git -C "$REPO_ROOT" archive "v${VERSION}" | tar -x -C "$WORK"
if [[ "$(grep '^version = ' "$WORK/pyproject.toml" | cut -d'"' -f2)" != "$VERSION" ]]; then
    echo "Error: pyproject.toml at v${VERSION} does not say ${VERSION}"
    exit 1
fi
COMMIT=$(git -C "$REPO_ROOT" rev-parse --short "v${VERSION}^{commit}")
docker buildx inspect "$BUILDER" &> /dev/null || docker buildx create --name "$BUILDER" --driver docker-container > /dev/null
docker buildx build \
    --builder "$BUILDER" \
    --platform linux/arm64 \
    --provenance=false \
    --build-context "${BASE_IMAGE}=docker-image://${BASE_REF}" \
    --label org.opencontainers.image.base.name="docker.io/library/${BASE_IMAGE}" \
    --label org.opencontainers.image.base.digest="${BASE_REF#*@}" \
    --build-arg VERSION="${VERSION}" \
    --build-arg GIT_COMMIT="${COMMIT}" \
    --build-arg BUILD_DATE="$(date -u +"%Y-%m-%dT%H:%M:%SZ")" \
    --build-arg CACHE_BUST="$(date +%s)" \
    --output "type=image,name=${IMAGE},push-by-digest=true,name-canonical=true,push=true" \
    --metadata-file "$WORK/metadata.json" \
    "$WORK"
ARM64_DIGEST=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["containerimage.digest"])' "$WORK/metadata.json")
echo "arm64 image pushed by digest (no tag): ${IMAGE}@${ARM64_DIGEST}"

echo ""
echo "== Comparing arm64 with amd64 (Python, pip freeze --all, kato/ files)"
fingerprint "${IMAGE}@${AMD64_DIGEST}" linux/amd64 > "$WORK/amd64.txt"
fingerprint "${IMAGE}@${ARM64_DIGEST}" linux/arm64 > "$WORK/arm64.txt"
if ! diff "$WORK/amd64.txt" "$WORK/arm64.txt"; then
    echo "Error: the arm64 image differs from the amd64 image (above). No tag was changed."
    exit 1
fi
echo "Identical: Python $(head -1 "$WORK/arm64.txt"), $(grep -c '==' "$WORK/arm64.txt") packages, $(grep -c ' kato/' "$WORK/arm64.txt") kato/ files"

echo ""
echo "== Publishing ${TARGETS[*]}"
for tag in "${TARGETS[@]}"; do
    docker buildx imagetools create -t "${IMAGE}:${tag}" \
        "${IMAGE}@${AMD64_DIGEST}" "${IMAGE}@${ARM64_DIGEST}"
    NOW=$(platforms "${IMAGE}:${tag}")
    if [[ "$(echo "$NOW" | grep '^linux/amd64=')" != "linux/amd64=${AMD64_DIGEST}" \
          || "$(echo "$NOW" | grep '^linux/arm64=')" != "linux/arm64=${ARM64_DIGEST}" ]]; then
        echo "Error: ${IMAGE}:${tag} does not hold the expected digests:"
        echo "$NOW"
        exit 1
    fi
    echo "  ${IMAGE}:${tag}"
    echo "$NOW" | sed 's/^/    /'
done
echo ""
echo "Done. amd64 under these tags is unchanged: ${AMD64_DIGEST}"
