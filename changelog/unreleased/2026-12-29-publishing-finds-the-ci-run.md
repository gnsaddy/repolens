# Publishing no longer misses a CI run that passed

### Fixed
- The CD workflow checks the result of every CI run of the commit instead of asking GitHub only for the successful ones. GitHub left the passing run of the 0.2.6 release out of that list, so nothing was published.
