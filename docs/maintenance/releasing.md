# KATO Release Process

## Overview

This is the release guide. It covers the automated workflow, maintainer guidance
and best practices.

See also:
- **[Container deployment](../operations/container-deployment.md)** - the container-manager workflow and automated version detection

## Table of Contents
1. [Release Workflow](#release-workflow)
2. [Version Bump Criteria](#version-bump-criteria)
3. [Pre-Release Checklist](#pre-release-checklist)
4. [Automated Release](#automated-release)
5. [Manual Release](#manual-release)
6. [Container Platforms](#container-platforms)
7. [Post-Release Tasks](#post-release-tasks)
8. [Hotfix Process](#hotfix-process)
9. [Rollback Procedure](#rollback-procedure)

## Release Workflow

### Standard Release Cycle

```
1. Development → 2. Feature Complete → 3. Testing → 4. Release → 5. Monitoring
     ↓                   ↓                  ↓            ↓           ↓
  main branch      Feature freeze    All tests pass   Tag & build  Track metrics
```

### Release Timeline

- **Patch releases**: As needed for bug fixes (no schedule)
- **Minor releases**: When significant features are complete
- **Major releases**: Breaking changes or major milestones

## Version Bump Criteria

### MAJOR Version (X.0.0)

Increment when making **incompatible API changes**:

✅ **Examples requiring MAJOR bump:**
- Remove or rename API endpoints
- Change request/response schemas (breaking)
- Remove configuration parameters
- Change core algorithms affecting behavior
- Database schema changes requiring migration
- Modify session management incompatibly

```python
# Breaking change example
# OLD API (v2.x)
POST /observe
{"strings": [...], "vectors": [...]}

# NEW API (v3.0) - Breaking change
POST /sessions/{session_id}/observe
{"strings": [...], "vectors": [...], "emotives": {...}}  # emotives now required
```

### MINOR Version (x.Y.0)

Increment when adding **functionality in backward-compatible manner**:

✅ **Examples requiring MINOR bump:**
- Add new API endpoints
- Add new configuration options (with defaults)
- Add new features
- Performance improvements
- Deprecate features (with warnings, not removal)
- Add optional request/response fields

```python
# Backward-compatible addition
# v2.1.0 - New endpoint, old endpoints still work
POST /sessions/{session_id}/learn   # NEW
POST /sessions/{session_id}/observe # Still works
```

### PATCH Version (x.y.Z)

Increment for **backward-compatible bug fixes**:

✅ **Examples requiring PATCH bump:**
- Fix bugs
- Security patches
- Documentation updates
- Code cleanup/refactoring
- Test improvements
- Dependency updates (no functionality change)

```python
# Bug fix example - v2.0.1
# Fixed: Pattern matching returned duplicates
# No API changes, just internal fix
```

## Pre-Release Checklist

Before releasing, ensure:

### Code Quality
- [ ] All tests pass: `./run_tests.sh --stack up tests/tests/`
- [ ] No linting errors: `make lint`
- [ ] Code coverage acceptable (>80%)
- [ ] No security vulnerabilities: `pip-audit`

### Documentation
- [ ] CHANGELOG.md updated with all changes
- [ ] API documentation reflects changes
- [ ] README.md updated if needed
- [ ] Migration guide written (for breaking changes)

### Testing
- [ ] Unit tests pass
- [ ] Integration tests pass
- [ ] API tests pass
- [ ] Performance tests pass
- [ ] Manual smoke testing complete

### Repository
- [ ] All changes committed
- [ ] On `main` branch
- [ ] Local branch up to date: `git pull origin main`
- [ ] No uncommitted changes: `git status`

### Communication
- [ ] Team notified of pending release
- [ ] Breaking changes communicated clearly
- [ ] Release notes drafted

## Automated Release

### Using Container Manager Agent (Recommended)

The container-manager agent analyzes git history to determine appropriate version bump.

**Workflow:**
```bash
# 1. Ensure all changes are committed
git status

# 2. Ask Claude Code to release
"I've completed the bug fixes. Please release a new version."

# Claude Code will:
# - Analyze git commits since last version
# - Determine bump type (patch/minor/major)
# - Run container-manager.sh with appropriate version
# - Build and push container images
# - Create git tag
```

**What the agent analyzes:**
- Commit messages (conventional commits format)
- Files changed (API files = potential breaking change)
- Nature of changes (adds vs removes vs modifies)
- Test changes
- Documentation updates

### Manual Invocation

```bash
# Patch release (bug fixes)
./container-manager.sh patch "Fix pattern matching bug"

# Minor release (new features)
./container-manager.sh minor "Add new /metrics endpoint"

# Major release (breaking changes)
./container-manager.sh major "Remove deprecated API v1 endpoints"
```

## Manual Release

If you need full control over the release process:

### Step 1: Update Version Numbers

```bash
# Use bump-version.sh
./bump-version.sh patch "Bug fixes"

# Or manually edit:
# - pyproject.toml
# - kato/__init__.py
# - charts/kato/Chart.yaml (appVersion)
```

Then check the Helm chart's own `version` in `charts/kato/Chart.yaml`. Neither
script changes it. Raise it by hand when anything under `charts/kato/`
(templates, values, schema, scripts) changed since the chart was last
published, following the bump rules in `charts/kato/COMPATIBILITY.md`. To see
the published number, run `helm show chart oci://ghcr.io/sevakavakians/charts/kato`.
A `v*` tag publishes the chart as `kato-<version>.tgz` under the number in
`Chart.yaml`, so tagging without raising it publishes the changed chart again
under the old number.

### Step 2: Update CHANGELOG

Move `[Unreleased]` entries to new version section:

```markdown
## [Unreleased]

## [3.0.1] - 2025-11-13

### Fixed
- Pattern matching duplicate results
- Session TTL not extending properly

### Changed
- Optimized Redis connection pooling
```

```bash
git add CHANGELOG.md
git commit -m "docs: update CHANGELOG for v3.0.1"
```

### Step 3: Create Git Tag

```bash
# Create annotated tag
git tag -a v3.0.1 -m "Release v3.0.1: Bug fixes and optimizations"

# Verify tag
git show v3.0.1
```

### Step 4: Push to GitHub

```bash
# Push commits
git push origin main

# Push tag
git push origin v3.0.1
```

### Step 5: Build and Push Container

```bash
# Login to GitHub Container Registry
echo $GITHUB_TOKEN | docker login ghcr.io -u sevakavakians --password-stdin

# Build linux/amd64 and linux/arm64 and push every tag as one multi-platform tag
./build-and-push.sh

# Verify: every tag lists both platforms
docker buildx imagetools inspect ghcr.io/sevakavakians/kato:<version>
docker buildx imagetools inspect ghcr.io/sevakavakians/kato:latest
```

See [Container Platforms](#container-platforms) for what the build needs and how
long it takes.

### Step 6: Create GitHub Release

1. Go to https://github.com/sevakavakians/kato/releases
2. Click "Draft a new release"
3. Select tag: the `v<version>` tag you just pushed
4. Release title: `KATO v<version>`
5. Description: Copy from CHANGELOG.md
6. Publish release

## Container Platforms

Every release image is published for **linux/amd64** and **linux/arm64**. Each
tag (`X.Y.Z`, `X.Y`, `X`, `latest`) is one multi-platform tag, so
`docker pull ghcr.io/sevakavakians/kato:<tag>` gives a native image on Intel/AMD
machines and on ARM machines (Apple Silicon Macs under Docker Desktop, ARM
servers, Windows on ARM). People on amd64 pull exactly what they pulled before.

### How the image is built

`build-and-push.sh` (step 5 of `container-manager.sh`) runs one
`docker buildx build --platform linux/amd64,linux/arm64 --push`:

- **Builder.** A Buildx builder named `kato-multiarch` with the
  `docker-container` driver, created on first use. Docker's default builder
  cannot build a multi-platform image when Docker uses its classic image store.
  Override the name with `KATO_BUILDER`.
- **Emulation.** The platform the build machine is not is built under QEMU
  emulation. Docker Desktop and OrbStack ship it. On a Linux host, install it once
  with `docker run --privileged --rm tonistiigi/binfmt --install arm64`.
- **Base image.** The script resolves `python:3.10-slim` to a digest once and
  builds every platform from that digest, so both platforms of a release share
  one Python release. The digest is recorded in the image's
  `org.opencontainers.image.base.digest` label, next to the version, commit and
  build-date labels.
- **No attestations.** The build runs with `--provenance=false`, so each tag's
  index lists exactly two images, one per platform, and no `unknown/unknown`
  attestation entries.
- **Wheels only.** Every package in `requirements.lock` installs from a prebuilt
  wheel on both platforms (`manylinux …x86_64` and `manylinux …aarch64`); pip
  compiles nothing.
- **Time.** On an Intel Mac (i9, 12 threads) a cold build took 134 s for amd64
  and 634 s for arm64, about 11 minutes for both. Most of the arm64 time is
  `apt-get` and `pip install` running under emulation.
- **Check.** `container-manager.sh` runs `./build-and-push.sh --check` before it
  bumps the version, so a machine that cannot build arm64 stops the release
  before anything is tagged or pushed.

### Building locally

`./build-and-push.sh --no-push` builds this machine's platform only and loads it
into the local image store under the release tags. Do not `docker push` that
image: it would replace a multi-platform tag with a single-platform one. To
publish, run `./build-and-push.sh` without `--no-push`.

`--registry NAME` builds and pushes under another image name. Both options work
together.

### Retagging

Never copy a tag with `docker pull` + `docker tag` + `docker push`: that pushes
only the platform of the machine that ran it. Copy tags in the registry instead,
which keeps every platform:

```bash
docker buildx imagetools create -t ghcr.io/sevakavakians/kato:<new-tag> \
    ghcr.io/sevakavakians/kato:<existing-tag>
```

### Releases published for amd64 only

Releases built before the image became multi-platform carry an amd64 image
only, and they stay that way: arm64 starts with the first release built by the
multi-platform `build-and-push.sh`. If one of the older releases ever needs an
arm64 image, `scripts/add_arm64_to_release.sh` adds it without touching the
release's amd64 image:

```bash
# First into a throwaway tag, to look at:
./scripts/add_arm64_to_release.sh <version> --base python@sha256:<digest> --test-tag <scratch-tag>
# Then for real:
./scripts/add_arm64_to_release.sh <version> --base python@sha256:<digest>
```

It builds arm64 from the git tag `v<version>` on the given `python:3.10-slim`
digest (the one the amd64 image was built from), pushes it by digest only, and
refuses to go on unless the Python version, `pip freeze --all` and every file in
`kato/` match the amd64 image. It then republishes `<version>` (and `X.Y`, `X`
and `latest` only if they still point at that release) as a multi-platform tag
assembled from the existing amd64 digest and the new arm64 digest. The amd64
digest under the tag does not change.

To find the base digest of an old amd64 image, compare its first layers
(`docker image inspect --format '{{json .RootFS.Layers}}'`) with those of
`python:3.10-slim` releases.

## Post-Release Tasks

### Verification

```bash
# 1. Verify container images exist, each with linux/amd64 and linux/arm64
docker buildx imagetools inspect ghcr.io/sevakavakians/kato:<version>
docker buildx imagetools inspect ghcr.io/sevakavakians/kato:<major>
docker buildx imagetools inspect ghcr.io/sevakavakians/kato:latest
docker run --rm --platform linux/arm64 --entrypoint uname ghcr.io/sevakavakians/kato:<version> -m   # aarch64

# 2. Verify version in container
docker run --rm ghcr.io/sevakavakians/kato:<version> \
  python -c "import kato; print(kato.__version__)"

# 3. Test container starts correctly
docker run --rm -p 8000:8000 ghcr.io/sevakavakians/kato:<version> &
sleep 5
curl http://localhost:8000/health

# 4. Verify GitHub release exists
curl -s https://api.github.com/repos/sevakavakians/kato/releases/latest | jq .tag_name
```

### Communication

- [ ] Announce release in team channels
- [ ] Update public documentation sites
- [ ] Send notification to users (for major/minor)
- [ ] Update Docker Hub description (if applicable)

### Monitoring

- [ ] Monitor error rates in production
- [ ] Track deployment success rate
- [ ] Watch for GitHub issues reporting problems
- [ ] Monitor Docker pull metrics

## Hotfix Process

For critical bugs in production:

### Option 1: Hotfix from Main (Recommended)

If `main` branch is stable:

```bash
# 1. Fix bug on main
git checkout main
# ... make fixes ...
git commit -m "fix: critical bug in pattern matching"

# 2. Release patch version
./container-manager.sh patch "Critical bug fix"

# 3. Verify fix
# ... test thoroughly ...
```

### Option 2: Hotfix Branch

If `main` has unreleased changes:

```bash
# 1. Create hotfix branch from last release
git checkout -b hotfix/3.0.2 v3.0.1

# 2. Make fixes
# ... fix bug ...
git commit -m "fix: critical bug"

# 3. Bump version
./bump-version.sh patch "Hotfix: Critical bug"

# 4. Tag and push
git tag -a v3.0.2 -m "Hotfix: Critical bug fix"
git push origin hotfix/3.0.2
git push origin v3.0.2

# 5. Build and deploy
./build-and-push.sh

# 6. Merge back to main
git checkout main
git merge hotfix/3.0.2
git push origin main

# 7. Cleanup
git branch -d hotfix/3.0.2
git push origin --delete hotfix/3.0.2
```

## Rollback Procedure

If a release has critical issues:

### Container Rollback

```bash
# 1. Identify last good version
docker images ghcr.io/sevakavakians/kato

# 2. Point latest back at the last good version, in the registry, so the tag
#    keeps every platform (docker tag + docker push would keep only one)
docker buildx imagetools create -t ghcr.io/sevakavakians/kato:latest \
    ghcr.io/sevakavakians/kato:<version>

# 3. Update deployments
# Kubernetes: kubectl set image deployment/kato kato=ghcr.io/sevakavakians/kato:<version>
# Docker Compose: update docker compose.yml and restart
```

### Git Rollback

```bash
# Option 1: Revert commit (preferred)
git revert v3.0.1
git push origin main

# Option 2: Delete tag (if not deployed)
git tag -d v3.0.1
git push origin --delete v3.0.1
```

### Communication

```markdown
**Rollback Notice: KATO v<version>**

We've rolled back v3.0.1 due to [issue description].

**Action Required:**
- If you deployed v3.0.1, rollback to v3.0.0
- Command: docker pull ghcr.io/sevakavakians/kato:<version>

**Status:** Investigating issue, fix expected in v3.0.2

**Questions:** Contact team at ...
```

## Release Checklist Template

Copy this for each release:

```markdown
## Release Checklist: KATO vX.Y.Z

### Pre-Release
- [ ] All tests pass
- [ ] Code linted and formatted
- [ ] CHANGELOG.md updated
- [ ] Documentation updated
- [ ] Security scan clean
- [ ] Team notified

### Release
- [ ] Version bumped (pyproject.toml, __init__.py, Chart.yaml appVersion)
- [ ] Chart.yaml `version` raised if `charts/kato/` changed since the chart was last published
- [ ] Git tag created
- [ ] Changes pushed to GitHub
- [ ] Container built and pushed (linux/amd64 and linux/arm64)
- [ ] GitHub release created
- [ ] Release notes published

### Post-Release
- [ ] Container verified (`docker buildx imagetools inspect` lists both platforms)
- [ ] Version verified (python -c "import kato...")
- [ ] Health check passes
- [ ] Team notified
- [ ] Monitoring active
- [ ] Documentation updated
```

## Related Documentation

- [Version Management](version-management.md) - Semantic versioning details
- [Changelog Guidelines](changelog-guidelines.md) - Writing changelogs
- [Container Deployment](../operations/container-deployment.md) - container-manager automation details
