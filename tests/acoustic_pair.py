"""Check two local synthetic reports before comparing. Never echo user-supplied strings."""
import argparse
import json
from pathlib import Path

# SHA of ordered PCM and framed-Opus SHA pairs. These are not recognizer inputs.
REFERENCE = {
    "held": ("d5620db19ce52187d84782f5f9f5779df3d0d7bf2f3c1d47198086bcbee5b35f", 84, 30, 36),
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
        if phase == "held":
            extra = ("uplink", "segment", "reply_expected", "missing_reply", "wrong_reply", "decoded")
            if (any(type(total[k]) is not int or total[k] < 0 for k in extra)
                    or total["reply_expected"] != 18
                    or total["missing_reply"] + total["wrong_reply"] > 18
                    or max(total["segment"], total["uplink"]) > n
                    or total["decoded"] < total["uplink"]):
                raise ValueError("inconsistent uplink or reply count")
            for group, sizes in (("groups", {"46": 28, "91": 28, "163": 28}),
                                 ("intents", dict(brake=30, ignore=30, silence=6, deny=6,
                                                  greeting=6, status=6))):
                batch = row[group]
                if {name: item["n"] for name, item in batch.items()} != sizes:
                    raise ValueError("missing speaker or intent")
                for metric in (*limits, *extra, "stops", "expected_stop", "quiet"):
                    parts = [item[metric] for item in batch.values()]
                    if any(type(p) is not int or p < 0 for p in parts) or sum(parts) != total[metric]:
                        raise ValueError("inconsistent group count")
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
