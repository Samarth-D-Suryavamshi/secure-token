# Security

- Repository paths are checked for existence and project authorization is required.
- Provider credentials are read only from environment variables.
- Missing provider credentials fail explicitly.
- Generated code and commands must use sandbox selection.
- Docker execution uses `--network=none`, CPU/memory limits, and a read-only workspace mount.
- Without Docker, commands are refused unless `ST_ALLOW_UNSANDBOXED=true`. The opt-in process gets a reduced environment but no filesystem isolation.
- Context snapshots flag files matching secret markers and store only their content hashes. Snapshots taken before this change hashed a placeholder, so flagged files will show as modified against them.
- The simulated pool cannot mutate Core outcomes.

Docker daemon behavior and host security controls require operator verification.
