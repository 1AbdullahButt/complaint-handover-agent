"""Tests for the web pages (web/app.py), using Flask's built-in test client (no browser needed)."""

import pytest

from agent import cases, inbox, settings
from web.app import app

RACHEL = "Rachel Carter (Complaints Officer)"


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def start(client, customer_id, message):
    response = client.post("/chat", data={"customer_id": customer_id, "message": message})
    assert response.status_code == 302
    return response.headers["Location"].rsplit("/", 1)[-1]  # the case ID


def test_every_page_loads(client):
    for page in ["/", "/chat", "/inbox", "/cases", "/audit"]:
        assert client.get(page).status_code == 200, page


def test_customer_chat_case_1(client):
    case_id = start(client, "CUST-001", "I sent $40 to my brother yesterday and he didn't get it.")
    page = client.get(f"/chat/{case_id}").get_data(as_text=True)
    assert "will complete automatically" in page
    messages = client.get(f"/chat/{case_id}/messages.json").get_json()["messages"]
    assert [m["sender"] for m in messages] == ["customer", "agent"]


def test_handover_shows_in_inbox_and_case_page(client):
    case_id = start(client, "CUST-002", "My $500 payment failed, TXN-1002")
    assert case_id in client.get("/inbox").get_data(as_text=True)
    page = client.get(f"/inbox/{case_id}").get_data(as_text=True)
    for text in ["Summary", "Evidence checked", "Why a human is needed", "Rule 1 (Amount above limit)",
                 "agent recommends", "Save decision"]:
        assert text in page, text


def test_decision_from_the_web_page(client):
    case_id = start(client, "CUST-002", "My $500 payment failed, TXN-1002")
    response = client.post(f"/inbox/{case_id}", data={"decision": "approve", "note": "R03 confirmed", "who": RACHEL},
                           follow_redirects=True)
    assert "Decision saved" in response.get_data(as_text=True)
    case = cases.load_case(case_id)
    assert case["status"] == "closed" and case["refund"]["approved_by"] == RACHEL
    assert "approved a refund of $500.00" in case["messages"][-1]["text"]
    assert "R03 confirmed" in client.get("/audit").get_data(as_text=True)


def test_scam_reject_with_fraud_tick(client):
    case_id = start(client, "CUST-003", "I shared the OTP with a caller, TXN-1003")
    client.post(f"/inbox/{case_id}", data={"decision": "reject", "note": "OTP shared", "who": RACHEL,
                                           "reported_to_fraud": "1"})
    assert "reported the receiving account" in cases.load_case(case_id)["messages"][-1]["text"]


def test_invalid_decision_shows_error(client):
    case_id = start(client, "CUST-002", "My $500 payment failed, TXN-1002")
    response = client.post(f"/inbox/{case_id}", data={"decision": "reject", "note": "", "who": RACHEL},
                           follow_redirects=True)
    assert "Not saved" in response.get_data(as_text=True)
    assert cases.load_case(case_id)["status"] == "waiting_for_human"


def test_need_more_info_round_trip(client):
    case_id = start(client, "CUST-004", "I sent $57 to my sister, TXN-1004, she never got it")
    client.post(f"/inbox/{case_id}", data={"decision": "need_more_info", "note": "What exact amount?", "who": RACHEL})
    assert "What exact amount?" in client.get(f"/chat/{case_id}").get_data(as_text=True)
    client.post(f"/chat/{case_id}", data={"message": "It was $75."})
    assert cases.load_case(case_id)["status"] == "waiting_for_human"
    assert inbox.items_for(RACHEL)[0]["kind"] == "handed_back"


def test_reset_deletes_everything(client):
    start(client, "CUST-002", "My $500 payment failed, TXN-1002")
    client.post("/reset")
    assert cases.list_cases() == []


def test_unknown_case_is_404(client):
    assert client.get("/inbox/CASE-9999").status_code == 404
    assert client.get("/chat/CASE-9999").status_code == 404


def test_fast_timers_tick_on_new_chat(client):
    response = client.post("/chat", data={"customer_id": "CUST-005", "fast_timers": "1",
                                          "message": "My $300 rent payment failed, TXN-1005"})
    case_id = response.headers["Location"].rsplit("/", 1)[-1]
    assert cases.load_case(case_id)["fast_timers"] is True
    assert "fast demo timers" in client.get(f"/inbox/{case_id}").get_data(as_text=True)


# ------------------------------------------------------------------
# Login (DEMO_PASSWORD)
# ------------------------------------------------------------------

def login(username, password):
    import base64
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def test_no_password_means_no_login(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_PASSWORD", "")
    assert client.get("/").status_code == 200


def test_password_needed_on_every_page(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_PASSWORD", "s3cret")
    for page in ["/", "/chat", "/inbox", "/cases", "/audit", "/static/style.css", "/chat/CASE-0001/messages.json"]:
        response = client.get(page)
        assert response.status_code == 401, page
        assert response.headers["WWW-Authenticate"].startswith("Basic")
    # Changing things is blocked too.
    assert client.post("/chat", data={"customer_id": "CUST-002", "message": "TXN-1002"}).status_code == 401
    assert client.post("/reset").status_code == 401
    assert cases.list_cases() == []


def test_wrong_password_refused_right_one_any_username(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_PASSWORD", "s3cret")
    assert client.get("/", headers=login("rachel", "wrong")).status_code == 401
    assert client.get("/", headers=login("rachel", "")).status_code == 401
    assert client.get("/", headers=login("rachel", "s3cret")).status_code == 200
    assert client.get("/inbox", headers=login("anyone", "s3cret")).status_code == 200


def test_non_ascii_password_works(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_PASSWORD", "päss")
    assert client.get("/", headers=login("x", "päss")).status_code == 200
    assert client.get("/", headers=login("x", "pass")).status_code == 401
