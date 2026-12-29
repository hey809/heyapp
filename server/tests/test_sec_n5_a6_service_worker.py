"""Night 5, A6 (N5-A6-1): the web client's service worker must leave the server's own pages alone.

`web/sw.js` controls the whole origin (scope "/"). Its page rule was: every navigation that is not under /api/,
/docs, /redoc or /openapi.json is fetched, and a 200 text/html answer is stored as the app shell ("/index.html" in
Cache Storage). /admin and /legal are pages too, rendered by the server, so:

  - the operator's review pages (who is waiting for an ID review, the audit trail with addresses, a CSRF token) were
    written to Cache Storage although they are sent `Cache-Control: no-store`, stayed there after Sign out, and were
    shown to whoever opened the app offline in that browser;
  - anyone who read /legal/terms and then started the app offline was shown the Terms instead of the app.

Seen in headless Chrome against a private server (team notes, A6 report). These tests run the REAL sw.js under node
with a fake Cache Storage and a fake network, so they fail if a rebuilt worker loses the rule. The first test needs no
node at all.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SW = Path(__file__).resolve().parents[1] / "web" / "sw.js"
NODE = shutil.which("node")

# Every address prefix the SERVER answers with a page of its own (app/main.py: the routers included before the web
# app's catch-all). A navigation there is not the app shell and must never be handled, let alone stored.
SERVER_PAGES = ("/admin", "/admin/", "/admin/login", "/admin/queue", "/admin/case/abc", "/admin/audit",
                "/legal", "/legal/privacy", "/legal/terms", "/legal/delete-account", "/legal/support",
                "/docs", "/redoc", "/openapi.json", "/api/health")


def test_the_never_list_names_every_page_the_server_renders_itself():
    """No node needed: read the list out of the file and apply the worker's own rule (`p === d || p.startsWith(d)`)."""
    src = SW.read_text(encoding="utf-8")
    m = re.search(r"const NEVER = (\[[^\]]*\]);", src)
    assert m, "sw.js no longer declares NEVER the way this test reads it; update the test with the worker"
    never = json.loads(m.group(1))
    missed = [p for p in SERVER_PAGES if not any(p == d or p.startswith(d) for d in never)]
    assert not missed, f"the service worker would treat these server pages as the app shell: {missed}"


HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const ORIGIN = "https://hey.example";
const SHELL = "<!doctype html><title>Hey</title><div id=root></div>";

const stores = new Map();
const pathOf = (r) => new URL(typeof r === "string" ? r : r.url, ORIGIN).pathname;
class FakeRequest {
  constructor(url, init = {}) {
    this.url = new URL(typeof url === "string" ? url : url.url, ORIGIN).href;
    this.method = init.method || "GET"; this.mode = init.mode || "cors"; this.headers = new Headers(init.headers || {});
  }
}
const net = { online: true, pages: {} };
const answer = (path) => {
  if (!net.online) throw new TypeError("Failed to fetch");
  const p = net.pages[path] || { status: 200, type: "text/html; charset=utf-8", cc: "no-cache", body: SHELL };
  const res = new Response(p.body, { status: p.status, headers: { "content-type": p.type, "cache-control": p.cc } });
  return res;
};
const cacheOf = (name) => {
  if (!stores.has(name)) stores.set(name, new Map());
  const m = stores.get(name);
  return {
    put: async (req, res) => { m.set(pathOf(req), res); },
    add: async (req) => { const res = answer(pathOf(req)); if (!res.ok) throw new TypeError("bad status"); m.set(pathOf(req), res); },
    addAll: async (reqs) => { for (const r of reqs) { const res = answer(pathOf(r)); if (!res.ok) throw new TypeError("bad status"); m.set(pathOf(r), res); } },
    match: async (req) => { const hit = m.get(pathOf(req)); return hit ? hit.clone() : undefined; },
    delete: async (req) => m.delete(pathOf(req)),
  };
};
const caches = {
  open: async (name) => cacheOf(name),
  keys: async () => [...stores.keys()],
  delete: async (name) => stores.delete(name),
  match: async (req, opts = {}) => {
    for (const name of (opts.cacheName ? [opts.cacheName] : [...stores.keys()])) {
      const hit = await cacheOf(name).match(req); if (hit) return hit;
    }
    return undefined;
  },
};
const listeners = {};
const self_ = {
  location: { origin: ORIGIN }, clients: { claim: async () => {} }, skipWaiting: () => {},
  addEventListener: (type, fn) => { listeners[type] = fn; },
};
const sandbox = { self: self_, caches, fetch: async (req) => answer(pathOf(req)), Request: FakeRequest, Response, Headers,
                  URL, console, setTimeout, Promise };
vm.runInNewContext(src, sandbox, { filename: "sw.js" });

const lifecycle = async (type) => { let p = Promise.resolve(); listeners[type]({ waitUntil: (x) => { p = x; } }); await p; };
const settle = () => new Promise((r) => setTimeout(r, 5));
const shellName = () => [...stores.keys()].find((k) => k.startsWith("hey-shell-"));
const shellText = async () => { const hit = await cacheOf(shellName()).match("/index.html"); return hit ? await hit.text() : null; };
const navigate = async (path) => {
  const ev = { request: new FakeRequest(path, { mode: "navigate" }), handled: null, respondWith(p) { this.handled = p; } };
  listeners.fetch(ev);
  let body = null, failed = false;
  if (ev.handled) { try { body = await (await ev.handled).text(); } catch (e) { failed = true; } }
  await settle();
  return { handled: !!ev.handled, body, failed };
};

(async () => {
  const out = {};
  net.pages["/admin/queue"] = { status: 200, type: "text/html; charset=utf-8", cc: "no-store", body: "ADMIN QUEUE: Anna Eriksson csrf=1234" };
  net.pages["/legal/terms"] = { status: 200, type: "text/html; charset=utf-8", cc: "public, max-age=300", body: "TERMS OF USE" };
  net.pages["/private-page"] = { status: 200, type: "text/html; charset=utf-8", cc: "private, no-store", body: "SOMETHING PRIVATE" };

  await lifecycle("install"); await lifecycle("activate");
  out.shell_after_install = await shellText();

  out.admin = await navigate("/admin/queue");
  out.shell_after_admin = await shellText();
  out.legal = await navigate("/legal/terms");
  out.shell_after_legal = await shellText();
  out.no_store = await navigate("/private-page");
  out.shell_after_no_store = await shellText();
  out.app = await navigate("/chats/abc");
  out.shell_after_app = await shellText();

  net.online = false;
  out.offline_app = await navigate("/");
  out.offline_admin = await navigate("/admin/queue");
  net.online = true;

  // an earlier worker left the operator's page behind as the shell; this worker takes over
  await cacheOf(shellName()).put("/index.html", new Response("ADMIN QUEUE left by the old worker",
    { headers: { "content-type": "text/html", "cache-control": "no-store" } }));
  await lifecycle("activate");
  out.shell_after_takeover = await shellText();

  // the same, but the takeover happens with no network
  await cacheOf(shellName()).put("/index.html", new Response("ADMIN QUEUE left by the old worker",
    { headers: { "content-type": "text/html", "cache-control": "no-store" } }));
  net.online = false;
  await lifecycle("activate");
  out.shell_after_offline_takeover = await shellText();
  process.stdout.write(JSON.stringify({ shell: SHELL, out }));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    if not NODE:
        pytest.skip("node is not installed here; the static test above still guards the NEVER list")
    harness = tmp_path_factory.mktemp("sw") / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    run = subprocess.run([NODE, str(harness), str(SW)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout)


def test_the_worker_installs_the_real_shell(worker):
    assert worker["out"]["shell_after_install"] == worker["shell"]


def test_an_admin_page_is_never_handled_or_stored(worker):
    out = worker["out"]
    assert out["admin"]["handled"] is False, "the worker answered a navigation to /admin itself"
    assert out["shell_after_admin"] == worker["shell"], "an /admin page was stored as the app shell"


def test_a_legal_page_is_never_handled_or_stored(worker):
    out = worker["out"]
    assert out["legal"]["handled"] is False
    assert out["shell_after_legal"] == worker["shell"], "a /legal page was stored as the app shell"


def test_a_page_sent_no_store_is_never_stored_as_the_shell(worker):
    """Belt and braces for a page the NEVER list does not know yet: `no-store` means what it says."""
    out = worker["out"]
    assert out["no_store"]["body"] == "SOMETHING PRIVATE", "the page itself must still be shown"
    assert out["shell_after_no_store"] == worker["shell"], "a no-store page was stored as the app shell"


def test_app_routes_still_work_online_and_offline(worker):
    out = worker["out"]
    assert out["app"]["handled"] is True and out["app"]["body"] == worker["shell"]
    assert out["shell_after_app"] == worker["shell"]
    assert out["offline_app"]["handled"] is True and out["offline_app"]["body"] == worker["shell"], \
        "offline, the app must still open from the stored shell"
    assert out["offline_admin"]["handled"] is False, "offline, /admin must fail in the browser, not show the app shell"


def test_a_shell_poisoned_by_the_old_worker_is_replaced_when_this_one_takes_over(worker):
    out = worker["out"]
    assert out["shell_after_takeover"] == worker["shell"], "the operator's page left by the old worker is still there"
    assert out["shell_after_offline_takeover"] in (None, worker["shell"]), \
        "with no network, a stored no-store page must at least be dropped"
