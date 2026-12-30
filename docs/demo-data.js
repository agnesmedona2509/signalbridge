// Made by build_demo.py from the made-up JSON files. Do not edit by hand.
const DEMO_INCIDENTS = [
 {
  "id": "INC-201",
  "group_key": "payments-db",
  "priority": "high",
  "status": "open",
  "alerts": [
   {
    "service": "checkout-api",
    "signal": "error rate",
    "value": 7.8,
    "unit": "%",
    "message": "Error rate above threshold for 3 minutes",
    "priority": "high",
    "reason": "error rate 7.8% is above 5%"
   },
   {
    "service": "checkout-api",
    "signal": "latency p95",
    "value": 3200,
    "unit": "ms",
    "message": "Slow responses and timeouts to payments-db",
    "priority": "medium",
    "reason": "p95 latency 3200 ms is above 1000 ms"
   },
   {
    "service": "payments-db",
    "signal": "connections used",
    "value": 98,
    "unit": "%",
    "message": "Connection pool nearly full",
    "priority": "high",
    "reason": "connections 98% are above 90%"
   }
  ],
  "runbook": {
   "id": "RB-12",
   "title": "Database connection pool exhaustion",
   "keywords": "database connection pool payments-db timeouts full",
   "step": "Check for long-running queries, then raise the pool limit or restart the stuck workers (needs approval)."
  },
  "similar_past_incident": {
   "id": "INC-104",
   "title": "Checkout timeouts caused by a full database pool",
   "keywords": "checkout database pool timeouts payments-db",
   "fix": "Pool raised from 50 to 80 after approval."
  },
  "summary": "Likely situation: high priority problem around checkout-api.\nEvidence: checkout-api error rate 7.8 %; checkout-api latency p95 3200 ms; payments-db connections used 98 %.\nSuggested next step: Check for long-running queries, then raise the pool limit or restart the stuck workers (needs approval). [RB-12]\nAlert text (untrusted, quoted from the monitoring tool): \"Error rate above threshold for 3 minutes\"\nConfidence: low to medium. Based on rules and keywords only. A person must verify."
 },
 {
  "id": "INC-202",
  "group_key": "search-service",
  "priority": "medium",
  "status": "open",
  "alerts": [
   {
    "service": "search-service",
    "signal": "latency p95",
    "value": 1400,
    "unit": "ms",
    "message": "Slow search responses after cache restart",
    "priority": "medium",
    "reason": "p95 latency 1400 ms is above 1000 ms"
   }
  ],
  "runbook": {
   "id": "RB-03",
   "title": "Search slow after cache restart",
   "keywords": "search latency cache restart warm slow",
   "step": "Warm the cache gradually and watch p95 latency. No restart is needed."
  },
  "similar_past_incident": null,
  "summary": "Likely situation: medium priority problem around search-service.\nEvidence: search-service latency p95 1400 ms.\nSuggested next step: Warm the cache gradually and watch p95 latency. No restart is needed. [RB-03]\nAlert text (untrusted, quoted from the monitoring tool): \"Slow search responses after cache restart\"\nConfidence: low to medium. Based on rules and keywords only. A person must verify."
 },
 {
  "id": "INC-203",
  "group_key": "login-service",
  "priority": "medium",
  "status": "open",
  "alerts": [
   {
    "service": "login-service",
    "signal": "certificate expiry",
    "value": 2,
    "unit": "days",
    "message": "TLS certificate expires soon",
    "priority": "medium",
    "reason": "certificate expires in 2 days (under 7)"
   }
  ],
  "runbook": {
   "id": "RB-21",
   "title": "TLS certificate renewal",
   "keywords": "certificate tls expiry expires renew login",
   "step": "Request a new certificate, test it in staging, then replace it in a planned window."
  },
  "similar_past_incident": null,
  "summary": "Likely situation: medium priority problem around login-service.\nEvidence: login-service certificate expiry 2 days.\nSuggested next step: Request a new certificate, test it in staging, then replace it in a planned window. [RB-21]\nAlert text (untrusted, quoted from the monitoring tool): \"TLS certificate expires soon\"\nConfidence: low to medium. Based on rules and keywords only. A person must verify."
 }
];
