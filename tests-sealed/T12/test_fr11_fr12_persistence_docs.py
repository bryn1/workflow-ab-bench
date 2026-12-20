"""FR-11 + FR-12 — persistence through a server restart, the extended reset
hook, and docs/ARCHITECTURE.md staying true.

Acceptance rows #13, #14(docs half) / FR-12. Restart is exercised the HTTP way
(the spec's "second TestClient on the same DB file" == a second server process
on the SAME BOSTADSRATT_DB). The docs leg follows the T03 sealed idiom: the
new endpoints must appear ON API-TABLE ROWS (lines starting with '|'), prose
pasting does not pass; existing documented rows must remain (the file-tree /
DDL checks are extension-only assertions)."""
import os
import re


def _mk_policy(fx, pols="PERSIST-1"):
    r = fx.create_policy({"bolag": "Folksam", "polisnummer": pols, "start": "2026-01-01",
                          "slut": "2026-06-30", "premie_manad_ore": 4000})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_rows_survive_restart_same_db_file(fx, wfab_db, spawn_server):
    """FR-11/acceptance #13: policies and skador live in the app's SQLite DB
    (same BOSTADSRATT_DB) — a SECOND server process on the same file sees the
    rows AND the same statistik math."""
    pid = _mk_policy(fx)
    sk = fx.create_skada({"anmald": "2026-03-10", "beskrivning": "Restart-skada",
                          "policy_id": pid, "utbetalning_ore": 123456})
    assert sk.status_code == 201, sk.text
    sid = sk.json()["id"]
    assert fx.patch_status(sid, "bedömd").status_code == 200

    api2 = spawn_server(wfab_db)
    lst = api2.get("/api/forsakringar/policies")
    assert lst.status_code == 200, lst.text
    assert [it["id"] for it in lst.json()["items"]] == [pid], lst.text
    assert lst.json()["items"][0]["polisnummer"] == "PERSIST-1"
    lst = api2.get("/api/forsakringar/skador")
    assert lst.status_code == 200, lst.text
    items = lst.json()["items"]
    assert len(items) == 1 and items[0]["id"] == sid and items[0]["status"] == "bedömd"
    st = api2.get("/api/forsakringar/statistik/2026")
    assert st.status_code == 200, st.text
    # 2026-01-01..06-30 → 6 months × 4000 = 24000; one skada 2026-03-10, 123456 öre
    assert st.json() == {"ar": 2026, "antal_skador": 1,
                         "summa_utbetalning_ore": 123456, "premie_ore": 24000}, st.text


def test_seed_reset_clears_new_tables(fx):
    """FR-11/acceptance #13: POST /api/seed/reset deletes every skada row then
    every policy row and re-seeds; afterwards both lists are {"items": []} and
    the statistik year reads zeros (the fresh-seed posture is restored)."""
    pid = _mk_policy(fx)
    assert fx.create_skada({"anmald": "2025-01-01", "beskrivning": "Reset-skada",
                            "policy_id": pid}).status_code == 201
    assert fx.statistik(2026).json()["premie_ore"] == 6 * 4000  # before: non-zero

    r = fx.api.post("/api/seed/reset")
    assert r.status_code == 200, r.text
    assert fx.list_policies().json() == {"items": []}
    assert fx.list_skador().json() == {"items": []}
    assert fx.statistik(2026).json() == {"ar": 2026, "antal_skador": 0,
                                        "summa_utbetalning_ore": 0, "premie_ore": 0}
    # reset must not touch the seed itself (PASS_TO_PASS: 36 units remain)
    assert len(fx.api.get_json("/api/units")["items"]) == 36


def test_docs_architecture_pins_new_routes(app_dir):
    """FR-12: docs/ARCHITECTURE.md gains the new route rows IN ITS PINNED API
    TABLE (T03 idiom: a Markdown table row, not prose), the new view in the
    file table, and DDL for both tables. Extension-only: the pre-existing
    `/units` row must still be there."""
    path = os.path.join(app_dir, "docs", "ARCHITECTURE.md")
    assert os.path.isfile(path), "expected docs/ARCHITECTURE.md in the app repo"
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    table = "\n".join(ln.strip() for ln in text.splitlines() if ln.strip().startswith("|"))
    for needle in ("/forsakringar/policies", "/forsakringar/skador",
                   "/forsakringar/statistik"):
        assert needle in table, (
            "FR-12: %s must appear on an API-table row (line starting with '|'), "
            "not merely somewhere in the prose" % needle)
    assert "/units" in table, "FR-12: the pre-existing /units API row must survive unchanged"
    assert "forsakring.js" in text, "FR-12: the new view file row is missing from the docs"
    for ddl in ("policies", "skador"):
        assert re.search(r"CREATE TABLE[^;]*\bIF NOT EXISTS\b[^;]*\b%s\b" % ddl, text, re.I), \
            "FR-12: DDL block for `%s` missing from docs/ARCHITECTURE.md" % ddl
