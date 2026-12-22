# Air-gapped / Mirrored Helm Install

For enterprises whose Kubernetes clusters cannot reach `ghcr.io` directly, the chart and image must be mirrored into your internal registry first.

## Step 1 — Mirror the container image

The image is published for linux/amd64 and linux/arm64 under one tag.

```bash
# Pull on a host with internet access. This copies only the host's platform:
# use it when your cluster's nodes have the same CPU architecture as this host.
docker pull ghcr.io/sevakavakians/kato:<version>
docker tag  ghcr.io/sevakavakians/kato:<version> \
            registry.internal.example.com/kato/kato:<version>
docker push registry.internal.example.com/kato/kato:<version>
```

Or copy every platform, registry to registry, with `crane` (faster, no daemon
required) or `docker buildx imagetools create -t registry.internal.example.com/kato/kato:<version> ghcr.io/sevakavakians/kato:<version>`:

```bash
crane copy ghcr.io/sevakavakians/kato:<version> \
           registry.internal.example.com/kato/kato:<version>
```

## Step 2 — Mirror the Helm chart

Pull from the public OCI registry, then push to your internal one. `<chart-version>` is the chart's version. To see the latest, run `helm show chart oci://ghcr.io/sevakavakians/charts/kato` (it prints `version` and the KATO `appVersion`); see [COMPATIBILITY.md](../../charts/kato/COMPATIBILITY.md) for which chart runs which KATO release.

```bash
helm registry login ghcr.io   # only needed once
helm pull oci://ghcr.io/sevakavakians/charts/kato --version <chart-version>
# This produces kato-<chart-version>.tgz in the current directory.

helm registry login registry.internal.example.com
helm push kato-<chart-version>.tgz oci://registry.internal.example.com/charts
```

Alternative: download the `kato-<chart-version>.tgz` artifact from the [GitHub Release](https://github.com/sevakavakians/kato/releases) page and copy it into your network. The release attachment is byte-identical to the OCI artifact.

## Step 3 — Override `image.repository` in values

```yaml
image:
  repository: registry.internal.example.com/kato/kato
  tag: "<version>"
  pullSecrets:
    - name: internal-registry-pull   # if your registry requires auth
```

If you also want the bootstrap Job to use an alternate image (e.g., a hardened/scanned variant), set `bootstrap.image`:

```yaml
bootstrap:
  enabled: true
  image:
    repository: registry.internal.example.com/kato/kato-hardened
    tag: "<version>"
```

## Step 4 — Install from the mirrored chart

```bash
helm install kato oci://registry.internal.example.com/charts/kato \
  --version <chart-version> \
  --namespace kato --create-namespace \
  -f values.yaml \
  --atomic --timeout 5m
```

Or from the `.tgz` directly (no registry login needed):

```bash
helm install kato ./kato-<chart-version>.tgz \
  --namespace kato --create-namespace \
  -f values.yaml \
  --atomic --timeout 5m
```

## Verifying provenance

The container image is signed via cosign keyless. To verify before mirroring:

```bash
cosign verify ghcr.io/sevakavakians/kato:<version> \
  --certificate-identity-regexp '.*' \
  --certificate-oidc-issuer-regexp '.*'
```

(The chart itself is not signed: neither `cosign sign` on the OCI artifact nor Helm GPG provenance is set up.)

The KATO release also publishes an SPDX SBOM as a GitHub Release attachment for vendor risk reviews.

## Notes

- Egress for the `pre-install` Job: the bootstrap Job needs reachability to ClickHouse, Redis, and Qdrant. Confirm your `NetworkPolicy` (if `networkPolicy.enabled=true`) lists those CIDRs in `egressCIDRs`.
- DNS-only egress restrictions: NetworkPolicy egress works on IPs/CIDRs, not DNS hostnames. If your platform team can only give you DNS names, leave `egressCIDRs: []` and rely on the platform's underlying network controls.
