# Prepped Modular Content Source (`content-src/`)

Authoring source of truth for Prepped's curriculum and Career Studios so placed seniors,
faculty mentors, and contributors can edit individual units without merge conflicts in
the compiled runtime JSON bundles.

## Directory Layout

- `content-src/curriculum/meta.json` — schema version, levels, editorial review metadata, source register, and canonical lesson order
- `content-src/curriculum/skills.json` — observable skill taxonomy
- `content-src/curriculum/tracks.json` — track definitions
- `content-src/curriculum/units.json` — unit definitions
- `content-src/curriculum/units/<unit_id>.json` — lessons & exercises for each unit (1 file per unit)
- `content-src/career-studios/meta.json` — Career Studio catalog version, review record, and sources
- `content-src/career-studios/studios/<studio_id>.json` — tiered question bank, follow-up trees, and Weak → Average → Strong transcripts per studio

## Contributor Workflow

1. Edit or add a unit file under `content-src/curriculum/units/<unit_id>.json` (and register new units/tracks/skills in the corresponding manifest JSON).
2. Compile and lint the runtime bundles:
   ```bash
   bash scripts/prepped.sh build-content
   ```
   Or directly:
   ```bash
   .venv/bin/python scripts/build_content.py
   ```
3. Check curriculum depth & spoken-exercise mix:
   ```bash
   .venv/bin/python scripts/build_content.py --stats
   ```
4. Verify zero drift and run all tests:
   ```bash
   bash scripts/prepped.sh verify
   ```

> **Do not edit `curriculum/curriculum.v1.json` or `content/career-studios.v1.json` directly.**
> `scripts/build_content.py --check` runs inside `prepped.sh verify` and fails if compiled
> outputs diverge from `content-src/`.
