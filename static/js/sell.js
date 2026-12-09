(function () {
  "use strict";

  const form = document.getElementById("sell-form");
  if (!form) return;

  const dropzone = document.getElementById("image-dropzone");
  const fileInput = document.getElementById("id_images");
  const newThumbGrid = document.getElementById("new-thumb-grid");
  const existingGrid = document.getElementById("existing-thumb-grid");
  const imgErrorEl = document.getElementById("image-client-error");
  const submitBtn = document.getElementById("sell-submit-btn");

  const MAX_FILES = 5;
  const MAX_BYTES = 5 * 1024 * 1024;
  const ALLOWED_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
  let selectedFiles = [];

  function existingCount() {
    return existingGrid ? existingGrid.querySelectorAll(".thumb-item").length : 0;
  }

  function showImageError(msg) {
    if (!imgErrorEl) return;
    imgErrorEl.textContent = msg || "";
    imgErrorEl.hidden = !msg;
  }

  function syncFileInput() {
    const dt = new DataTransfer();
    selectedFiles.forEach((f) => dt.items.add(f));
    fileInput.files = dt.files;
  }

  function renderNewThumbs() {
    newThumbGrid.innerHTML = "";
    const hasExisting = existingCount() > 0;

    selectedFiles.forEach((file, index) => {
      const card = document.createElement("div");
      card.className = "thumb-item";

      const img = document.createElement("img");
      img.alt = file.name;
      const reader = new FileReader();
      reader.onload = (e) => {
        img.src = e.target.result;
      };
      reader.readAsDataURL(file);
      card.appendChild(img);

      if (!hasExisting && index === 0) {
        const badge = document.createElement("span");
        badge.className = "thumb-badge";
        badge.textContent = "Main";
        card.appendChild(badge);
      }

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "thumb-remove";
      removeBtn.setAttribute("aria-label", `Remove ${file.name}`);
      removeBtn.innerHTML = "&times;";
      removeBtn.addEventListener("click", () => {
        selectedFiles.splice(index, 1);
        syncFileInput();
        renderNewThumbs();
        showImageError("");
      });
      card.appendChild(removeBtn);
      newThumbGrid.appendChild(card);
    });
  }

  function addFiles(fileList) {
    showImageError("");
    const incoming = Array.from(fileList || []);
    for (const file of incoming) {
      if (!ALLOWED_TYPES.has(file.type)) {
        showImageError(`"${file.name}" must be JPG, PNG, or WEBP.`);
        continue;
      }
      if (file.size > MAX_BYTES) {
        showImageError(`"${file.name}" exceeds the 5 MB limit.`);
        continue;
      }
      if (existingCount() + selectedFiles.length >= MAX_FILES) {
        showImageError(`Maximum ${MAX_FILES} photos allowed per listing.`);
        break;
      }
      selectedFiles.push(file);
    }
    syncFileInput();
    renderNewThumbs();
  }

  if (existingGrid) {
    existingGrid.addEventListener("click", (e) => {
      const btn = e.target.closest(".thumb-remove");
      if (!btn) return;
      const item = btn.closest(".thumb-item");
      if (item) item.remove();
      renderNewThumbs();
    });
  }

  if (dropzone && fileInput) {
    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
      addFiles(e.dataTransfer.files);
    });
    fileInput.addEventListener("change", () => {
      addFiles(fileInput.files);
    });
  }

  if (window.BuildBackMaps) {
    window.BuildBackMaps.initSellMap({
      mapEl: document.getElementById("sell-map"),
      addressInput: document.getElementById("id_address"),
      latInput: document.getElementById("id_lat"),
      lngInput: document.getElementById("id_lng"),
      latDisplay: document.getElementById("sell-lat-display"),
      lngDisplay: document.getElementById("sell-lng-display"),
      gpsBtn: document.getElementById("sell-gps-btn"),
    });
  }

  function setFieldError(key, msg) {
    const el = form.querySelector(`[data-client-error="${key}"]`);
    if (!el) return;
    el.textContent = msg || "";
    el.hidden = !msg;
  }

  form.addEventListener("submit", (e) => {
    let valid = true;
    const nameEl = document.getElementById("id_name");
    const qtyEl = document.getElementById("id_quantity");
    const origEl = document.getElementById("id_original_price");
    const sellEl = document.getElementById("id_selling_price");
    const latEl = document.getElementById("id_lat");
    const lngEl = document.getElementById("id_lng");

    setFieldError("name", "");
    setFieldError("quantity", "");
    setFieldError("original_price", "");
    setFieldError("selling_price", "");
    setFieldError("location", "");
    showImageError("");

    if (!nameEl.value.trim() || nameEl.value.trim().length < 3) {
      setFieldError("name", "Enter a material name (at least 3 characters).");
      valid = false;
    }
    if (!(parseFloat(qtyEl.value) > 0)) {
      setFieldError("quantity", "Quantity must be greater than zero.");
      valid = false;
    }
    const origVal = parseFloat(origEl.value);
    const sellVal = parseFloat(sellEl.value);
    if (!(origVal > 0)) {
      setFieldError("original_price", "Original price must be greater than zero.");
      valid = false;
    }
    if (!(sellVal > 0)) {
      setFieldError("selling_price", "Selling price must be greater than zero.");
      valid = false;
    } else if (origVal > 0 && sellVal > origVal) {
      setFieldError("selling_price", "Selling price should not exceed original price.");
      valid = false;
    }
    if (existingCount() + selectedFiles.length < 1) {
      showImageError("Please attach at least 1 photo.");
      valid = false;
    }
    if (!latEl.value || !lngEl.value) {
      setFieldError("location", "Please set a valid pickup location.");
      valid = false;
    }

    if (!valid) {
      e.preventDefault();
      return;
    }

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Uploading & Saving...";
    }
  });
})();
