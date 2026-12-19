// k6 load test for the chatbot API.  Run:  k6 run perf/k6/chat_load.js
// Pick a profile with -e SCENARIO=smoke|load|stress|spike|soak and the target with -e BASE_URL=...
// Endpoint paths come from env too, so a private bot never needs its details in this file.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Rate } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8765';
const SESSION_PATH = __ENV.SESSION_PATH || '/api/sessions';
const CHAT_PATH = __ENV.CHAT_PATH || '/api/chat';
const QUESTIONS = (__ENV.QUESTIONS || 'What are your store hours?|What is your refund policy?|show me products|track order 12345').split('|');

const SCENARIOS = {
  smoke:  { executor: 'constant-vus', vus: 2, duration: '30s' },
  load:   { executor: 'ramping-vus', stages: [{ duration: '1m', target: 20 }, { duration: '3m', target: 20 }, { duration: '1m', target: 0 }] },
  stress: { executor: 'ramping-vus', stages: [{ duration: '2m', target: 50 }, { duration: '2m', target: 100 }, { duration: '2m', target: 0 }] },
  spike:  { executor: 'ramping-vus', stages: [{ duration: '10s', target: 5 }, { duration: '10s', target: 100 }, { duration: '1m', target: 100 }, { duration: '10s', target: 0 }] },
  soak:   { executor: 'constant-vus', vus: 10, duration: __ENV.SOAK_DURATION || '30m' },
};
const chosen = __ENV.SCENARIO || 'smoke';

export const options = {
  scenarios: { [chosen]: SCENARIOS[chosen] },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    reply_latency: [`p(95)<${__ENV.P95_MS || 3000}`],
    reply_ok: ['rate>0.99'],
  },
};

const replyLatency = new Trend('reply_latency', true);
const replyOk = new Rate('reply_ok');
const headers = { 'Content-Type': 'application/json' };
if (__ENV.AUTH_TOKEN) headers.Authorization = `Bearer ${__ENV.AUTH_TOKEN}`;

export function setup() {
  // The mock bot rate-limits per session, so every virtual user creates its own session below.
  return {};
}

export default function () {
  const session = http.post(`${BASE_URL}${SESSION_PATH}`, null, { headers });
  check(session, { 'session created': (r) => r.status === 200 || r.status === 201 });
  const sessionId = session.json('session_id');
  for (let i = 0; i < 3; i++) {
    const q = QUESTIONS[Math.floor(Math.random() * QUESTIONS.length)];
    const res = http.post(`${BASE_URL}${CHAT_PATH}`, JSON.stringify({ session_id: sessionId, message: q }), { headers });
    replyLatency.add(res.timings.duration);
    replyOk.add(check(res, { 'status 200': (r) => r.status === 200, 'has a reply': (r) => !!r.json('messages.0.text') }));
    sleep(1 + Math.random() * 2); // think time between messages
  }
}
