# Reviews of a new commit show what is new and what was fixed

### Added
- Each review finding has a short id made from the reviewer, the file and the code it quotes, so the same problem keeps its id when code moves or the model words it differently.
- When a pull request is reviewed again after a new commit, the draft comment marks findings that are **new**, lists the ones already reported by title under **Still open from the last review**, and lists the ones that are gone under **Fixed since** the last reviewed commit. A finding is called fixed only when the same reviewer finished and read that file again, or the file was removed.

- The comparison is with the last review comment that was **posted**. A draft that is waiting or was archived does not count, so its findings are told in full again.

### Upgrade notes
- Reviews saved before this version have no ids; their ids are worked out the same way when a new review is compared with them.
