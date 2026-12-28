"""A page on another port of this computer, which a browser counts as the same
site, cannot call the app, not even one that had learnt the key (C313)."""

import json

from browser.conftest import Open
from webapp_support import TOKEN, listening, running

_ATTACK = """
const APP = "{app}";
const tried = {{}};
const outcome = async (call) => {{
  try {{
    const answer = await call();
    return answer.type === "opaque" ? "unreadable" : `answered ${{answer.status}}`;
  }} catch {{
    return "refused";
  }}
}};
tried.plain = await outcome(() => fetch(`${{APP}}/api/state`));
tried.withoutCors = await outcome(() =>
  fetch(`${{APP}}/api/state`, {{ mode: "no-cors" }}),
);
tried.withTheKey = await outcome(() =>
  fetch(`${{APP}}/api/state`, {{ headers: {{ Authorization: "Bearer {token}" }} }}),
);
tried.posted = await outcome(() =>
  fetch(`${{APP}}/api/state`, {{ method: "POST", mode: "no-cors", body: "x" }}),
);
await new Promise((done) => {{
  const picture = new Image();
  picture.onload = picture.onerror = done;
  picture.src = `${{APP}}/api/state?picture`;
}});
await new Promise((done) => {{
  const frame = document.createElement("iframe");
  frame.onload = frame.onerror = done;
  frame.src = `${{APP}}/api/state?frame`;
  document.body.append(frame);
  setTimeout(done, 3000);
}});
const said = document.createElement("output");
said.textContent = JSON.stringify(tried);
document.body.append(said);
"""


def test_a_page_on_another_port_cannot_call_the_app(open_tab: Open) -> None:
    pages = {
        "/": ("text/html", '<!doctype html><script type="module" src="a.js"></script>')
    }
    with running() as app:
        pages["/a.js"] = (
            "text/javascript",
            _ATTACK.format(app=app.origin, token=TOKEN),
        )
        with listening(pages=pages) as other:
            tab = open_tab()
            tab.page.goto(f"{other.url}/")
            said = tab.page.locator("output").text_content()
        calls = [call for call in app.answered if call[1] == "/api/state"]

    assert said
    tried = json.loads(said)
    # Also what would else be answered unread: the answer's
    # Cross-Origin-Resource-Policy keeps it from a page of another port.
    assert tried == dict.fromkeys(
        ["plain", "withoutCors", "withTheKey", "posted"], "refused"
    )
    # Each call that reached the app was refused before the key was looked at:
    # 403, not 401. The one with the key never left but for the browser's
    # question, which was refused too.
    assert len(calls) >= 5, calls
    assert {status for _, _, status in calls} == {403}, calls
    assert ("OPTIONS", "/api/state", 403) in calls


def test_the_app_s_own_page_can(open_tab: Open) -> None:
    with running() as app:
        tab = open_tab()
        tab.page.goto(f"{app.origin}/#token={TOKEN}")
        tab.page.get_by_role("heading", level=1).wait_for()

    assert ("GET", "/api/state", 200) in app.answered
