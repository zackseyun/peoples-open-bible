# Operational lanes and publication ownership

The active `publish-pob.yml` validates the exact checkout and verifies the Azure
release. It does not impersonate a publisher. The AKS publisher owns emission of
native reader files, and the separate Azure website publication checks its
current inputs. The read side has no cloud login or invalidation permission.
This replaces the previous active publication path, not the editorial process.

- Only reviewed translation tallies and the main release gate count. A
  native reader publication requires the Azure static origin and the public
  Front Door to agree on the manifest **and** payload for the expected SHA or
  a verified descendant on the checked-out history. A stale or unrecognizable
  release is not accepted. An unrelated PR or a branch dispatch cannot publish.
- The website bundles the content in its own format, with approved normalization
  and restorations; a direct cross-format digest or counts comparison is
  incorrect. Instead, require the same commit, upstream edition and compiler,
  validate each payload against its own manifest and verify the site download
  against the digest the website published. Then read the manifests again to
  rule out a release racing the check.
- The app scheduler currently checks hourly at minute 8 UTC. The website
  build schedule and editorial admission can defer a rebuild. Verification
  exits as soon as both public receipts are consistent. No fixed hold.
  A timeout is not a reason to rerun a publisher or restore a stale release.
- For an immediate read-only check on a clean checkout of main,
  `bash scripts/publish_pob.sh` probes once by default. A full TARGET_SHA
  can select an ancestor on the approved branch. An operator checking only the
  native reader can set `POB_SKIP_WEBSITE_SYNC=1`; the legacy manual workflow
  input `skip_website_sync` now has this meaning. It never requests a website
  write; it does not disable the website scheduler. The historical
  `scripts/trigger_website_pob_sync.sh` entry point also only checks.
- On failure, check the last successful AKS publisher job, then the two public
  release stamps. If the origin is current but the web edge is stale, check
  the Azure edge purge and website publication receipts. A checker must not
  force an overwrite. Do not run the historical CodeBuild setup for this lane.
  Revert code through the normal protected process; do not restore an AWS
  upload over an active Azure publisher or discard older revision evidence.

Other workflows are separate. See the corpus-integrity gate, regeneration
workflows and historical notes in docs/CODEBUILD_OPERATIONS.md; this switch
does not retire the data-store bridge or declare summary, status, embedding,
website and infrastructure projects safe to delete.
