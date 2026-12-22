# Chart ↔ KATO compatibility

The chart `version` and the KATO `appVersion` are versioned independently:

- **`appVersion`** (KATO container image tag) is bumped in lockstep with KATO releases via `bump-version.sh`.
- **`version`** (chart version) is bumped manually in the same commit when chart templates or values change. Patch bump for fixes/docs, minor for added values or for removing deprecated ones (see the breaking change policy below), major for breaking renames.

The chart at any version is supported as long as the pinned `appVersion` line is supported by KATO.

## Which KATO release a chart version runs

Each chart version runs the KATO release in its `appVersion`: the image tag it
uses when `image.tag` is not set. To see both numbers for a published chart:

```bash
helm show chart oci://ghcr.io/sevakavakians/charts/kato --version <chart-version>
```

Leave out `--version` to see the latest chart. `CHANGELOG.md` records what
changed in the chart with each KATO release.

## Breaking change policy

- **Values keys**: deprecated keys remain accepted for one chart-minor cycle (with a `NOTES.txt` warning), then removed in the following minor.
- **Schema migrations**: the bootstrap Job applies the canonical `init.sql` shipped inside the chart. When KATO introduces a schema-breaking change, the chart bumps to a new major.
- **PSS / security defaults**: tightening defaults that could break existing deployments (e.g., new mandatory readOnlyRootFilesystem behavior) only happens on chart-major bumps.

## Choosing a chart version

If you pin a KATO image tag with `image.tag`, use the chart version whose `appVersion` is that release. A chart passes the settings its own `appVersion` reads, and KATO refuses to start when it is given a server setting that has moved to the session or the node, so a chart from another release can fail to start KATO. If you do not set `image.tag`, the chart's `appVersion` is used.
