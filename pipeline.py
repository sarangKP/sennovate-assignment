import json, re, sqlite3, time, requests

API_BASE_URL = "http://127.0.0.1:8000/api/v1/assets"
DB_PATH = "assets.db"
MAX_RETRIES = 5
SENSITIVE_KEYS = ("api_key", "token", "secret", "password", "email")
SENSITIVE_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|\bsk-[\w-]+|\btok_\w+")

def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS asset_owners (owner_id TEXT PRIMARY KEY, owner_name TEXT NOT NULL, department TEXT NOT NULL)")
    cur.executemany("INSERT OR IGNORE INTO asset_owners VALUES (?, ?, ?)", [
        ("own-1", "Alice Sharma", "Security"), ("own-2", "Bob Verma", "Data Platform"), ("own-3", "Charlie Rao", "AI Engineering"),
    ])
    cur.execute("CREATE TABLE IF NOT EXISTS cloud_assets (asset_id TEXT PRIMARY KEY, name TEXT, tenant_id TEXT, owner_id TEXT, provider TEXT, risk_score INTEGER, region TEXT, raw_metadata TEXT)")
    conn.commit()
    return conn

def fetch_all_assets(base_url: str = API_BASE_URL) -> list[dict]:
    all_records = []
    page = 1
    while page is not None:
        for attempt in range(MAX_RETRIES):
            try:
                resp = requests.get(base_url, params={"page": page}, timeout=5)
            except (requests.Timeout, requests.ConnectionError):
                time.sleep(2 ** attempt)
                continue

            if resp.status_code == 429:
                time.sleep(int(resp.headers.get("Retry-After", 1)))
                continue

            if resp.status_code >= 500:
                time.sleep(2 ** attempt)
                continue

            resp.raise_for_status()
            body = resp.json()
            break
        else:
            raise RuntimeError(f"Page {page} failed after {MAX_RETRIES} attempts")

        all_records.extend(body.get("data", []))
        page = body.get("next_page")
    return all_records

def scrub(value, key: str = ""):
    if any(word in key.lower() for word in SENSITIVE_KEYS):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {k: scrub(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            return json.dumps(scrub(parsed))
        return SENSITIVE_PATTERN.sub("[REDACTED]", value)
    return value

def clean_record(raw: dict) -> dict:
    meta = raw.get("metadata") or {}
    risk = raw.get("risk_score")
    return {
        "asset_id": raw["asset_id"], "name": raw["name"],
        "tenant_id": raw["tenant_id"].lower(),
        "owner_id": raw["owner_id"], "provider": raw["provider"],
        "risk_score": int(risk) if risk is not None else None,
        "region": meta.get("region"),
        "raw_metadata": json.dumps(scrub(meta)),
    }

def save_assets(conn: sqlite3.Connection, records: list[dict]) -> None:
    conn.executemany("""
        INSERT INTO cloud_assets
        VALUES (:asset_id, :name, :tenant_id, :owner_id, :provider, :risk_score, :region, :raw_metadata)
        ON CONFLICT(asset_id) DO UPDATE SET
            name = excluded.name,
            tenant_id = excluded.tenant_id,
            owner_id = excluded.owner_id,
            provider = excluded.provider,
            risk_score = excluded.risk_score,
            region = excluded.region,
            raw_metadata = excluded.raw_metadata
    """, records)
    conn.commit()

def get_tenant_risk_summary(conn: sqlite3.Connection) -> list[tuple]:
    cur = conn.cursor()
    cur.execute("""
        SELECT a.tenant_id, o.department, COUNT(a.asset_id), ROUND(AVG(a.risk_score), 2)
        FROM cloud_assets a JOIN asset_owners o ON a.owner_id = o.owner_id
        GROUP BY a.tenant_id, o.department ORDER BY a.tenant_id, o.department
    """)
    return cur.fetchall()

def run_pipeline(db_path: str = DB_PATH, base_url: str = API_BASE_URL) -> None:
    conn = init_db(db_path)
    save_assets(conn, [clean_record(r) for r in fetch_all_assets(base_url)])
    conn.close()

if __name__ == "__main__":
    run_pipeline()
    print("Pipeline finished.")
