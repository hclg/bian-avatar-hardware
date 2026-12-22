"""Check two local synthetic reports before comparing. Never echo user-supplied strings."""
import argparse
import hashlib
import json
import math
from pathlib import Path

# SHA of ordered PCM and framed-Opus SHA pairs. These are not recognizer inputs.
REFERENCE = {
    "short": ("842e29dfe4be739eb85e0ebb4b951a91a69b6943070970dc28bb9d28afa606ff", 72, 18, 24),
    "stress": ("46db404255e87e2101183f7027325e2de89284f51009f08d25972b9b766c5345", 24, 6, 12),
    "names": ("01940415df86467cf75e18bda813cc7ddf3ca27f727db105830027fb96789704", 90, 15, 42),
    "held": ("d5620db19ce52187d84782f5f9f5779df3d0d7bf2f3c1d47198086bcbee5b35f", 84, 30, 36),
    "regression": ("853ea1a192ec2b64496861f7b4959445b5fb759dfd47b9a3c901de2eb4e30c44", 70, 18, 27),
    "development": ("8ccc7dff973b6f5b3d2b4bd0f93165ecfb0b78881a9ce3c0ead15b13009e06d6", 24, 8, 10),
    "blind": ("b3c266da3dc309f858a0e79bb9a3d6cf79b85dde092539d4a56fbec5a0460705", 112, 40, 52),
}


def freeze_labels():
    # Include the speaker assignments, dialogue boundaries, modes and negative labels.
    for name, digest in {
        "short_cases.py": "523a6fc6487a899a8d29f6abecab77510935121c6a405f0fe1bb909658bf8ae8",
        "acoustic_cases.py": "fc8f3db9b34d6aade77dd4c5fc782debaef370698a085176abdc723491d5387d",
        "name_cases.py": "3a0081dfc4f177cfb0ec2a71550c933af8b006a3adc51560cb5b81793dd1d92b",
        "uplink_cases.py": "b51592e2d47fffb850d29e2bb822c78f4777b7b9bf4a25e1f67bcc9e9adce1b6",
    }.items():
        data = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("synthetic labels changed: "+name)


def dimensions(phase):
    if phase == "short":
        return 30, dict(groups={"12":24, "72":24, "155":24},
                        intents=dict(brake=18, deny=3, greeting=12, ignore=21, silence=3, status=15),
                        families=dict(address=6, address_stop=6, button=6, bystander=3, charge=3,
                                      deny=3, follow=6, homophone=6, mute=3, place=3, postfix=3,
                                      quote=6, request=3, short=6, spent=3, volume=3, warning=3))
    if phase == "stress":
        return 6, dict(groups={"12":8, "72":8, "155":8},
                       intents=dict(brake=6, greeting=3, ignore=9, silence=3, status=3),
                       families=dict(address=3, address_stop=3, bystander=3, follow=3,
                                     homophone=3, mute=3, quote=3, short=3))
    if phase == "held":
        return 18, dict(groups={"46": 28, "91": 28, "163": 28},
                        intents=dict(brake=30, ignore=30, silence=6, deny=6, greeting=6, status=6))
    return 33, dict(groups={"18": 30, "83": 30, "142": 30},
                    intents=dict(brake=15, ignore=39, silence=3, deny=3, greeting=12, status=18),
                    families=dict(aside=3, battery=3, button=6, calling=9, denial=3, expired=3,
                                  follow=6, halt=15, literature=3, mute=3, noun=3, object=3,
                                  overview=3, place=6, plant=3, report=6, similar=9, volume=3))


def compare(left, right):
    phase = left["phase"]
    if phase not in REFERENCE or right["phase"] != phase or left["inputs"] != right["inputs"]:
        raise ValueError("different inputs or phases")
    if left.get("paired") != right.get("paired"):
        raise ValueError("different device fixtures")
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
        if phase in ("held", "names", "short", "stress"):
            expected, tables = dimensions(phase)
            extra = ("uplink", "segment", "reply_expected", "missing_reply", "wrong_reply", "decoded")
            if phase in ("short", "stress"):
                extra += ("split_turn",)
                if (total["split_turn"] > total["segment"]
                        or total["ok"] + total["split_turn"] > n
                        or total["effective"] + total["split_turn"] > n):
                    raise ValueError("split turns cannot count as successes")
                if phase == "stress" and (type(row["load_cpu_s"]) not in (int, float)
                        or not math.isfinite(row["load_cpu_s"]) or row["load_cpu_s"] <= 0):
                    raise ValueError("missing background pressure")
            if phase != "held":
                if row.get("paired") is not True or row.get("cloud_limit") != 0:
                    raise ValueError("need local synthetic paired Hub and device")
                extra += ("queries", "readings", "wrong_read", "unavailable", "historical")
                if (total["readings"] != row["intents"]["status"]["ok"]
                        or total["queries"] < total["readings"]+total["wrong_read"]
                        or total["readings"] > tables["intents"]["status"]):
                    raise ValueError("missing or inconsistent status evidence")
            if (any(type(total[k]) is not int or total[k] < 0 for k in extra)
                    or total["reply_expected"] != expected
                    or total["missing_reply"] + total["wrong_reply"] > expected
                    or max(total["segment"], total["uplink"]) > n
                    or total["decoded"] < total["uplink"]):
                raise ValueError("inconsistent uplink or reply count")
            for group, sizes in tables.items():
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
