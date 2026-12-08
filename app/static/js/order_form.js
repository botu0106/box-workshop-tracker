// Order form: shows the stages the order will go through and an estimated lead time
// while the form is filled in. The server checks everything again when it is saved.
(function () {
  "use strict";
  const data = JSON.parse(document.getElementById("form-data").textContent);
  const form = document.getElementById("order-form");
  const preview = document.getElementById("route-preview");
  const estimateBox = document.getElementById("estimate");
  const L = data.labels;

  function picked(name) {
    const input = form.querySelector('input[name="' + name + '"]:checked');
    return input ? input : null;
  }
  function boxCode() {
    const input = picked("box_type_id");
    return input ? input.dataset.code : null;
  }

  // Lamination / lacquer is asked only for colour and micro boxes,
  // the gluing question only for box types whose route has hand gluing
  const finishingGroup = document.getElementById("finishing-group");
  const glueGroup = document.getElementById("glue-group");
  function resetTo(name, value) {
    const input = form.querySelector('input[name="' + name + '"][value="' + value + '"]');
    if (input && !input.disabled) input.checked = true;
  }
  function updateQuestions() {
    const code = boxCode();
    const finishing = data.finishing_codes.includes(code);
    const glue = data.glue_codes.includes(code);
    finishingGroup.hidden = !finishing;
    glueGroup.hidden = !glue;
    const paperGroup = document.getElementById("paper-group");  // only when editing
    if (paperGroup) paperGroup.hidden = !data.paper_codes.includes(code);
    if (!finishing) resetTo("finishing", "none");
    if (!glue) resetTo("glued", "yes");
  }

  function updateRoute() {
    const code = boxCode();
    preview.innerHTML = "";
    if (!code || !data.routes[code]) {
      const li = document.createElement("li");
      li.className = "off";
      li.style.textDecoration = "none";
      li.textContent = L.pick;
      preview.appendChild(li);
      return;
    }
    const finishing = (picked("finishing") || {}).value || "none";
    const glued = ((picked("glued") || {}).value || "yes") === "yes";
    data.routes[code].forEach(function (stage) {
      const li = document.createElement("li");
      li.textContent = stage.name;
      let why = null;
      if (stage.code === "LAMINATE" || stage.code === "LACQUER") {
        const chosen = (stage.code === "LAMINATE" && finishing === "laminate") ||
                       (stage.code === "LACQUER" && finishing === "lacquer");
        li.className = chosen ? "opt" : "off";
        why = chosen ? L.finishing : L.off;
      } else if (stage.code === "GLUING") {
        li.className = glued ? "opt" : "off";
        why = glued ? L.glued : L.unglued;
      }
      if (why) {
        const tag = document.createElement("span");
        tag.className = "why";
        tag.textContent = why;
        li.appendChild(tag);
      }
      preview.appendChild(li);
    });
  }

  let timer = null;
  function updateEstimate() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      const code = boxCode();
      const quantity = document.getElementById("quantity").value.trim();
      if (!code || !/^\d+$/.test(quantity)) { estimateBox.hidden = true; return; }
      const params = new URLSearchParams({
        box_code: code,
        quantity: quantity,
        finishing: (picked("finishing") || {}).value || "none",
      });
      fetch(data.estimate_url + "?" + params.toString(), { headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (result) {
          if (!result || result.days === undefined || result.days === null) { estimateBox.hidden = true; return; }
          document.getElementById("estimate-days").textContent = "≈ " + result.days + " " + L.days;
          document.getElementById("estimate-note").textContent = result.status === "ok" ? L.model : L.baseline;
          estimateBox.hidden = false;
        })
        .catch(function () { estimateBox.hidden = true; });
    }, 400);
  }

  // Promised-date buttons count from the day the order was received (or today)
  document.querySelectorAll(".promise-preset").forEach(function (button) {
    button.addEventListener("click", function () {
      const received = document.getElementById("received_at").value;
      const day = received ? new Date(received.slice(0, 10) + "T12:00") : new Date();
      day.setDate(day.getDate() + Number(button.dataset.days));
      const pad = function (n) { return String(n).padStart(2, "0"); };
      document.getElementById("promised_date").value =
        day.getFullYear() + "-" + pad(day.getMonth() + 1) + "-" + pad(day.getDate());
    });
  });

  function refresh() {
    updateQuestions();
    updateRoute();
    updateEstimate();
  }
  form.addEventListener("change", refresh);
  form.addEventListener("input", function (event) {
    if (event.target.type === "radio") refresh();
  });
  document.getElementById("quantity").addEventListener("input", updateEstimate);
  refresh();
})();
