// Booking page: load free time slots for the chosen service + date.
(function () {
  const service = document.getElementById("service");
  const dateInput = document.getElementById("date");
  const slotsBox = document.getElementById("slots");
  const slotInput = document.getElementById("slot");
  const submit = document.getElementById("submit");

  const today = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  dateInput.min = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`;
  if (!dateInput.value) dateInput.value = dateInput.min;

  function setMessage(text) {
    slotsBox.innerHTML = "";
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = text;
    slotsBox.appendChild(p);
  }

  function updateSubmit() {
    submit.disabled = !slotInput.value;
  }

  async function loadSlots() {
    slotInput.value = "";
    updateSubmit();
    if (!service.value || !dateInput.value) {
      setMessage("Choose a service and a date to see free times.");
      return;
    }
    setMessage("Checking availability…");
    try {
      const res = await fetch(`/api/slots?service_id=${service.value}&date=${dateInput.value}`);
      const data = await res.json();
      if (!res.ok) return setMessage(data.error || "Could not load times.");
      if (data.closed) return setMessage("We're closed on this day. Please pick another date.");
      if (!data.slots.length) return setMessage("Fully booked on this day. Please try another date.");
      slotsBox.innerHTML = "";
      data.slots.forEach((t) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "slot";
        b.textContent = t;
        b.addEventListener("click", () => {
          slotsBox.querySelectorAll(".slot").forEach((x) => x.classList.remove("selected"));
          b.classList.add("selected");
          slotInput.value = t;
          updateSubmit();
        });
        slotsBox.appendChild(b);
      });
    } catch (e) {
      setMessage("Network problem. Please try again.");
    }
  }

  service.addEventListener("change", loadSlots);
  dateInput.addEventListener("change", loadSlots);
  loadSlots();
})();
