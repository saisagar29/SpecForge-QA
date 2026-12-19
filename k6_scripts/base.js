// Shared helpers for hand-authored k6 profiles.
// Generated profiles live in generated/k6/ and are self-contained.
import http from 'k6/http';
import { check, sleep } from 'k6';

export const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8080';
export const ENDPOINT = __ENV.ENDPOINT || '/health';

export function getHealthy() {
  const response = http.get(`${BASE_URL}${ENDPOINT}`, {
    headers: { Authorization: 'Bearer mock-token' },
  });
  check(response, {
    'status is 2xx': (r) => r.status >= 200 && r.status < 300,
  });
  sleep(0.1);
  return response;
}
