# Versioning the pipeline

Every run records which code made it: `git describe --tags --dirty` and the
commit hash go into the run's `progress.jsonl` and from there into
`runs.pipeline_version` / `runs.git_commit` in the run database (D55).

Between tags that string reads like `v1.0.0-3-gabc1234`: three commits past
v1.0.0, at commit abc1234. `-dirty` means the checkout had uncommitted changes
when it ran.

## When to cut a tag

Tags are cheap labels, not a release ceremony. Cut one whenever the pipeline
changes in a way you'd want to compare episodes across:

- **PATCH** (v1.0.1): a fix that shouldn't change how episodes look or what
  they cost. A bug fix, a retry, a dependency pin.
- **MINOR** (v1.1.0): a change you'd expect to see in the episodes or the
  spend. A new model, a prompt rewrite, a new render style, a config default.
- **MAJOR** (v2.0.0): a different pipeline. New stages, a new format, a
  storage layout that old runs can't be read with.

## How

On an up-to-date main, after the PR has merged:

```bash
git checkout main && git pull
# bump `version` in pyproject.toml in the same PR as the change, then:
git tag -a v1.1.0 -m "Sonnet 4.6 everywhere, new opener"
git push origin v1.1.0
```

On GitHub you can do the same from Releases → "Draft a new release" → choose
a new tag. A GitHub Release is optional; the tag is what runs record.

## Checking

```bash
git describe --tags            # what the next run will record
pipeline state show            # shared window marker and episode number
```

In the database:

```sql
SELECT run_id, episode_number, pipeline_version FROM runs ORDER BY run_id DESC;
```
