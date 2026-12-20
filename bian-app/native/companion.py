"""One local text turn over stdio. No listener or device tools."""
import json
import sys
from pc_control_agent import generate_reply

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
turn = json.loads(sys.stdin.readline())
generate_reply(turn["text"], turn["history"][-6:], turn["prefs"],
               lambda event: print(json.dumps(event, ensure_ascii=False), flush=True))
