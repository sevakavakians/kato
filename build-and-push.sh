#!/bin/bash
set -e

# Container Image Build and Push Script for KATO
# Builds the image for linux/amd64 and linux/arm64 with Docker Buildx and pushes
# every tag as one multi-platform tag, so `docker pull` gives a native image on
# Intel/AMD and on ARM machines (Apple Silicon, ARM servers, Windows on ARM).
# Usage: ./build-and-push.sh [--no-push] [--registry REGISTRY] [--check]
#
#   --no-push            Build for this machine's platform only and load the image
#                        into the local Docker image store under the same tags.
#                        Nothing is pushed.
#   --registry REGISTRY  Image name to build and push instead of
#                        ghcr.io/sevakavakians/kato.
#   --check              Only check that this machine can build every platform
#                        (Buildx, builder, emulation, base image), then exit.
#
# Environment:
#   KATO_BUILDER    Buildx builder to use (default: kato-multiarch; created with
#                   the docker-container driver if it does not exist).
#   KATO_PLATFORMS  Platforms to push (default: linux/amd64,linux/arm64).

# Configuration
IMAGE_NAME="ghcr.io/sevakavakians/kato"
NO_PUSH=false
CUSTOM_REGISTRY=""
CHECK_ONLY=false
BUILDER="${KATO_BUILDER:-kato-multiarch}"
PLATFORMS="${KATO_PLATFORMS:-linux/amd64,linux/arm64}"
BASE_IMAGE="python:3.10-slim"   # must match the Dockerfile's FROM

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --no-push)
            NO_PUSH=true
            shift
            ;;
        --registry)
            CUSTOM_REGISTRY="$2"
            shift 2
            ;;
        --check)
            CHECK_ONLY=true
            shift
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: ./build-and-push.sh [--no-push] [--registry REGISTRY] [--check]"
            exit 1
            ;;
    esac
done

# Use custom registry if provided
if [[ -n "$CUSTOM_REGISTRY" ]]; then
    IMAGE_NAME="$CUSTOM_REGISTRY"
fi

# Extract version from pyproject.toml
if [[ ! -f "pyproject.toml" ]]; then
    echo "Error: pyproject.toml not found"
    exit 1
fi

VERSION=$(grep '^version = ' pyproject.toml | cut -d'"' -f2)
if [[ -z "$VERSION" ]]; then
    echo "Error: Could not extract version from pyproject.toml"
    exit 1
fi

if ! grep -q "^FROM ${BASE_IMAGE}\$" Dockerfile; then
    echo "Error: Dockerfile no longer starts FROM ${BASE_IMAGE}; update BASE_IMAGE in $0"
    exit 1
fi

# Get git information
GIT_COMMIT=$(git rev-parse --short HEAD 2>/dev/null || echo "unknown")
BUILD_DATE=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
CACHE_BUST=$(date +%s)

# Parse semantic version
IFS='.' read -r MAJOR MINOR PATCH <<< "${VERSION}"

# Handle pre-release versions (e.g., 2.0.0-beta.1)
if [[ "$PATCH" == *"-"* ]]; then
    PATCH_BASE=$(echo "$PATCH" | cut -d'-' -f1)
    PRERELEASE=$(echo "$PATCH" | cut -d'-' -f2)
    echo "Building KATO version ${VERSION} (pre-release: ${PRERELEASE}, commit: ${GIT_COMMIT})"
else
    PATCH_BASE="$PATCH"
    PRERELEASE=""
    echo "Building KATO version ${VERSION} (commit: ${GIT_COMMIT})"
fi

# Buildx and a builder that can produce multi-platform images. The default
# "docker" driver cannot when Docker uses its classic image store, so use a
# docker-container builder of our own.
if ! docker buildx version &> /dev/null; then
    echo "Error: Docker Buildx not found. It ships with Docker Desktop and the docker-buildx-plugin package."
    exit 1
fi

if [[ "$NO_PUSH" == "true" ]]; then
    # Only this machine's platform: a multi-platform image cannot be loaded
    # into the classic image store, and emulated builds are slow.
    PLATFORMS="linux/$(docker version --format '{{.Server.Arch}}')"
fi

if ! docker buildx inspect "$BUILDER" &> /dev/null; then
    echo "Creating Buildx builder '${BUILDER}' (docker-container driver)..."
    docker buildx create --name "$BUILDER" --driver docker-container > /dev/null
fi
BUILDER_PLATFORMS=$(docker buildx inspect --bootstrap "$BUILDER" | grep '^Platforms:' | head -1)
IFS=',' read -r -a WANTED <<< "$PLATFORMS"
for platform in "${WANTED[@]}"; do
    if [[ "$BUILDER_PLATFORMS" != *"$platform"* ]]; then
        echo "Error: builder '${BUILDER}' cannot build ${platform}."
        echo "  ${BUILDER_PLATFORMS}"
        echo "  On an Intel/AMD Linux host, install QEMU emulation first:"
        echo "    docker run --privileged --rm tonistiigi/binfmt --install arm64"
        exit 1
    fi
done

# Resolve the base image once and build every platform from that digest, so
# all platforms of a release share one base release, and record it.
BASE_DIGEST=$(docker buildx imagetools inspect "$BASE_IMAGE" --format '{{json .Manifest}}' \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])')
if [[ "$BASE_DIGEST" != sha256:* ]]; then
    echo "Error: could not resolve ${BASE_IMAGE} to a digest"
    exit 1
fi
BASE_REF="docker.io/library/${BASE_IMAGE%%:*}@${BASE_DIGEST}"

if [[ "$CHECK_ONLY" == "true" ]]; then
    echo "Build check passed: builder '${BUILDER}' builds ${PLATFORMS}; ${BASE_IMAGE} = ${BASE_REF}"
    exit 0
fi

echo "Image name: ${IMAGE_NAME}"
echo "Build date: ${BUILD_DATE}"
echo "Git commit: ${GIT_COMMIT}"
echo "Platforms:  ${PLATFORMS}"
echo "Base image: ${BASE_IMAGE} = ${BASE_REF}"
echo "Builder:    ${BUILDER}"
echo ""

# Build tags array
TAGS=()
TAGS+=("-t" "${IMAGE_NAME}:${VERSION}")

# Only add rolling tags for non-pre-release versions
if [[ -z "$PRERELEASE" ]]; then
    TAGS+=("-t" "${IMAGE_NAME}:${MAJOR}.${MINOR}")
    TAGS+=("-t" "${IMAGE_NAME}:${MAJOR}")
    TAGS+=("-t" "${IMAGE_NAME}:latest")
    echo "Tags to be created:"
    echo "  - ${IMAGE_NAME}:${VERSION} (specific version)"
    echo "  - ${IMAGE_NAME}:${MAJOR}.${MINOR} (minor version)"
    echo "  - ${IMAGE_NAME}:${MAJOR} (major version)"
    echo "  - ${IMAGE_NAME}:latest (latest stable)"
else
    echo "Pre-release detected - only tagging with specific version:"
    echo "  - ${IMAGE_NAME}:${VERSION}"
fi

if [[ "$NO_PUSH" == "false" ]]; then
    OUTPUT=(--push)
    echo ""
    echo "Building ${PLATFORMS} and pushing..."
    echo "(Platforms other than this machine's are built under emulation, which is slower.)"
else
    OUTPUT=(--load)
    echo ""
    echo "Building ${PLATFORMS} only (--no-push)..."
fi

# Build image with metadata. A multi-platform build pushes one manifest list
# per tag, so the push happens here, not as separate `docker push` calls.
docker buildx build \
  --builder "$BUILDER" \
  --platform "$PLATFORMS" \
  --provenance=false \
  --build-context "${BASE_IMAGE}=docker-image://${BASE_REF}" \
  --label org.opencontainers.image.base.name="docker.io/library/${BASE_IMAGE}" \
  --label org.opencontainers.image.base.digest="${BASE_DIGEST}" \
  --build-arg VERSION="${VERSION}" \
  --build-arg GIT_COMMIT="${GIT_COMMIT}" \
  --build-arg BUILD_DATE="${BUILD_DATE}" \
  --build-arg CACHE_BUST="${CACHE_BUST}" \
  "${TAGS[@]}" \
  "${OUTPUT[@]}" \
  .

echo ""
echo "Build completed successfully!"

if [[ "$NO_PUSH" == "false" ]]; then
    # Every pushed tag must carry every platform.
    PUSHED_TAGS=("${VERSION}")
    if [[ -z "$PRERELEASE" ]]; then
        PUSHED_TAGS+=("${MAJOR}.${MINOR}" "${MAJOR}" "latest")
    fi
    echo ""
    echo "Verifying pushed tags..."
    for tag in "${PUSHED_TAGS[@]}"; do
        FOUND=$(docker buildx imagetools inspect "${IMAGE_NAME}:${tag}" --format '{{json .Manifest}}' \
            | python3 -c 'import json,sys; m=json.load(sys.stdin); print(",".join(sorted("%s/%s" % (x["platform"]["os"], x["platform"]["architecture"]) for x in m.get("manifests", []) if x.get("platform", {}).get("os") != "unknown")))')
        for platform in "${WANTED[@]}"; do
            if [[ ",${FOUND}," != *",${platform},"* ]]; then
                echo "Error: ${IMAGE_NAME}:${tag} is missing ${platform} (has: ${FOUND:-none})"
                exit 1
            fi
        done
        echo "  ${IMAGE_NAME}:${tag}  ${FOUND}"
    done

    echo ""
    echo "Successfully pushed ${IMAGE_NAME}:${VERSION}"
    echo ""
    echo "You can pull this image with:"
    echo "  docker pull ${IMAGE_NAME}:${VERSION}"
    if [[ -z "$PRERELEASE" ]]; then
        echo "  docker pull ${IMAGE_NAME}:${MAJOR}.${MINOR}"
        echo "  docker pull ${IMAGE_NAME}:${MAJOR}"
        echo "  docker pull ${IMAGE_NAME}:latest"
    fi
else
    echo ""
    echo "Skipping push (--no-push flag set)"
    echo "The local image is ${PLATFORMS} only. Do not 'docker push' it: that would"
    echo "replace the multi-platform tag with a single-platform one. To publish, run"
    echo "  ./build-and-push.sh${CUSTOM_REGISTRY:+ --registry ${CUSTOM_REGISTRY}}"
fi

echo ""
echo "Done!"
