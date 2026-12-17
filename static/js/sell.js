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

  const nameEl = document.getElementById("id_name");
  const categoryEl = document.getElementById("id_category");
  const conditionEl = document.getElementById("id_condition");
  const qtyEl = document.getElementById("id_quantity");
  const unitEl = document.getElementById("id_unit");
  const origEl = document.getElementById("id_original_price");
  const sellEl = document.getElementById("id_selling_price");
  const confirmEl = document.getElementById("id_confirm_actual_photos");

  const previewMedia = document.getElementById("preview-media");
  const previewTitle = document.getElementById("preview-title");
  const previewCategory = document.getElementById("preview-category");
  const previewCondition = document.getElementById("preview-condition");
  const previewSelling = document.getElementById("preview-selling");
  const previewOriginal = document.getElementById("preview-original");
  const previewSavings = document.getElementById("preview-savings");
  const previewQty = document.getElementById("preview-qty");

  const currency = window.BuildBack ? window.BuildBack.getCurrency() : "₹";

  const MAX_FILES = 5;
  const MAX_BYTES = 5 * 1024 * 1024;
  const ALLOWED_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
  const CATEGORY_HINTS = {
    tiles: ["tile", "tiles", "ceramic", "porcelain", "vitrified", "granite", "marble"],
    cement: ["cement", "mortar", "concrete", "opc", "ppc", "putty"],
    bricks: ["brick", "bricks", "aac", "block", "blocks", "paver"],
    steel: ["steel", "rebar", "tmt", "rod", "rods", "iron", "beam"],
    pipes: ["pipe", "pipes", "pvc", "cpvc", "upvc", "hdpe", "conduit"],
  };
  let selectedFiles = [];
  let firstNewPreviewDataUrl = "";

  function findFilenameMismatch(fileName, catSlug) {
    const expected = CATEGORY_HINTS[catSlug];
    if (!expected) return null;
    const tokens = (fileName || "").toLowerCase().match(/[a-z]+/g) || [];
    if (tokens.some((t) => expected.includes(t))) return null;
    for (const [slug, hints] of Object.entries(CATEGORY_HINTS)) {
      if (slug !== catSlug && tokens.some((t) => hints.includes(t))) return slug;
    }
    return null;
  }

  function refreshVerifier() {
    const box = document.getElementById("sell-photo-verifier");
    const itemsEl = document.getElementById("verifier-items");
    const titleEl = document.getElementById("verifier-title");
    if (!box || !itemsEl || !titleEl) return;
    const catSlug = (categoryEl && categoryEl.value) || "tiles";
    const opt = categoryEl && categoryEl.options[categoryEl.selectedIndex];
    const catLabel = opt ? opt.text : catSlug;
    titleEl.textContent = `Material Photo Verification • Target: ${catLabel}`;
    itemsEl.innerHTML = "";
    selectedFiles.forEach((f, i) => {
      const row = document.createElement("div");
      const mismatch = findFilenameMismatch(f.name, catSlug);
      row.style.cssText = "display:flex;justify-content:space-between;font-size:12px;padding:0.35rem 0.6rem;background:#fff;border-radius:8px;border:1px solid var(--line);";
      const left = document.createElement("span");
      left.textContent = `#${i + 1} ${f.name} (${Math.max(1, Math.round(f.size / 1024))} KB)`;
      const right = document.createElement("strong");
      right.style.color = mismatch ? "var(--rust)" : "var(--green)";
      right.textContent = mismatch ? `Mismatch: looks like ${mismatch} (not ${catLabel})` : `Verified for ${catLabel}`;
      row.appendChild(left);
      row.appendChild(right);
      itemsEl.appendChild(row);
    });
  }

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

  function updatePreviewCard() {
    if (!previewMedia) return;

    if (previewTitle && nameEl) {
      previewTitle.textContent = nameEl.value.trim() || "Your material listing title";
    }
    if (previewCategory && categoryEl) {
      const opt = categoryEl.options[categoryEl.selectedIndex];
      previewCategory.textContent = opt ? opt.text : "Materials";
    }
    if (previewCondition && conditionEl) {
      const cond = conditionEl.value || "Unused";
      previewCondition.textContent = cond;
      previewCondition.className = `cond-chip cond-chip--${cond.toLowerCase()} badge-top-left`;
    }

    const origVal = parseFloat(origEl && origEl.value) || 0;
    const sellVal = parseFloat(sellEl && sellEl.value) || 0;
    if (previewSelling) previewSelling.textContent = `${currency}${Math.round(sellVal).toLocaleString("en-IN")}`;
    if (previewOriginal) previewOriginal.textContent = `${currency}${Math.round(origVal).toLocaleString("en-IN")}`;
    if (previewSavings) {
      const pct = origVal > 0 && sellVal <= origVal ? Math.round(((origVal - sellVal) / origVal) * 100) : 0;
      previewSavings.textContent = `${pct}% off`;
    }
    if (previewQty) {
      const q = qtyEl && qtyEl.value ? qtyEl.value : "0";
      const u = unitEl && unitEl.value.trim() ? unitEl.value.trim() : "units";
      previewQty.textContent = `${q} ${u}`;
    }

    const existingFirstImg = existingGrid ? existingGrid.querySelector(".thumb-item img") : null;
    const coverSrc = existingFirstImg ? existingFirstImg.src : firstNewPreviewDataUrl;

    if (coverSrc) {
      previewMedia.textContent = "";
      const img = document.createElement("img");
      img.src = coverSrc;
      img.alt = (nameEl && nameEl.value.trim()) || "Listing preview";
      previewMedia.appendChild(img);
    } else {
      const catSlug = (categoryEl && categoryEl.value) || "other";
      previewMedia.textContent = "";
      const holder = document.createElement("div");
      holder.className = `category-placeholder category-placeholder--${catSlug}`;
      const label = document.createElement("span");
      label.className = "category-placeholder-label";
      label.textContent = "No photo yet";
      holder.appendChild(label);
      previewMedia.appendChild(holder);
    }
  }

  function renderNewThumbs() {
    newThumbGrid.innerHTML = "";
    const hasExisting = existingCount() > 0;
    if (selectedFiles.length === 0) {
      firstNewPreviewDataUrl = "";
      updatePreviewCard();
    }

    selectedFiles.forEach((file, index) => {
      const card = document.createElement("div");
      card.className = "thumb-item";

      const img = document.createElement("img");
      img.alt = file.name;
      const reader = new FileReader();
      reader.onload = (e) => {
        img.src = e.target.result;
        if (index === 0) {
          firstNewPreviewDataUrl = e.target.result;
          updatePreviewCard();
        }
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
      removeBtn.textContent = "×";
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
        showImageError(`"${file.name}" must be JPG, PNG, or WebP.`);
        continue;
      }
      if (file.size > MAX_BYTES) {
        showImageError(`"${file.name}" exceeds the 5 MB limit.`);
        continue;
      }
      const mismatch = findFilenameMismatch(file.name, (categoryEl && categoryEl.value) || "");
      if (mismatch) {
        showImageError(`"${file.name}" looks named for ${mismatch}, not the selected category.`);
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
    refreshVerifier();
  }

  if (existingGrid) {
    existingGrid.addEventListener("click", (e) => {
      const btn = e.target.closest(".thumb-remove");
      if (!btn) return;
      const item = btn.closest(".thumb-item");
      if (item) item.remove();
      renderNewThumbs();
      updatePreviewCard();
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

  [nameEl, categoryEl, conditionEl, qtyEl, unitEl, origEl, sellEl].forEach((el) => {
    if (el) el.addEventListener("input", () => { updatePreviewCard(); refreshVerifier(); });
    if (el) el.addEventListener("change", () => { updatePreviewCard(); refreshVerifier(); });
  });
  updatePreviewCard();
  refreshVerifier();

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
    const latEl = document.getElementById("id_lat");
    const lngEl = document.getElementById("id_lng");

    setFieldError("name", "");
    setFieldError("quantity", "");
    setFieldError("original_price", "");
    setFieldError("selling_price", "");
    setFieldError("location", "");
    setFieldError("confirm_actual_photos", "");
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
    if (confirmEl && !confirmEl.checked) {
      setFieldError("confirm_actual_photos", "Please confirm that these photos show the actual material you are selling.");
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
