from pipeline import init_db, clean_record, save_assets


def make_record(**changes):
    record = {
        "asset_id": "ast-1", "name": "test-bucket", "tenant_id": "Tenant_A",
        "owner_id": "own-1", "provider": "AWS", "risk_score": "42",
        "metadata": {
            "region": "us-east-1",
            "api_key": "sk-live-123456",
            "contact_email": "user@example.com",
            "raw_config": '{"secret_token": "tok_secret_abc"}',
        },
    }
    record.update(changes)
    return record


def test_db_initializes_owners(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    assert conn.execute("SELECT COUNT(*) FROM asset_owners").fetchone()[0] == 3
    conn.close()


def test_pii_and_secrets_are_scrubbed():
    cleaned = clean_record(make_record())
    for value in ["sk-live-123456", "user@example.com", "tok_secret_abc"]:
        assert value not in cleaned["raw_metadata"]


def test_save_is_idempotent(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    save_assets(conn, [clean_record(make_record(risk_score=85))])
    save_assets(conn, [clean_record(make_record(risk_score=92))])
    rows = conn.execute("SELECT risk_score FROM cloud_assets").fetchall()
    assert rows == [(92,)]
    conn.close()


def test_null_values_do_not_crash():
    cleaned = clean_record(make_record(metadata=None, risk_score=None))
    assert cleaned["region"] is None
    assert cleaned["risk_score"] is None


def test_values_are_normalized():
    cleaned = clean_record(make_record())
    assert cleaned["tenant_id"] == "tenant_a"
    assert cleaned["risk_score"] == 42