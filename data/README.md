# Data

- `raw/`: the **official** challenge dataset, exactly as published. It is
  **downloaded, not committed**: the dataset has no redistribution licence
  (docs/DECISIONS.md D-013). Never edit these files: the validator checks
  their pinned SHA-256 checksums.
- `processed/`: canonical files generated from `raw/` by
  `backend/scripts/prepare_dataset.py`. They can always be regenerated, so
  only `processed/manifest.json` (ids, counts, checksums, validation results,
  no descriptions) is committed.

```powershell
cd backend
python scripts\fetch_dataset.py      # -> data\raw\twiggy_genie_v1\
python scripts\validate_dataset.py
python scripts\prepare_dataset.py    # -> data\processed\
```

Project rules 9 and 11: no restaurant, menu or dish record may be invented.
Every record comes from the official dataset. See `docs/DATASET.md` for the
schema, the measured facts and every normalisation policy.
