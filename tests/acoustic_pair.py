"""Check two local synthetic reports before comparing. Never echo user-supplied strings."""
import argparse
import json
from pathlib import Path

# SHA of ordered PCM and framed-Opus SHA pairs. These are not recognizer inputs.
REFERENCE = {
    "regression": ("853ea1a192ec2b64496861f7b4959445b5fb759dfd47b9a3c901de2eb4e30c44", 70, 18, 27),
    "development": ("8ccc7dff973b6f5b3d2b4bd0f93165ecfb0b78881a9ce3c0ead15b13009e06d6", 24, 8, 10),
    "blind": ("b3c266da3dc309f858a0e79bb9a3d6cf79b85dde092539d4a56fbec5a0460705", 112, 40, 52),
}


def compare(left, right):
    phase = left["phase"]
    if phase not in REFERENCE or right["phase"] != phase or left["inputs"] != right["inputs"]:
        raise ValueError("different inputs or phases")
    reference, n, stops, quiet = REFERENCE[phase]
    limits = dict(exact=n, raw_address_ok=n, ok=n, effective=n, miss=stops,
                  false_stop=n-stops, false_reply=quiet, effects=n)
    summary = dict(phase=phase, reference=reference == left["inputs"])
    for key, row in (("before", left), ("after", right)):
        total = row["total"]
        if (total["n"], total["expected_stop"], total["quiet"]) != (n, stops, quiet):
            raise ValueError("inconsistent denominator")
        if any(type(total[k]) is not int or not 0 <= total[k] <= limit for k, limit in limits.items()):
            raise ValueError("invalid count")
        if total["stops"] != stops-total["miss"]+total["false_stop"] or total["effects"]:
            raise ValueError("inconsistent brake count or unexpected effect")
        summary[key] = {k: [total[k], limit] for k, limit in limits.items()}
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        summary = compare(*(json.loads(p.read_bytes()) for p in (args.before, args.after)))
    except (OSError, KeyError, ValueError, TypeError):
        parser.error("cannot pair these reports, check input digests, counters and phase")
    print(json.dumps(summary))
    if not summary["reference"]:
        raise SystemExit("paired local batch only, do not pool with the reference platform")
