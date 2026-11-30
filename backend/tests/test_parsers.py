from bs4 import BeautifulSoup

from ingestion.ingest import statute_lines
from ingestion.parsers import clean_lines, parse_headed_page, parse_statute, split_long

SAMPLE = """PART VII
RULES RELATING TO RENT
Notice of rent increase required
116 (1) A landlord shall not increase the rent charged to a tenant for a rental unit without first giving the tenant at least 90 days written notice of the landlord's intention to do so.
Same
(2) Subsection (1) applies even if the rent charge is being increased in accordance with an order.
Section Amendments with date in force (d/m/y)
12 month rule
119 (1) A landlord who is lawfully entitled to increase the rent charged to a tenant for a rental unit may do so only if at least 12 months have elapsed.
"""

# Regulation style numbering, plus a list item (3.) whose number is higher than its
# section (2.). It must stay inside section 2, not become a fake section 3.
REG_SAMPLE = """PART I
GENERAL
Definitions
1. (1) In this Regulation,
"capital expenditure" means an expenditure.
Rent deposit
1.1 (1) A landlord may require a deposit.
Exemptions
2. (1) The following are exempt:
1. Units in a building with a mortgage.
2. Units owned by a non profit.
3. Units in a care home.
Notice of rent increase
9. A notice of rent increase shall be in a form approved by the Board.
"""


def test_statute_sections_and_headnotes():
    chunks = parse_statute(clean_lines(SAMPLE), "RTA")
    refs = [c.section_ref for c in chunks]
    assert refs == ["RTA s. 116", "RTA s. 119"]
    assert chunks[0].heading_path == "Part VII Rules Relating To Rent > Notice of rent increase required"
    assert "(2) Subsection (1)" in chunks[0].text      # subsections stay with their section
    assert "Section Amendments" not in chunks[0].text  # boilerplate removed
    assert chunks[1].heading_path.endswith("12 month rule")


def test_long_sections_are_split():
    text = "\n".join(["word " * 100] * 8)
    pieces = split_long(text)
    assert len(pieces) > 1 and all(len(p.split()) <= 450 for p in pieces)


def test_headed_page():
    blocks = [("h", "Rent increase guideline"), ("p", "The guideline is set each year."), ("h", "Exemptions"), ("p", "Some units are exempt.")]
    chunks = parse_headed_page(blocks, "Ontario.ca rent increases")
    assert [c.section_ref for c in chunks] == ["Ontario.ca rent increases: Rent increase guideline",
                                               "Ontario.ca rent increases: Exemptions"]


def test_section_numbers_in_their_own_tags_are_joined():
    html = "<main>" + "".join(
        f'<p class="section-e"><b>{n}</b> <span>(1)</span> A landlord shall do thing {n}.</p>'
        for n in range(100, 160)
    ) + "</main>"
    lines = statute_lines(BeautifulSoup(html, "html.parser").find("main"))
    chunks = parse_statute(lines, "RTA")
    assert len(chunks) == 60
    assert chunks[16].section_ref == "RTA s. 116"


def test_regulation_numbers_with_period_and_inner_lists():
    chunks = parse_statute(clean_lines(REG_SAMPLE), "O. Reg. 516/06")
    assert [c.section_ref for c in chunks] == [
        "O. Reg. 516/06 s. 1", "O. Reg. 516/06 s. 1.1", "O. Reg. 516/06 s. 2", "O. Reg. 516/06 s. 9"]
    assert "2. Units owned by" in chunks[2].text        # lower numbered list item stayed in section 2
    assert "3. Units in a care home" in chunks[2].text  # higher numbered list item stayed too
    assert chunks[3].heading_path.endswith("Notice of rent increase")