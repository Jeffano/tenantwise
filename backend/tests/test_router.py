from app.retrieval import Chunk, clean_for_search, keyword_text, expand_form_names
from app.router import route


def chunk(ref, rrf):
    return Chunk(id=ref, section_ref=ref, heading_path="", url="", text="", source_title="", rrf=rrf, similarity=0.7)


def test_simple_question_goes_to_small_model():
    d = route("How much notice is needed for a rent increase?", [chunk("RTA s. 116", 0.03), chunk("RTA s. 119", 0.01)])
    assert d.tier == "small" and d.reason == "default_simple"


def test_scenario_escalates():
    d = route("My rent is $1,800 and I got 30 days notice in March. Is that valid?", [chunk("RTA s. 116", 0.03)])
    assert d.tier == "large" and "scenario_with_specifics" in d.reason


def test_multi_part_escalates():
    d = route("Can they raise rent? And can they enter without notice?", [chunk("RTA s. 116", 0.03)])
    assert d.tier == "large" and "multi_part" in d.reason


def test_force_overrides():
    assert route("anything", [], force="large").tier == "large"


def test_search_text_drops_placeholders_and_domain_stopwords():
    out = keyword_text(clean_for_search(
        "I live at [ADDRESS]. Can my landlord ban pets? What about N12 and s. 48.1?"))
    assert "ADDRESS" not in out and "landlord" not in out
    assert "pets" in out and "N12" in out and "48.1" in out

def test_form_names_are_expanded_to_legal_terms():
    assert "non-payment of rent" in expand_form_names("What is an N4?")
    assert "repairs renovations" in expand_form_names("I got an n13 notice")
    assert expand_form_names("Can my landlord raise rent?") == "Can my landlord raise rent?"