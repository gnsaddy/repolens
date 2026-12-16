# An index fails when file contents cannot be fetched

### Fixed
- In a blob-less clone (the default), file contents are downloaded in one request before indexing. On git 2.43 (Ubuntu 24.04) the step that finds which contents are missing stopped with "could not fetch ... from promisor remote" instead of listing them, so nothing was downloaded. Each file was then skipped when it could not be read, and the branch finished as **ready** with no code in its index. Missing contents are now found with `git rev-list --missing=print`, which works the same on every git since 2.16.
- When files that should be indexed still cannot be read (the remote refuses to send them, or a token lost access), the index now fails with "could not read N of M files from git", names the first one and keeps the previous index, instead of finishing empty.
- Files that are never indexed (images, binaries, files over the size limit) and submodule entries are no longer read at all, so a blob-less clone no longer downloads them one by one.

### Upgrade notes
- A repository that reads as ready but has far fewer files than expected may have been indexed empty this way: index it again.
