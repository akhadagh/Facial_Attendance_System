// Face capture page: shows the live preview and polls the capture status twice a second.
(function () {
  var root = document.getElementById("capture");
  if (!root) return;
  var img = document.getElementById("preview");
  var empty = document.getElementById("preview-empty");
  var els = {
    instruction: document.getElementById("instruction"),
    bar: document.getElementById("bar"),
    text: document.getElementById("progress-text"),
    reason: document.getElementById("reason"),
    state: document.getElementById("state"),
    start: document.getElementById("start-card"),
    stop: document.getElementById("stop-card")
  };
  var endings = {
    done: "Capture complete. You can now train the model, or capture another batch later.",
    stopped: "Capture stopped. The images accepted so far are kept.",
    timed_out: "Time limit reached. The images accepted so far are kept.",
    error: "Capture stopped because of a problem (see the message above)."
  };
  var streaming = false;

  function startStream() {
    if (streaming) return;
    streaming = true;
    img.src = root.dataset.streamUrl + "?t=" + Date.now();
    img.hidden = false;
    empty.hidden = true;
  }
  function stopStream() {
    streaming = false;
    img.removeAttribute("src");
    img.hidden = true;
    empty.hidden = false;
  }

  function show(s) {
    if (s.state === "idle") { stopStream(); return; }
    var pct = s.target ? Math.round(100 * s.accepted / s.target) : 0;
    els.bar.style.width = pct + "%";
    els.text.textContent = s.accepted + " of " + s.target + " images accepted";
    els.instruction.textContent = s.instruction;
    els.reason.textContent = s.error || s.last_reason || "";
    var running = s.state === "running";
    els.start.hidden = running;
    els.stop.hidden = !running;
    els.state.textContent = running ? "" : (endings[s.state] || "");
    if (running) startStream(); else setTimeout(stopStream, 1500);
    return running;
  }

  function poll() {
    fetch(root.dataset.statusUrl, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (s) { var running = show(s); setTimeout(poll, running ? 500 : 3000); })
      .catch(function () { els.state.textContent = "Lost contact with the app. Reload the page."; });
  }
  poll();
})();
