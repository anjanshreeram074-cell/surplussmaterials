"use client";

import { useEffect, useState } from "react";
import CategoryIcon from "./CategoryIcon";

export const CATEGORY_HINTS = {
  tiles: ["tile", "tiles", "ceramic", "porcelain", "vitrified", "granite", "marble"],
  cement: ["cement", "mortar", "concrete", "opc", "ppc", "putty"],
  bricks: ["brick", "bricks", "aac", "block", "blocks", "paver"],
  steel: ["steel", "rebar", "tmt", "rod", "rods", "iron", "beam"],
  pipes: ["pipe", "pipes", "pvc", "cpvc", "upvc", "hdpe", "conduit"],
};

export const CATEGORY_INFO = {
  tiles: {
    label: "Tiles",
    guide: "Show stacked tile boxes, slabs, or close-up tile finish/grade.",
  },
  cement: {
    label: "Cement",
    guide: "Show sealed or opened cement bags with visible brand/grade label.",
  },
  bricks: {
    label: "Bricks",
    guide: "Show stacked clay bricks, fly-ash bricks, or AAC blocks.",
  },
  steel: {
    label: "Steel",
    guide: "Show TMT rebar bundles, rods, or structural steel lengths.",
  },
  pipes: {
    label: "Pipes",
    guide: "Show PVC/CPVC/HDPE pipe lengths, wall markings, or fittings.",
  },
  other: {
    label: "Other",
    guide: "Show clear daylight photos matching the exact material listed above.",
  },
};

export const SUSPICIOUS_FILENAME_TERMS = [
  "screenshot",
  "shutterstock",
  "istock",
  "getty",
  "alamy",
  "depositphotos",
  "freepik",
  "pinterest",
  "whatsapp",
  "stock",
];

export function checkSuspiciousSourceHint(filename) {
  const lower = (filename || "").toLowerCase();
  return SUSPICIOUS_FILENAME_TERMS.find((term) => lower.includes(term)) || null;
}

export function checkFileCategoryMismatch(filename, expectedCategory) {
  if (!expectedCategory || !CATEGORY_HINTS[expectedCategory]) return null;
  const tokens = (filename || "").toLowerCase().match(/[a-z]+/g) || [];
  if (!tokens.length) return null;
  const tokenSet = new Set(tokens);
  const expectedSet = new Set(CATEGORY_HINTS[expectedCategory]);
  for (const t of tokenSet) {
    if (expectedSet.has(t)) return null;
  }
  for (const [slug, hints] of Object.entries(CATEGORY_HINTS)) {
    if (slug !== expectedCategory && hints.some((h) => tokenSet.has(h))) {
      return CATEGORY_INFO[slug]?.label || slug;
    }
  }
  return null;
}

export default function MaterialPhotoVerifier({ category = "tiles", files = [], existingCount = 0 }) {
  const [metaList, setMetaList] = useState([]);
  const info = CATEGORY_INFO[category] || CATEGORY_INFO.other;

  useEffect(() => {
    let cancelled = false;
    if (!files || files.length === 0) {
      Promise.resolve().then(() => {
        if (!cancelled) setMetaList([]);
      });
      return () => {
        cancelled = true;
      };
    }

    Promise.all(
      files.map(
        (file) =>
          new Promise((resolve) => {
            const mismatch = checkFileCategoryMismatch(file.name, category);
            const sourceHint = checkSuspiciousSourceHint(file.name);
            const stalePhoto =
              typeof file.lastModified === "number" &&
              file.lastModified > 0 &&
              Date.now() - file.lastModified > 30 * 24 * 3600 * 1000;
            const url = URL.createObjectURL(file);
            const img = new Image();
            img.onload = () => {
              URL.revokeObjectURL(url);
              const lowRes = img.naturalWidth < 240 || img.naturalHeight < 240;
              resolve({
                name: file.name,
                sizeKb: Math.max(1, Math.round(file.size / 1024)),
                width: img.naturalWidth,
                height: img.naturalHeight,
                validDecode: img.naturalWidth > 0 && img.naturalHeight > 0,
                lowRes,
                stalePhoto,
                sourceHint,
                mismatch,
              });
            };
            img.onerror = () => {
              URL.revokeObjectURL(url);
              resolve({
                name: file.name,
                sizeKb: Math.max(1, Math.round(file.size / 1024)),
                width: 0,
                height: 0,
                validDecode: false,
                lowRes: false,
                stalePhoto,
                sourceHint,
                mismatch,
              });
            };
            img.src = url;
          })
      )
    ).then((results) => {
      if (!cancelled) setMetaList(results);
    });

    return () => {
      cancelled = true;
    };
  }, [files, category]);

  const totalCount = existingCount + files.length;
  const mismatchCount = metaList.filter((m) => Boolean(m.mismatch) || !m.validDecode).length;
  const warningCount = metaList.filter((m) => m.lowRes || Boolean(m.sourceHint) || m.stalePhoto).length;

  return (
    <div
      className="inner-block"
      style={{
        marginTop: "0.95rem",
        display: "grid",
        gap: "0.65rem",
        border: mismatchCount > 0 ? "1px solid var(--rust)" : "1px solid var(--cream-line)",
        background: mismatchCount > 0 ? "#fdf1ed" : "var(--cream)",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.75rem", flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
          <div className="cat-icon-box" style={{ background: "#fff" }}>
            <CategoryIcon category={category} />
          </div>
          <div>
            <div style={{ fontSize: "13px", fontWeight: 600 }}>
              Material Verification &bull; Target: {info.label}
            </div>
            <div className="label-muted" style={{ fontSize: "12px" }}>
              {info.guide} EXIF/GPS metadata is stripped and images are fingerprinted &amp; watermarked against third-party reuse.
            </div>
          </div>
        </div>

        {totalCount > 0 ? (
          <span className={`delta-pill ${mismatchCount > 0 ? "delta-pill--rust" : warningCount > 0 ? "delta-pill--ochre" : "delta-pill--green"}`}>
            {mismatchCount > 0
              ? `${mismatchCount} photo mismatch`
              : warningCount > 0
              ? `${warningCount} low-res / non-original warning`
              : `${totalCount} photo${totalCount === 1 ? "" : "s"} verified format`}
          </span>
        ) : (
          <span className="pill pill--soft">Awaiting {info.label} photo</span>
        )}
      </div>

      {metaList.length > 0 ? (
        <div style={{ display: "grid", gap: "0.35rem" }}>
          {metaList.map((m, i) => (
            <div
              key={`${m.name}-${i}`}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "0.5rem",
                fontSize: "12px",
                padding: "0.4rem 0.65rem",
                borderRadius: "10px",
                background: "#fff",
                border: m.mismatch || !m.validDecode ? "1px solid var(--rust)" : "1px solid var(--line)",
              }}
            >
              <span style={{ fontWeight: 500, wordBreak: "break-word" }}>
                #{i + 1} {m.name} ({m.width}&times;{m.height} px, {m.sizeKb} KB)
              </span>
              {m.mismatch ? (
                <span style={{ color: "var(--rust)", fontWeight: 600 }}>
                  Looks like {m.mismatch} (not {info.label})
                </span>
              ) : !m.validDecode ? (
                <span style={{ color: "var(--rust)", fontWeight: 600 }}>Unreadable image</span>
              ) : m.sourceHint ? (
                <span style={{ color: "var(--ochre)", fontWeight: 600 }}>
                  Filename suggests &ldquo;{m.sourceHint}&rdquo; &mdash; use original site photos
                </span>
              ) : m.lowRes ? (
                <span style={{ color: "var(--ochre)", fontWeight: 600 }}>
                  Low resolution ({m.width}&times;{m.height}) &mdash; shoot closer in daylight
                </span>
              ) : m.stalePhoto ? (
                <span style={{ color: "var(--ochre)", fontWeight: 600 }}>
                  File older than 30 days &mdash; capture a fresh current photo
                </span>
              ) : (
                <span style={{ color: "var(--green)", fontWeight: 600 }}>Verified for {info.label}</span>
              )}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
