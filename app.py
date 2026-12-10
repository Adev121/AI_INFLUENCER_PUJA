from datetime import datetime, timezone
import base64
import binascii
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "influencers.db"
CHARACTER_DIR = BASE_DIR / "character_profiles"
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
MAX_REFERENCE_BYTES = 10 * 1024 * 1024
app = FastAPI(title="AI Influencer Studio Pro API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Local development only. Restrict this before public deployment.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class CharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    properties: dict[str, Any]

def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def initialize_db():
    with connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS characters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                properties_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        con.execute("CREATE INDEX IF NOT EXISTS idx_characters_name ON characters(name)")

@app.on_event("startup")
def startup():
    initialize_db()
    with connect() as con:
        rows = con.execute("SELECT id, name, properties_json FROM characters").fetchall()
    for row in rows:
        properties = json.loads(row["properties_json"])
        existing_reference = properties.get("reference_image")
        image_name = save_character_files(row["id"], row["name"], properties, existing_reference)
        if not existing_reference and image_name:
            properties["reference"] = True
        properties["reference_image"] = image_name
        with connect() as con:
            con.execute("UPDATE characters SET properties_json = ? WHERE id = ?", (json.dumps(properties, ensure_ascii=False), row["id"]))

def row_to_summary(row):
    return {"id": row["id"], "name": row["name"], "created_at": row["created_at"], "updated_at": row["updated_at"]}

def build_base_prompt(name: str, properties: dict[str, Any]) -> str:
    age = adult_age(properties)
    identity = str(properties.get("identity") or "")
    hair = str(properties.get("hair") or "")
    build = str(properties.get("build") or "")
    signature = str(properties.get("signature") or "")
    return (
        f"Create {name}, the same fictional adult woman aged {age}, in every image. "
        f"IDENTITY: {identity} Hair: {hair}. Build: {build}. "
        f"Signature details: {signature}. Preserve the same recognizable face, "
        "facial proportions, age, hair identity, and signature features. "
        "Do not create a different person. If a reference image is provided, "
        "use it as the primary identity reference and do not copy its pose, "
        "outfit, or background unless requested. Depict an adult in fully "
        "opaque clothing and tasteful, non-explicit, non-sexualized styling."
    )

def adult_age(properties: dict[str, Any]) -> int:
    try:
        return max(18, int(float(properties.get("age") or 18)))
    except (TypeError, ValueError):
        return 18

def save_character_files(character_id: int, name: str, properties: dict[str, Any], previous_image: str | None = None) -> str | None:
    image_data = properties.pop("reference_image_data", None)
    profile_dir = CHARACTER_DIR / str(character_id)
    profile_dir.mkdir(parents=True, exist_ok=True)
    image_name = previous_image

    if image_data:
        if not isinstance(image_data, str) or len(image_data) > MAX_REFERENCE_BYTES * 2:
            raise HTTPException(status_code=413, detail="Reference image must be 10 MB or smaller")
        match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", image_data)
        if not match:
            raise HTTPException(status_code=400, detail="Use a PNG, JPEG, or WebP reference image")
        media_type, encoded = match.groups()
        try:
            image_bytes = base64.b64decode(encoded, validate=True)
        except binascii.Error as exc:
            raise HTTPException(status_code=400, detail="Reference image data is invalid") from exc
        if len(image_bytes) > MAX_REFERENCE_BYTES:
            raise HTTPException(status_code=413, detail="Reference image must be 10 MB or smaller")
        expected_signatures = {
            "image/png": image_bytes.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/jpeg": image_bytes.startswith(b"\xff\xd8\xff"),
            "image/webp": image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP",
        }
        if not expected_signatures[media_type]:
            raise HTTPException(status_code=400, detail="Reference image content does not match its file type")
        image_name = "reference" + IMAGE_TYPES[media_type]
        image_path = profile_dir / image_name
        temp_path = image_path.with_suffix(image_path.suffix + ".tmp")
        temp_path.write_bytes(image_bytes)
        temp_path.replace(image_path)
        for old_image in profile_dir.glob("reference.*"):
            if old_image.name != image_name and old_image.is_file():
                old_image.unlink()

    if not image_name or not (profile_dir / image_name).is_file():
        image_name = next(
            (candidate for candidate in ("reference.png", "reference.jpg", "reference.webp", "puja.png") if (profile_dir / candidate).is_file()),
            None,
        )

    properties["reference_image"] = image_name
    base_prompt = {
        "schema_version": "1.0",
        "character_id": character_id,
        "character_name": name,
        "character": {
            "age": adult_age(properties),
            "identity": properties.get("identity", ""),
            "hair": properties.get("hair", ""),
            "build": properties.get("build", ""),
            "signature_details": properties.get("signature", ""),
            "identity_lock": bool(properties.get("identityLock", True)),
        },
        "base_prompt": build_base_prompt(name, properties),
        "reference_image": image_name,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    prompt_path = profile_dir / "base_prompt.json"
    temp_prompt_path = profile_dir / "base_prompt.json.tmp"
    temp_prompt_path.write_text(json.dumps(base_prompt, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_prompt_path.replace(prompt_path)
    return image_name

@app.get("/api/health")
def health():
    return {"status": "ok", "database": str(DB_PATH.name)}

@app.get("/api/characters")
def list_characters():
    with connect() as con:
        rows = con.execute("SELECT id, name, created_at, updated_at FROM characters ORDER BY name COLLATE NOCASE, id").fetchall()
    return [row_to_summary(r) for r in rows]

@app.get("/api/characters/{character_id}")
def get_character(character_id: int):
    with connect() as con:
        row = con.execute("SELECT * FROM characters WHERE id = ?", (character_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Character not found")
    properties = json.loads(row["properties_json"])
    return {**row_to_summary(row), "properties": properties, "reference_image": properties.get("reference_image")}

@app.get("/api/characters/{character_id}/reference")
def get_character_reference(character_id: int):
    with connect() as con:
        row = con.execute("SELECT properties_json FROM characters WHERE id = ?", (character_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Character not found")
    image_name = json.loads(row["properties_json"]).get("reference_image")
    if image_name not in {"reference.png", "reference.jpg", "reference.webp", "puja.png"}:
        raise HTTPException(status_code=404, detail="No reference image saved")
    image_path = CHARACTER_DIR / str(character_id) / image_name
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="No reference image saved")
    media_type = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}[image_path.suffix]
    return FileResponse(image_path, media_type=media_type)

@app.get("/api/characters/{character_id}/base-prompt")
def download_character_base_prompt(character_id: int):
    with connect() as con:
        row = con.execute("SELECT name, properties_json FROM characters WHERE id = ?", (character_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Character not found")
    profile_dir = CHARACTER_DIR / str(character_id)
    prompt_path = profile_dir / "base_prompt.json"
    if not prompt_path.is_file():
        properties = json.loads(row["properties_json"])
        save_character_files(character_id, row["name"], properties, properties.get("reference_image"))
    return FileResponse(prompt_path, media_type="application/json", filename="base_prompt.json")

@app.post("/api/characters", status_code=201)
def create_character(payload: CharacterIn):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    properties = payload.properties.copy()
    with connect() as con:
        cur = con.execute(
            "INSERT INTO characters (name, properties_json, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (payload.name.strip(), json.dumps(properties, ensure_ascii=False), now, now)
        )
        character_id = cur.lastrowid
    image_name = save_character_files(character_id, payload.name.strip(), properties)
    with connect() as con:
        con.execute("UPDATE characters SET properties_json = ? WHERE id = ?", (json.dumps(properties, ensure_ascii=False), character_id))
    return {"id": character_id, "name": payload.name.strip(), "created_at": now, "updated_at": now, "reference_image": image_name}

@app.put("/api/characters/{character_id}")
def update_character(character_id: int, payload: CharacterIn):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect() as con:
        existing = con.execute("SELECT properties_json FROM characters WHERE id = ?", (character_id,)).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Character not found")
    previous_properties = json.loads(existing["properties_json"])
    properties = payload.properties.copy()
    image_name = save_character_files(character_id, payload.name.strip(), properties, previous_properties.get("reference_image"))
    with connect() as con:
        cur = con.execute(
            "UPDATE characters SET name = ?, properties_json = ?, updated_at = ? WHERE id = ?",
            (payload.name.strip(), json.dumps(properties, ensure_ascii=False), now, character_id)
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Character not found")
    return {"id": character_id, "name": payload.name.strip(), "updated_at": now, "reference_image": image_name}

@app.delete("/api/characters/{character_id}")
def delete_character(character_id: int):
    with connect() as con:
        cur = con.execute("DELETE FROM characters WHERE id = ?", (character_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Character not found")
    shutil.rmtree(CHARACTER_DIR / str(character_id), ignore_errors=True)
    return {"deleted": True, "id": character_id}

# Serve the frontend from the same origin, so no separate frontend server is needed.
app.mount("/", StaticFiles(directory=BASE_DIR, html=True), name="static")
