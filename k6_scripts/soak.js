import { getHealthy } from './base.js';

export const options = {
  scenarios: {
    soak: {
      executor: 'constant-vus',
      vus: 8,
      duration: '120s',
      gracefulStop: '5s',
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<350', 'p(99)<800'],
    http_req_failed: ['rate<0.01'],
  },
};

export default function () {
  getHealthy();
}
