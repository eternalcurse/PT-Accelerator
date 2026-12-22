from unittest.mock import MagicMock

import pytest
import requests

from app.services.torrent_clients import DownloaderError, query

CLIENT = dict(
    host="localhost",
    port=8080,
    name="client",
    type="qbittorrent",
    username="staff",
    password="sample-password",
)


def response(code=200, body=None, headers=None):
    r = MagicMock(status_code=code, text=body if isinstance(body, str) else "", headers=headers or {})
    r.json.return_value = body
    return r


class MockSession(requests.Session):
    def __init__(self, *answers):
        super().__init__()
        self.request = MagicMock(side_effect=answers)


@pytest.mark.parametrize("code,reply", [(200, "Ok."), (204, "")])
def test_qb_login_both_generations(code, reply):
    session = MockSession(
        response(code, reply),
        response(200, "v5.2.0"),
        response(
            body={
                "trackers": {
                    "https://Tracker.example.org:8080/t/privatekey": [],
                    "udp://udp.example.org:9000": [],
                }
            }
        ),
        response(),
    )
    version, result = query(CLIENT, collect=True, session_factory=lambda: session)
    assert version == "v5.2.0" and result == {"tracker.example.org"}
    assert session.request.call_count == 4
    assert all(not call.kwargs["allow_redirects"] for call in session.request.call_args_list)


def test_qb_token_does_not_login_or_logout():
    session = MockSession(
        response(200, "v5.3.0"),
        response(body={}),
        response(body=[{"hash": "sample"}]),
        response(body=[{"url": "https://tracker.example.org/announce"}]),
    )
    assert query({**CLIENT, "api_key": "testkey"}, collect=True, session_factory=lambda: session)[1] == {
        "tracker.example.org"
    }
    assert all("/auth/" not in c.args[1] for c in session.request.call_args_list)
    assert session.headers["Authorization"] == "Bearer testkey"


@pytest.mark.parametrize("code", [401, 403, 302])
def test_credentials_do_not_follow_redirects(code):
    with pytest.raises(DownloaderError):
        query(CLIENT, session_factory=lambda: MockSession(response(code)))


@pytest.mark.parametrize("modern", [True, False])
def test_transmission(modern):
    payload = {"torrents": [{"trackers": [{"announce": "https://tr.example.org:8081/announce?secret"}]}]}
    answers = [response(409, headers={"X-Transmission-Session-Id": "sample"})]
    if modern:
        answers.extend(
            [
                response(body={"jsonrpc": "2.0", "result": {"version": "4.1.1"}}),
                response(body={"jsonrpc": "2.0", "result": payload}),
            ]
        )
    else:
        answers.extend(
            [
                response(body={"result": "method name not recognized"}),
                response(body={"result": "success", "arguments": {"version": "4.0.6"}}),
                response(body={"result": "success", "arguments": payload}),
            ]
        )
    session = MockSession(*answers)
    assert query({**CLIENT, "type": "transmission"}, collect=True, session_factory=lambda: session)[
        1
    ] == {"tr.example.org"}
    assert session.headers["X-Transmission-Session-Id"] == "sample"
    assert session.request.call_args.kwargs["json"]["method"] == (
        "torrent_get" if modern else "torrent-get"
    )
