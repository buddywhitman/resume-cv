import json
from pathlib import Path

STATE_FILE = Path(__file__).parent / "scraper_state.json"
STATE_FILE.write_text(json.dumps({"completed": []}), encoding="utf-8")
print("Scraper state reset successfully.")
