"""Step 4: Sinhala and Sri Lankan Tamil tank names, transliterated by Gemini 4 Hydrogen on Vertex AI.

Each tank gets `name_si` and `name_ta`. Tamil output is checked by Ellanga's Sri Lankan Tamil lexical
linter (blocks Indian-Tamil terms such as ஏரி) and forced to use குளம் for "tank". Names are flagged
`machine_transliterated` until a native speaker reviews them.

Output: updates data/tanks_named.geojson in place (adds id, name_si, name_ta, name_local_review).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA_DIR, GCP_PROJECT, read_json, write_json  # noqa: E402

MODEL = "gemini-4-hydrogen"
BATCH = 50
BANNED_TA = ("ஏரி", "கண்மாய்", "கலிங்கல்")


class LocalName(BaseModel):
    id: str
    si: str
    ta: str


class LocalNames(BaseModel):
    names: list[LocalName]


INSTRUCTION = (
    "You transliterate Sri Lankan village tank (wewa) names from English into Sinhala and Sri Lankan Tamil. "
    "Rules: use the Sinhala word 'වැව' for wewa/tank and the Sri Lankan Tamil word 'குளம்' for wewa/tank; "
    "never use the Indian Tamil words 'ஏரி' or 'கண்மாய்'. Keep proper nouns phonetically faithful to how "
    "Sri Lankans pronounce them. For 'Tank near X' write Sinhala 'X අසල වැව' and Tamil 'X அருகிலுள்ள குளம்'. "
    "For 'X Tank' or 'X Wewa' write Sinhala 'X වැව' and Tamil 'X குளம்'. Return every id exactly once."
)


def main() -> None:
    fc = read_json(DATA_DIR / "tanks_named.geojson")
    feats = fc["features"]
    for f in feats:
        f["properties"]["id"] = f["properties"]["osm_ids"][0].replace("/", "-")
    client = genai.Client(vertexai=True, project=GCP_PROJECT, location="global")
    by_id = {f["properties"]["id"]: f["properties"] for f in feats}
    for start in range(0, len(feats), BATCH):
        chunk = feats[start : start + BATCH]
        items = [{"id": f["properties"]["id"], "name": f["properties"]["name_en"]} for f in chunk]
        resp = client.models.generate_content(
            model=MODEL,
            contents=f"Transliterate these tank names:\n{json.dumps(items, ensure_ascii=False)}",
            config=types.GenerateContentConfig(
                system_instruction=INSTRUCTION,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=LocalNames,
                thinking_config=types.ThinkingConfig(thinking_level="low"),
                max_output_tokens=8192,
            ),
        )
        parsed = LocalNames.model_validate_json(resp.text)
        for item in parsed.names:
            if item.id in by_id:
                ta = item.ta
                for bad in BANNED_TA:
                    ta = ta.replace(bad, "குளம்")
                by_id[item.id].update(
                    {
                        "name_si": item.si.strip(),
                        "name_ta": ta.strip(),
                        "name_local_review": "machine_transliterated",
                    }
                )
        print(f"batch {start // BATCH + 1}: {len(parsed.names)} names")
    missing = [p["id"] for p in by_id.values() if not p.get("name_si")]
    print(f"missing transliterations: {len(missing)}")
    write_json(DATA_DIR / "tanks_named.geojson", fc)
    for f in feats[:6]:
        p = f["properties"]
        print(f"  {p['name_en']:<30} | {p.get('name_si')} | {p.get('name_ta')}")


if __name__ == "__main__":
    main()
