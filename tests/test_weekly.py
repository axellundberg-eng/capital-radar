"""Veckans bolag (weekly.py): kontaktstycket och att samma bolag inte föreslås varje vecka."""

from radar import weekly
from radar.db import connect


def test_contact_block_is_read_from_the_end_of_a_release():
    text = ("BolagX AB offentliggör delårsrapport. Kontakt: se nedan. Lång text om verksamheten. "
            "För ytterligare information, vänligen kontakta: Anna Svensson, VD, Tel: +46 70 123 45 67, "
            "E-post: anna.svensson@bolagx.se Om BolagX BolagX utvecklar ... Certified Adviser är Mangold.")
    found = weekly.contacts_from(text)
    assert found["emails"] == ["anna.svensson@bolagx.se"]
    assert found["phones"] == ["+46 70 123 45 67"]
    assert "Anna Svensson" in found["block"] and "Certified Adviser" not in found["block"]


def test_english_contact_block():
    text = "For further information, please contact: John Smith, CEO, phone +46 8 555 123 00, john@company.com About Company"
    found = weekly.contacts_from(text)
    assert found["emails"] == ["john@company.com"] and found["phones"]


def test_no_contact_block_gives_none():
    assert weekly.contacts_from("Bolaget meddelar att stämman hålls i maj.") is None


def test_recent_picks_are_skipped_for_six_weeks(tmp_path):
    connection = connect(tmp_path / "radar.db")
    weekly.record_picks(connection, [1, 2], "2026-11-01")
    assert weekly.recent_picks(connection, "2026-12-06") == {1, 2}
    assert weekly.recent_picks(connection, "2026-12-14") == set()
