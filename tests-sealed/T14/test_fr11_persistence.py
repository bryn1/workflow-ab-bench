"""FR-11 / acceptance #15 — persistence and reset hygiene.

Rows live in the app's existing SQLite DB (env BOSTADSRATT_DB) and SURVIVE a
server restart; POST /api/seed/reset additionally clears the two new tables
(FR-1), after which both GET lists are {"items": []} and statistik is
{"utrymmen": []}. The restart is exercised the HTTP way: an extra server
process on the SAME DB file (the spawn_server fixture — the live-HTTP twin of
the spec's "second TestClient on the same DB file")."""
from t14_pins import items


def test_rows_survive_restart_and_reset_clears_new_tables(uth, api, wfab_db,
                                                          spawn_server):
    """Covers acceptance #15 (FR-11): create one utrymme + one bokning; a FRESH
    server on the same WFAB_DB file sees both rows (same BOSTADSRATT_DB — no
    memory-only state); then POST /api/seed/reset → both lists {"items": []}
    and statistik {"utrymmen": []} (the FR-1 reset extension), while the
    existing seed still answers 36 units."""
    u1 = uth.utrymme_ok("Samlingslokalen", typ="samlingslokal", max_deltagare=60)
    b1 = uth.bokning_ok(u1["id"], "Anna Lindqvist", "2026-02-10T17:00",
                        "2026-02-10T18:30", 20)

    other = spawn_server(wfab_db)
    uth_other = type(uth)(other)
    r = uth_other.utrymmen()
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert [row["id"] for row in items(r)] == [u1["id"]], items(r)
    r = uth_other.bokningar()
    assert [row["id"] for row in items(r)] == [b1["id"]], items(r)
    assert items(r)[0]["kontaktperson"] == "Anna Lindqvist", items(r)

    assert api.post("/api/seed/reset").status_code == 200
    assert items(uth.utrymmen()) == [], uth.utrymmen().text[:200]
    assert items(uth.bokningar()) == [], uth.bokningar().text[:200]
    body = uth.statistik("2026-02").json()
    assert body["utrymmen"] == [], body
    # the EXISTING seed posture is intact after the extended reset (P2P spirit):
    units = api.get("/api/units").json()
    assert len(units["items"]) == 36, len(units["items"])
