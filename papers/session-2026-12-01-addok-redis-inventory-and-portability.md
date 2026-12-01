# Addok/Redis inventory and portability

Date: 2026-12-01. The earlier turns in this conversation were on 2026-11-23.

## Objective

Inspect the isochrone project's Addok/Redis installation, determine which files
were downloaded or generated, assess whether sending the project folder would
be sufficient for another user, and explain how Redis could be moved entirely
inside the project.

## Decisions

- No code or project data was modified.
- Addok's Python environment, SQLite database, and configuration were treated
  as belonging to the project, as requested by the user.
- Redis was treated as an external dependency because its executable,
  configuration, primary snapshot, temporary snapshots, and log lived under
  Homebrew paths.
- Sending the folder unchanged was not considered sufficient. The Redis data
  and runtime were missing, and the Python virtual environment contained
  absolute user-specific paths.
- The proposed self-contained layout was:

  ```text
  vendor/redis/bin/redis-server
  vendor/redis/lib/libzstd.1.dylib
  vendor/redis/lib/libssl.4.dylib
  vendor/redis/lib/libcrypto.4.dylib
  scripts/general/redis.conf
  data/redis/dump.rdb
  ```

- The corresponding plan was to point the server launcher at the vendored
  executable and configuration, start it with the project root as its working
  directory, and place Redis's persistent directory inside the project.
- Only a minimal Redis configuration was considered necessary. Redis modules,
  Sentinel, benchmark tools, and the CLI were not required by Addok.

## Rejected alternatives

- Removing the isochrone datasets was rejected because the user confirmed that
  the isochrone is the project's core purpose.
- Replacing local geocoding with a public address API was rejected because it
  did not address the requested local packaging.
- Deleting or filtering only `addok.db` was rejected because the Redis index
  and SQLite document store must remain consistent.
- Copying only the Homebrew `redis-server` binary was rejected because it
  dynamically depends on external Homebrew libraries.
- Continuing to rely on Homebrew was ruled out for the proposed portable setup.

## Tests and comparisons

- Measured the main artifacts:
  - `data/addok.db`: 2.44 GB.
  - Redis `dump.rdb`: 880,155,247 bytes.
  - Addok virtual environment: about 24 MB and 1,821 regular files.
  - Homebrew Redis installation: about 25 MB.
  - Redis temporary RDB files: approximately 351 MiB combined.
- Checked the virtual environment metadata and executable shebang. They
  contained absolute paths under `/Users/eyquem`, confirming that the
  environment was not directly portable.
- Used `otool -L` on `redis-server`. It depended on zstd, OpenSSL SSL, OpenSSL
  crypto, and macOS system libraries.
- Scanned the Addok SQLite documents and counted their geographic coverage:
  - 2,467,185 documents total.
  - 46,652 overseas documents, or 1.89%.
  - 52,318,257 compressed Addok bytes associated with overseas records, or
    2.61% of document data.
- No functional geocoding test or clean-machine installation test was run.

## Results

- Addok's local components were present inside the project, subject to the
  user's stated assumption that the correct Python version is available.
- Redis was not self-contained. A recipient would be missing at least:
  - `redis-server`;
  - the Redis configuration;
  - `dump.rdb`;
  - the required non-system dynamic libraries.
- Even with Python installed, recreating the virtual environment was necessary
  because its launchers and configuration contained the original absolute
  paths.
- Deleting the project folder would not uninstall Redis or remove its
  Homebrew files, snapshots, logs, caches, or launch files.
- On the original machine, copies of `addok.db`, `addok.log`, and `redis.log`
  were also found in the trash.
- Restricting Addok to metropolitan France would save only a small fraction of
  its data and would still require rebuilding the Redis index.

## Errors and corrections

- An early response overreached by discussing abandonment of the local
  geocoding stack. The user corrected the scope, and subsequent answers stayed
  focused on file packaging and portability.
- The first overseas-document count mishandled municipality records where the
  city code was stored as a scalar rather than a list. The scan was corrected
  to normalize both formats before producing the final totals.

## Uncertain or untested

- The proposed vendoring layout and path changes were not implemented.
- The copied Homebrew binary was not tested with relocated dynamic libraries.
- Cross-architecture portability was not tested. The inspected Redis binary was
  built for macOS ARM64.
- Whether the current system had a manually started Redis process was not
  established because the local connection attempt was blocked by the sandbox.
- Long-term behavior after moving `dump.rdb` and changing Redis directories was
  not tested.
