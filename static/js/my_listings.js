(function () {
  "use strict";

  const modal = document.getElementById("delete-modal");
  const form = document.getElementById("delete-modal-form");
  const desc = document.getElementById("delete-modal-desc");
  const cancelBtn = document.getElementById("delete-modal-cancel");
  if (!modal || !form) return;

  function closeModal() {
    modal.hidden = true;
  }

  document.querySelectorAll(".js-open-delete-modal").forEach((btn) => {
    btn.addEventListener("click", () => {
      form.action = btn.dataset.deleteUrl;
      desc.textContent = `Delete "${btn.dataset.materialName}" permanently? This cannot be undone.`;
      modal.hidden = false;
      cancelBtn.focus();
    });
  });

  cancelBtn.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modal.hidden) closeModal();
  });
})();
