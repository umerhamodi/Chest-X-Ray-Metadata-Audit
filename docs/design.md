# Technical design

## Pipeline

```text
Seeded synthetic CSV -> schema and row checks -> SQLite warehouse
                            |                        |
                            +-> quarantine           +-> split/label SQL report
                                                      +-> HTTP JSON -> dashboard
                                                      +-> CSV export
```

The SQLite schema separates patient assignments, images, image-label pairs and quarantine. A SHA-256–based allocation assigns each patient to a single stable split, with approximate 70/15/15 shares. It does not force specific label balance. Images reference an existing patient; repeated labels are normalized to distinct joins. An existing image mapped to another patient is quarantined, rather than silently replacing its owner. Valid label corrections update an existing image, and unchanged images do not create new rows.

The last ten runs distinguish records read, inserted, updated, unchanged and rejected. Only reasons and counts are served to the browser. The export groups label occurrences by split; counts are not necessarily unique per image across labels. An integrity indicator reports foreign-key violations and patient overlap. The input loader, warehouse report and browser app use the same pipeline functions.

## What the tests demonstrate

- Core loader validates headers, handles upserts and prevents conflicting mappings.
- HTTP smoke tests check page assets, export counts, deterministic splits, replay, reset and rejection of unsupported actions/uploads.
- Desktop and mobile screenshots show the actual localhost page after loading the sample. A local Chromium browser test exercised replay, split filtering, reset, and a fresh load. Screenshots are illustrative and not clinical results.

## Moving toward production

Use approved data access and governance, workload-specific validation and de-identification, per-user authorization, audited job queues, protected storage with retention rules, and controlled access for exports. Validate the split strategy against known patient linkage, temporal leakage, site shift and clinically meaningful label coverage. Add real observability and test throughput on authorized data. This compact demo is not a clinical or regulated system and should not ingest personal information.
