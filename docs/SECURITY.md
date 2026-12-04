# Security

- Repository paths are checked for existence and project authorization is required.
- Provider credentials are read only from environment variables.
- Missing provider credentials fail explicitly.
- Generated code and commands must use sandbox selection.
- Docker execution uses `--network=none`, CPU/memory limits, and a read-only workspace mount.
- Docker absence falls back to a reduced-isolation restricted process and must be logged.
- Context snapshots redact values matching secret markers.
- The simulated pool cannot mutate Core outcomes.

Docker daemon behavior and host security controls require operator verification.
