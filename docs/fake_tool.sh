#!/bin/sh
# Stand-in for an AI tool (NOT a real one): talks to an API host, and to an analytics host unless opted out.
curl -s -m 8 -o /dev/null https://example.com
if [ "$FAKE_TOOL_TELEMETRY" != "off" ]; then curl -s -m 8 -o /dev/null https://us.i.posthog.com; fi
echo "fake tool done"
