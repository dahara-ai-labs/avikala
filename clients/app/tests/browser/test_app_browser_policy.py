"""The browser itself holds the page to the policy of C312: what a document
could try to smuggle in is stopped, and nothing is asked of another host."""

import json
import shutil
from pathlib import Path

from browser.conftest import Open
from slm_ocr_app import server
from webapp_support import listening, running

# Recorded before anything else of the page is read.
_LISTEN = """
window.blocked = [];
document.addEventListener("securitypolicyviolation", (event) => {
  window.blocked.push(event.effectiveDirective);
});
"""

_PAGE = """<!doctype html>
<meta charset="utf-8">
<title>What the policy stops</title>
<script src="listen.js"></script>
<script>window.inlineScriptRan = true;</script>
<style>#by-element {{ color: rgb(1, 2, 3); }}</style>
<p id="by-element">a</p>
<p id="by-attribute" style="color: rgb(1, 2, 3)">b</p>
<p id="by-script">c</p>
<button id="handled" onclick="window.handlerRan = true">d</button>
<div id="target"></div>
<form id="form" action="{other}/form" method="post"></form>
<script src="attempts.js" type="module"></script>
"""

# Each attempt says whether it was stopped.
_ATTEMPTS = """
const OTHER = "{other}";
const stopped = {{}};
const colour = (id) => getComputedStyle(document.getElementById(id)).color;
const throws = (run) => {{
  try {{
    run();
    return false;
  }} catch {{
    return true;
  }}
}};

document.getElementById("handled").click();
stopped["an inline script"] = window.inlineScriptRan !== true;
stopped["an inline handler"] = window.handlerRan !== true;
stopped["a style element"] = colour("by-element") !== "rgb(1, 2, 3)";
stopped["a style attribute"] = colour("by-attribute") !== "rgb(1, 2, 3)";
document.getElementById("by-script").setAttribute("style", "color: rgb(1, 2, 3)");
stopped["a style set by script"] = colour("by-script") !== "rgb(1, 2, 3)";
stopped["eval"] = throws(() => eval("window.evalRan = true")) && !window.evalRan;
stopped["a function from a string"] = throws(() => new Function("return 1")());
const target = document.getElementById("target");
stopped["innerHTML of a string"] =
  throws(() => {{
    target.innerHTML = "<b>smuggled</b>";
  }}) && target.children.length === 0;
stopped["a policy of its own"] = throws(() =>
  trustedTypes.createPolicy("mine", {{ createHTML: (text) => text }}),
);

stopped["a picture"] = await new Promise((done) => {{
  const picture = new Image();
  picture.onload = () => done(false);
  picture.onerror = () => done(true);
  picture.src = `${{OTHER}}/picture.png`;
}});
const rejected = (promise) => promise.then(() => false, () => true);
stopped["a request"] = await rejected(fetch(`${{OTHER}}/fetch`));
stopped["a request nobody reads"] = await rejected(
  fetch(`${{OTHER}}/no-cors`, {{ mode: "no-cors" }}),
);
navigator.sendBeacon?.(`${{OTHER}}/beacon`, "x");
// Firefox throws where the policy stops a form; the others say nothing. The
// listener at the other host, and the recorded violation, say what happened.
throws(() => document.getElementById("form").submit());
await new Promise((done) => setTimeout(done, 1500));

const said = document.createElement("output");
said.textContent = JSON.stringify({{ stopped, blocked: window.blocked }});
document.body.append(said);
"""


def test_the_browser_stops_what_the_policy_forbids(
    open_tab: Open, tmp_path: Path
) -> None:
    web = tmp_path / "web"
    shutil.copytree(server.WEB, web)
    with listening(
        200, pages={"/": ("text/html", "<link rel=icon href=data:,><p>here</p>")}
    ) as other:
        # Another host, as a browser tells hosts apart, served by this computer.
        address = f"http://localhost:{other.port}"
        (web / "policy.html").write_text(_PAGE.format(other=address), "utf-8")
        (web / "listen.js").write_text(_LISTEN, "utf-8")
        (web / "attempts.js").write_text(_ATTEMPTS.format(other=address), "utf-8")

        tab = open_tab()
        tab.page.goto(address)  # The other host can be reached, without a policy.
        assert [path for path, _ in other.asked][:1] == ["/"]
        other.asked.clear()

        with running(web=web) as app:
            # The form's blocked submission starts a navigation that never ends,
            # so the load is not waited for.
            tab.page.goto(f"{app.origin}/policy.html", wait_until="commit")
            said = tab.page.locator("output").text_content()
            assert tab.page.url == f"{app.origin}/policy.html"
        asked = [path for path, _ in other.asked]

    assert said
    found = json.loads(said)
    assert found["stopped"] == dict.fromkeys(found["stopped"], True)
    assert len(found["stopped"]) == 12
    assert asked == []
    assert set(found["blocked"]) == {
        "connect-src",
        "form-action",
        "img-src",
        "require-trusted-types-for",
        "script-src-attr",
        "script-src-elem",
        "style-src-attr",
        "style-src-elem",
        "trusted-types",
    }
