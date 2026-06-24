# Security

Sky Windows Remote Executor can run commands, edit files, manage services,
inspect processes, read the registry, and interact with the desktop on the
Windows host. Treat it like remote shell access.

## Safe Defaults

- The server binds to `127.0.0.1` by default.
- Set `WRE_HOST=0.0.0.0` only behind a trusted firewall, VPN, SSH tunnel, or
  reverse proxy.
- Do not expose this service directly to the public internet.
- Use Windows firewall rules to restrict port `8765` to trusted clients.
- Run with the least-privileged Windows account that still supports your use
  case.

## Recommended Deployment

1. Start locally first with `start-dev.bat`.
2. Confirm the Web UI at `http://localhost:8765`.
3. If remote access is needed, prefer SSH port forwarding or a private VPN.
4. If installing as a service, review `install-service.bat` before running it
   as Administrator.

## Reporting Issues

Please open a GitHub issue with reproduction steps and affected version. Do not
include secrets, private IP topology, tokens, or host-specific logs.
