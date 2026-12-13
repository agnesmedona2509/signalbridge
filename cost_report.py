"""Version 4: a cost-per-task report for the AI agent.

  python cost_report.py            read usage_log.csv (written by run_agent.py)
  python cost_report.py --sample   show the report with made-up numbers

PRICES BELOW ARE EXAMPLES, NOT REAL. The free tier you use costs nothing.
Before you quote any money figure, replace them with the current prices from your
AI provider's price page. The report says "if it were paid" for this reason.
"""
import sys

import usage

EXAMPLE_PRICE_PER_MILLION_INPUT_TOKENS = 1.00      # example only: replace with your provider's price
EXAMPLE_PRICE_PER_MILLION_OUTPUT_TOKENS = 4.00     # example only: replace with your provider's price
FREE_CALLS_PER_DAY = 20                            # your free limit, seen on your AI Studio rate-limit page

SAMPLE_ROWS = [
    {"time": "2026-01-01T10:00:00", "incident": "INC-201", "kind": "agent", "calls": 3,
     "tokens_in": 1800, "tokens_out": 200, "source": "ai"},
    {"time": "2026-01-01T10:20:00", "incident": "INC-202", "kind": "agent", "calls": 4,
     "tokens_in": 2400, "tokens_out": 260, "source": "ai"},
    {"time": "2026-01-01T10:40:00", "incident": "INC-203", "kind": "agent", "calls": 2,
     "tokens_in": 900, "tokens_out": 90, "source": "template"},
]


def cost_of(tokens_in, tokens_out, price_in=EXAMPLE_PRICE_PER_MILLION_INPUT_TOKENS,
            price_out=EXAMPLE_PRICE_PER_MILLION_OUTPUT_TOKENS):
    return tokens_in / 1_000_000 * price_in + tokens_out / 1_000_000 * price_out


def summarise(rows, price_in=EXAMPLE_PRICE_PER_MILLION_INPUT_TOKENS,
              price_out=EXAMPLE_PRICE_PER_MILLION_OUTPUT_TOKENS):
    """Numbers for the report. Returns None when there is nothing to report."""
    if not rows:
        return None
    runs = len(rows)
    total_in = sum(r["tokens_in"] for r in rows)
    total_out = sum(r["tokens_out"] for r in rows)
    total_calls = sum(r["calls"] for r in rows)
    costs = [cost_of(r["tokens_in"], r["tokens_out"], price_in, price_out) for r in rows]
    latest_day = max(r["time"][:10] for r in rows)
    calls_that_day = sum(r["calls"] for r in rows if r["time"][:10] == latest_day)
    fallbacks = sum(1 for r in rows if r["source"] != "ai")
    return {
        "runs": runs, "calls": total_calls, "tokens_in": total_in, "tokens_out": total_out,
        "avg_calls": total_calls / runs, "avg_tokens": (total_in + total_out) / runs,
        "total_cost": sum(costs), "avg_cost": sum(costs) / runs, "max_cost": max(costs),
        "cost_per_1000_runs": sum(costs) / runs * 1000,
        "latest_day": latest_day, "calls_that_day": calls_that_day,
        "fallbacks": fallbacks,
    }


def format_report(s, price_in=EXAMPLE_PRICE_PER_MILLION_INPUT_TOKENS,
                  price_out=EXAMPLE_PRICE_PER_MILLION_OUTPUT_TOKENS):
    if s is None:
        return "No usage yet. Run python run_agent.py first; each run adds one line to usage_log.csv."
    lines = [
        "SignalBridge AI cost report",
        "",
        "Runs: %d    AI calls: %d    Tokens in: %d    Tokens out: %d" % (
            s["runs"], s["calls"], s["tokens_in"], s["tokens_out"]),
        "Average per run: %.1f AI calls, %.0f tokens" % (s["avg_calls"], s["avg_tokens"]),
        "Runs that fell back to the template (AI answer failed a check or an error): %d" % s["fallbacks"],
        "",
        "If it were paid, using EXAMPLE prices of %.2f (input) and %.2f (output) per million tokens:" % (
            price_in, price_out),
        "  Total:              %.4f" % s["total_cost"],
        "  Average per run:    %.4f" % s["avg_cost"],
        "  Most expensive run: %.4f" % s["max_cost"],
        "  If 1,000 runs:      %.2f" % s["cost_per_1000_runs"],
        "  (Your free tier costs nothing. Replace the example prices before quoting any money figure.)",
        "",
        "Free-tier check for %s: %d of %d AI calls used." % (
            s["latest_day"], s["calls_that_day"], FREE_CALLS_PER_DAY),
    ]
    if s["calls_that_day"] >= FREE_CALLS_PER_DAY:
        lines.append("  You have reached the daily free limit. Wait for tomorrow, or use the fake AI in the tests.")
    return "\n".join(lines)


def main(argv):
    if "--sample" in argv:
        print("(Sample report with MADE-UP numbers)\n")
        print(format_report(summarise(SAMPLE_ROWS)))
    else:
        print(format_report(summarise(usage.read_usage())))


if __name__ == "__main__":
    main(sys.argv)