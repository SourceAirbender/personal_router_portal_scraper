# TP-Link Archer Router Prometheus Exporter

scrapes a TP-Link Archer router's portal using headless chrome + selenium, & stores the results in a JSON, and exposes them as prometheus metrics.

runs as two docker containers:
- scheduler 
- exporter

This project was built on v141 or both chrome and chromedriver, but this docker container is built to use the latest stable version. There is an offline version of the container...

![Example Grafana dashboard for network metrics](img/network_grafana_example_1.png)
![Example Grafana dashboard for network metrics2](img/network_grafana_example_2.png)
![Example Grafana dashboard for network metrics3](img/network_grafana_example_3.png)

---

- **headless selenium router scraper**
  - Logs into a TP-Link Archer router (http://192.168.1.1)
  - Scrapes:
    - Online clients (MAC, name, IP, connectivity)
    - Router uptime
    - port-forwarding rule statuses
- **Prometheus exporter**
  - Serves metrics at /metrics (default port 9898)
  - Client metrics:
    - wifi_connected_clients_total
    - wifi_client_connected{mac,name,ip}
    - wifi_client_connected_since
    - wifi_client_last_seen
  - Router metrics:
    - router_uptime_seconds
    - router_uptime_human_readable
    - router_pivpn_port_forwarding_status
    - router_status_last_update_timestamp

use docker-compose

---