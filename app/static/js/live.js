// Live session page: preview stream plus a status poll every 2 seconds.
(function () {
  var root = document.getElementById("live");
  if (!root) return;
  var img = document.getElementById("preview"), empty = document.getElementById("preview-empty");
  var banner = document.getElementById("camera-banner");
  var streaming = false;

  function fmt(seconds) {
    var m = Math.floor(seconds / 60), s = seconds % 60;
    return m + ":" + (s < 10 ? "0" : "") + s;
  }
  function cell(text, cls) {
    var td = document.createElement("td");
    if (cls) td.className = cls;
    td.textContent = text;
    return td;
  }
  function show(d) {
    var ok = d.engine === "running" && d.camera_ok !== false;
    banner.hidden = ok && !d.camera_message;
    banner.textContent = d.camera_message || "";
    if (d.engine === "running" && !streaming) {
      streaming = true; img.src = root.dataset.streamUrl + "?t=" + Date.now(); img.hidden = false; empty.hidden = true;
    } else if (d.engine !== "running") {
      streaming = false; img.removeAttribute("src"); img.hidden = true; empty.hidden = false;
      empty.textContent = "Camera off.";
    }
    var text = "Camera off";
    if (d.engine === "running") {
      if (d.state === "done") text = "Scheduled end reached. Click End session.";
      else if (d.round_open) text = "Round " + d.round_no + " in progress";
      else if (d.seconds_to_next !== null && d.seconds_to_next !== undefined) text = "Next check in " + fmt(d.seconds_to_next);
      else text = "No more rounds before the scheduled end";
    }
    document.getElementById("round-text").textContent = text;
    document.getElementById("checked-in").textContent = d.checked_in;
    document.getElementById("total").textContent = d.total;
    var notes = document.getElementById("notes");
    notes.textContent = "";
    (d.notes || []).forEach(function (n) { var li = document.createElement("li"); li.textContent = n; notes.appendChild(li); });
    var body = document.getElementById("live-rows");
    body.textContent = "";
    d.students.forEach(function (s) {
      var tr = document.createElement("tr");
      var name = cell(s.name);
      if (s.late_minutes) {
        var chip = document.createElement("span");
        chip.className = "chip chip-late"; chip.textContent = "Late " + s.late_minutes + " min";
        name.appendChild(document.createTextNode(" ")); name.appendChild(chip);
      }
      tr.appendChild(name);
      tr.appendChild(cell(s.arrived || "Not yet seen", s.arrived ? "" : "muted"));
      tr.appendChild(cell(s.last_seen || "", "muted"));
      body.appendChild(tr);
    });
  }
  function poll() {
    fetch(root.dataset.liveUrl, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { show(d); setTimeout(poll, 2000); })
      .catch(function () { banner.hidden = false; banner.textContent = "Lost contact with the app. Reload the page."; setTimeout(poll, 5000); });
  }
  poll();
})();
