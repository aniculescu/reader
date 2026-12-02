# Release manifest

```yaml
schema_version: 1
release:
  id: ""
  ga: ""
  title: ""
  version: ""
  date: ""
inputs:
  approved_master: ""
  source_witnesses: []
  correction_ledger: ""
  dictionary_release: ""
  template: ""
  cover_manifest: ""
outputs:
  docx: ""
  epub: ""
  pdf: ""
  covers: []
checks:
  source_completeness: pending
  docx_package: pending
  docx_schema: pending
  word_render: pending
  epub_structure: pending
  epubcheck: pending
  print_preflight: pending
  cover_validation: pending
  metadata_consistency: pending
hashes: {}
warnings: []
failures: []
```

Use `pass`, `warning`, `fail`, `not_applicable`, or `pending` for check results. Record
the command, tool version, and evidence path for every automated check in the completed
manifest or its associated audit report.
