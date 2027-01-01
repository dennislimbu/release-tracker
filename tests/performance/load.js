// Load test: 20 users for 30 seconds. The pipeline stops if a limit is missed.
import http from "k6/http";
import { check, sleep } from "k6";

const url = __ENV.BASE_URL || "http://localhost:8080";

export const options = {
  vus: 20,
  duration: "30s",
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<500"],
  },
};

export default function () {
  check(http.get(`${url}/`), { "dashboard loads": (r) => r.status === 200 });
  check(http.get(`${url}/api/metrics`), { "metrics load": (r) => r.status === 200 });
  sleep(0.5);
}
