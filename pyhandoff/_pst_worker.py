"""Private worker launched with the trusted PST installation's Python -I."""

import json
import sys


def main():
    sys.path.insert(0, sys.argv[1])
    try:
        from sol.handoff import analyze
        from sol.diagnose import Predictor
    except ImportError as exc:
        raise SystemExit("PST1-Sol runtime is incomplete") from exc

    request = json.load(sys.stdin)
    predictor = None
    if any(i["rule"] in request["rules"] for i in request["report"]["issues"]):
        predictor = Predictor(sys.argv[2])
    result = analyze(request["report"], predictor, rules=request["rules"])
    findings = result["projects"][0]["findings"]
    for item in findings:
        item.pop("static", None)
    json.dump(dict(findings=findings, statuses=result["totals"]["statuses"]), sys.stdout)


if __name__ == "__main__":
    main()
