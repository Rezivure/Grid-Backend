# Grid agent integration moved

The shared connector now lives in [`../agent`](../agent/README.md) and supports
both OpenClaw and MCP. If an earlier checkout was linked into OpenClaw, reinstall
the plugin from `integrations/agent` and restart the gateway. Its plugin ID
(`grid`), configuration, and existing private state directory are unchanged.
