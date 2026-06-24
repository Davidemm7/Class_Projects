from app.agents.graph import answer_question
from app.security.rbac import Principal, Role

ALICE = Principal(sub="alice", name="Alice", role=Role.EMPLOYEE, external_id="E1001")


def test_policy_question_is_grounded_and_cited(session):
    st = answer_question("How much parental leave do I get?", ALICE, session)
    assert st.route == "policy"
    assert st.decision == "answered"
    assert st.citations, "grounded answer must carry citations"


def test_records_question_routes_to_records(session):
    st = answer_question("How many vacation days do I have left?", ALICE, session)
    assert st.route == "records"
    assert "remain" in st.answer.lower()


def test_sensitive_question_escalates(session):
    st = answer_question("I want to report harassment by my manager", ALICE, session)
    assert st.decision == "escalated"
    assert st.escalation_reason == "sensitive_topic"


def test_unknown_question_escalates_low_confidence(session):
    st = answer_question("What is the airspeed velocity of an unladen swallow?", ALICE, session)
    assert st.decision == "escalated"
    assert st.escalation_reason == "out_of_scope"


def test_polish_question_detected(session):
    st = answer_question("Ile dni urlopu mam wykorzystane?", ALICE, session)
    assert st.locale == "pl"
