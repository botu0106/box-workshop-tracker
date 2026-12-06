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

  // Lamination / lacquer is offered only for colour and micro boxes
  const finishingGroup = document.getElementById("finishing-group");
  function updateFinishing() {
    const show = data.finishing_codes.includes(boxCode());
    finishingGroup.hidden = !show;
    if (!show && !form.querySelector('input[name="finishing"]:disabled')) {
      form.querySelector('input[name="finishing"][value="none"]').checked = true;
    }
  }

  // Arrival time is asked only when the material was not in stock
  const arrival = document.getElementById("material-arrival");
  function updateArrival() {
    const noStock = picked("material_in_stock") && picked("material_in_stock").value === "no";
    arrival.hidden = !noStock;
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
      const stock = picked("material_in_stock");
      const params = new URLSearchParams({
        box_code: code,
        quantity: quantity,
        finishing: (picked("finishing") || {}).value || "none",
        material: stock && stock.value === "no" ? "no" : "yes",
      });
      fetch(data.estimate_url + "?" + params.toString(), { headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (result) {
          if (!result || result.days === undefined || result.days === null) { estimateBox.hidden = true; return; }
          document.getElementById("estimate-days").textContent = "≈ " + result.days + " " + L.days;
          let note = result.status === "ok" ? L.model : L.baseline;
          if (stock && stock.value === "no") note += ". " + L.waiting;
          document.getElementById("estimate-note").textContent = note;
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
    updateFinishing();
    updateArrival();
    updateRoute();
    updateEstimate();
  }
  form.addEventListener("change", refresh);
  document.getElementById("quantity").addEventListener("input", updateEstimate);
  refresh();
})();
