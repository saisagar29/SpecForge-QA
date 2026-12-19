import { getHealthy } from './base.js';

export const options = {
  scenarios: {
    load: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '5s', target: 2 },
        { duration: '15s', target: 10 },
        { duration: '10s', target: 10 },
      ],
      gracefulRampDown: '5s',
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<350', 'p(99)<800'],
    http_req_failed: ['rate<0.01'],
    http_reqs: ['rate>5'],
  },
};

export default function () {
  getHealthy();
}
