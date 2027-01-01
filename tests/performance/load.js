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

// Runs once, before the 20 users start.
export function setup() {
  const details = JSON.stringify({ username: "teamlead", password: __ENV.PASSWORD || "throwaway" });
  const headers = { "Content-Type": "application/json" };
  const response = http.post(`${url}/api/login`, details, { headers });
  return { cookies: { session: response.cookies.session[0].value } };
}

export default function (signedIn) {
  check(http.get(`${url}/`, signedIn), { "dashboard loads": (r) => r.status === 200 && r.body.includes("Latest deployments") });
  check(http.get(`${url}/api/metrics`, signedIn), { "metrics load": (r) => r.status === 200 });
  sleep(0.5);
}
