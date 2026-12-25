"""List the Gemini models your key can call with generateContent (key read from .env).

Pick a stable Flash model for the eval: no "preview" or "exp" in its id.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gaa.llm import load_env  # noqa: E402

load_env(ROOT / ".env")
key = os.environ.get("GEMINI_API_KEY")
if not key:
    sys.exit("GEMINI_API_KEY is missing. Put it in the .env file first.")

req = urllib.request.Request(
    "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
    headers={"x-goog-api-key": key},
)
with urllib.request.urlopen(req, timeout=60) as resp:
    models = json.loads(resp.read().decode("utf-8")).get("models", [])

for m in sorted(models, key=lambda m: m["name"]):
    if "generateContent" not in m.get("supportedGenerationMethods", []):
        continue
    model_id = m["name"].removeprefix("models/")
    stable = not any(word in model_id for word in ("preview", "exp"))
    flag = "stable " if stable else "preview"
    print(f"{flag}  {model_id:45s} {m.get('displayName', '')}")
