# prowave-mcp

MCP server (stdio) for a running Pro Wave, over the Semaphore control protocol (docs/SEMAPHORE.md),
plus project writing and screenshots.

    uv run --script tools/prowave-mcp/server.py        # needs uv; pulls mcp<2
    hermes mcp add prowave -- uv run --script $PWD/tools/prowave-mcp/server.py

Tools: prowave_status, prowave_launch, prowave_state, prowave_transport, prowave_track_set,
prowave_menu, prowave_meters, prowave_call, prowave_write_project, prowave_screenshot.
`e2e.py` exercises them against the real app (opens a window).
