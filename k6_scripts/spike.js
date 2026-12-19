import { getHealthy } from './base.js';

export const options = {
  scenarios: {
    spike: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '5s', target: 2 },
        { duration: '10s', target: 40 },
        { duration: '10s', target: 2 },
      ],
      gracefulRampDown: '5s',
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
