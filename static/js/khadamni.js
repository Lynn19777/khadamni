// Khadamni — small progressive enhancements. Every page works without this file.
document.addEventListener("DOMContentLoaded", () => {
  // Listing gallery: click a thumbnail to show it big
  document.querySelectorAll("[data-gallery]").forEach((g) => {
    const main = g.querySelector("[data-main]");
    g.querySelectorAll(".thumb").forEach((t) => t.addEventListener("click", () => {
      if (main) main.src = t.dataset.src;
      g.querySelectorAll(".thumb").forEach((x) => x.classList.toggle("on", x === t));
    }));
  });

  // Preview of the pictures chosen in a file input
  document.querySelectorAll("input[type=file][multiple]").forEach((input) => {
    const box = input.closest(".drop, .field")?.querySelector("[data-preview]");
    if (!box) return;
    input.addEventListener("change", () => {
      box.innerHTML = "";
      [...input.files].slice(0, 10).forEach((f) => {
        const d = document.createElement("div");
        d.className = "p";
        const img = document.createElement("img");
        img.src = URL.createObjectURL(f);
        d.appendChild(img);
        box.appendChild(d);
      });
    });
  });

  // Sign-up: the trades block only matters for handymen
  const part = document.getElementById("handyman-part");
  if (part) {
    const radios = document.querySelectorAll("input[name=role]");
    const sync = () => {
      const h = document.querySelector("input[name=role]:checked")?.value === "handyman";
      part.style.display = h ? "" : "none";
    };
    radios.forEach((r) => r.addEventListener("change", sync));
    sync();
  }

  // Ask before destructive actions
  document.querySelectorAll("form[data-confirm]").forEach((f) => f.addEventListener("submit", (e) => {
    if (!window.confirm(f.dataset.confirm)) e.preventDefault();
  }));

  // Chat: Enter sends, Shift+Enter makes a new line
  const ta = document.querySelector(".chat-form textarea");
  if (ta) ta.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ta.form.requestSubmit(); }
  });
});
