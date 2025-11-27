import os
import json
import http.server
import socketserver
from datetime import datetime, timezone
import sys
#from dotenv import load_dotenv


#load_dotenv()


EXPORT_PORT = int(os.getenv("EXPORT_PORT", "9898"))
STATE_FILE  = os.getenv("STATE_FILE", "/data/client_state.json")

if not os.path.isabs(STATE_FILE):
    STATE_FILE = os.path.join("/data", STATE_FILE)

print(f"?? Starting Prometheus exporter on port {EXPORT_PORT}")
print(f"?? Reading state file from: {STATE_FILE}", flush=True)


def now():
    return int(datetime.now(timezone.utc).timestamp()), datetime.now(timezone.utc).isoformat()

# ===============================
# PROMETHEUS
# ===============================

class MetricsHandler(http.server.BaseHTTPRequestHandler):

    def do_GET(self):
        if self.path != '/metrics':
            self.send_response(404)
            self.end_headers()
            return

        self.send_response(200)
        self.send_header('Content-type', 'text/plain; version=0.0.4; charset=utf-8')
        self.end_headers()

        try:
            if os.path.exists(STATE_FILE):
                with open(STATE_FILE, "r") as f:
                    state = json.load(f)
            else:
                state = {}
        except Exception as e:
            state = {}
            sys.stderr.write(f"[exporter] Failed to read {STATE_FILE}: {e}\n")

        now_unix, now_iso = now()

        clients = {k: v for k, v in state.items() if not k.startswith("_")}
        router = state.get("_router_status", {})

        # ===============================
        # CLIENT METRICS
        # ===============================

        lines = [
            "# HELP wifi_connected_clients_total Total number of currently connected clients",
            "# TYPE wifi_connected_clients_total gauge"
        ]

        active_clients = [c for c in clients.values() if c.get("connected")]
        lines.append(f"wifi_connected_clients_total {len(active_clients)}")

        for mac, data in clients.items():
            labels = f'mac="{mac}",name="{data.get("name", "")}",ip="{data.get("ip", "")}"'
            connected = 1 if data.get("connected") else 0
            lines.append(f"wifi_client_connected{{{labels}}} {connected}")
            lines.append(f"wifi_client_connected_since{{{labels},since=\"{data.get('connected_since_iso', '')}\"}} {data.get('connected_since', 0)}")
            lines.append(f"wifi_client_last_seen{{{labels},last_seen=\"{data.get('last_seen_iso', '')}\"}} {data.get('last_seen', 0)}")

        # ===============================
        # ROUTER METRICS
        # ===============================

        lines.append("# HELP router_uptime_seconds Router online uptime in seconds")
        lines.append("# TYPE router_uptime_seconds gauge")
        lines.append(f"router_uptime_seconds {router.get('uptime_seconds', 0)}")

        lines.append("# HELP router_uptime_human_readable Router online uptime as string")
        lines.append("# TYPE router_uptime_human_readable gauge")
        uptime_human = router.get('uptime_human', 'Unknown').replace('"', '') 
        lines.append(f'router_uptime_human_readable{{uptime="{uptime_human}"}} 1')

        lines.append("# HELP router_pivpn_port_forwarding_status Status of PiVPN port forwarding (1=enabled, 0=disabled)")
        lines.append("# TYPE router_pivpn_port_forwarding_status gauge")
        lines.append(f"router_pivpn_port_forwarding_status {1 if router.get('pivpn_port_forwarding', 0) else 0}")

        lines.append("# HELP router_status_last_update_timestamp Unix timestamp of last router scrape")
        lines.append("# TYPE router_status_last_update_timestamp gauge")
        last_updated = router.get('last_updated', '')
        if last_updated:
            last_updated_dt = datetime.fromisoformat(last_updated)
            lines.append(f"router_status_last_update_timestamp {int(last_updated_dt.timestamp())}")

        # ===============================
        # SEND
        # ===============================

        self.wfile.write("\n".join(lines).encode("utf-8"))
        print("📤 /metrics served")

# ===============================
# MAIN
# ===============================

if __name__ == "__main__":
    print(f"🚩 Starting Prometheus exporter on port {EXPORT_PORT}")
    with socketserver.TCPServer(("", EXPORT_PORT), MetricsHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("🛑 Exporter stopped by user")
