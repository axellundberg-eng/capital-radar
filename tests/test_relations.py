"""Relationer till Bergs, Eminova och Erik Penser Bank ur bolagens texter."""

from __future__ import annotations

from radar import relations
from radar.db import connect


def test_classify_certified_adviser_deal_roles_and_non_relations():
    ca = "Kontakt: ... Certified Adviser Bergs Securities AB Telefon: +46 8 408 933 50"
    assert relations.classify(ca, "bergs")[0] == "ca"
    assert relations.classify("Certified Adviser är Eminova Fondkommission.", "eminova")[0] == "ca"
    deal = "Rådgivare Bergs Securities AB agerar emissionsinstitut i samband med företrädesemissionen."
    assert relations.classify(deal, "bergs")[0] == "deal"
    assert relations.classify("Erik Penser Bank är finansiell rådgivare till bolaget.", "penser")[0] == "deal"
    # Motpart i en kvittningsemission eller ett avslutat CA-uppdrag är ingen relation.
    assert relations.classify("Stämman föreslår en riktad kvittningsemission till Bergs Securities AB.", "bergs") is None
    assert relations.classify("Bolaget avslutar avtalet med Bergs Securities som Certified Adviser.", "bergs") is None
    assert relations.classify("Inget om rådgivare här.", "bergs") is None


def test_run_collects_from_news_reports_and_advisers_and_lists_by_runway(tmp_path):
    connection = connect(tmp_path / "radar.db")
    with connection:
        connection.execute("INSERT INTO companies(id, name) VALUES (1, 'A'), (2, 'B'), (3, 'C')")
        connection.execute("INSERT INTO news(document_id, company_id, title, published_at, url, text) VALUES "
                           "(1, 1, 'Q3', '2026-11-01', 'u1', 'Certified Adviser Bergs Securities AB, ca@bergssecurities.se')")
        connection.execute("INSERT INTO reports(document_id, company_id, title, published_at, pdf_url) VALUES (5, 2, 'Q3', '2026-10-20', 'p')")
        connection.execute("INSERT INTO report_pages(document_id, page, text) VALUES (5, 9, 'Certified Adviser: Eminova Fondkommission AB')")
        connection.execute("INSERT INTO news(document_id, company_id, title, published_at, url) VALUES (2, 3, 'x', '2026-09-01', 'u')")
        connection.execute("INSERT INTO financing_events(news_document_id, company_id, type, status, gross_amount, currency, event_date, created_at, advisers) "
                           "VALUES (2, 3, 'rights_issue', 'completed', 1, 'SEK', '2026-09-01', 'x', 'Bergs Securities (emissionsinstitut)')")
    counts = relations.run(connection, today="2026-12-08")
    assert counts["bergs"] == 2 and counts["bergs_ca"] == 1 and counts["eminova"] == 1 and counts["penser"] == 0
    loaded = relations.load(connection)
    assert loaded[1][0]["kind"] == "ca" and loaded[3][0]["kind"] == "deal" and loaded[2][0]["party"] == "eminova"
