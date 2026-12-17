import Link from "next/link";
import CategoryPlaceholder from "./CategoryPlaceholder";

export default function ListingCard({ item, currency = "₹", showDistance = true, onCalculate = null }) {
  const condClass = `cond-chip cond-chip--${(item.condition || "Unused").toLowerCase()}`;
  const phoneClean = (item.seller?.phone || "").replace(/\s+/g, "");
  const waDigits = item.seller?.whatsapp_digits || "";

  return (
    <article className="listing-card">
      <Link href={`/materials/${item.id}`} className="listing-thumb-link">
        <div className="media-4-3">
          {item.display_image_url ? (
            <img src={item.display_image_url} alt={item.name} loading="lazy" />
          ) : (
            <CategoryPlaceholder category={item.category} />
          )}
        </div>

        <span className={`${condClass} badge-top-left`}>{item.condition}</span>

        {showDistance && item.distance_km !== null && item.distance_km !== undefined && (
          <span className="pill badge-bottom-left">
            <span className="pill-dot" aria-hidden="true" />
            {Number(item.distance_km).toFixed(1)} km away
          </span>
        )}
      </Link>

      <div className="listing-body">
        <p className="eyebrow" style={{ marginBottom: 0 }}>
          {item.category_display}
        </p>
        <h2 className="listing-title">
          <Link href={`/materials/${item.id}`}>{item.name}</Link>
        </h2>

        <div className="listing-price-row">
          <span className="listing-price">
            {currency}
            {Math.round(item.selling_price).toLocaleString("en-IN")}
          </span>
          <span className="listing-strike">
            {currency}
            {Math.round(item.original_price).toLocaleString("en-IN")}
          </span>
          <span className="delta-pill delta-pill--green">{item.savings_percent}% off</span>
        </div>

        <p className="label-muted" style={{ margin: 0 }}>
          {item.sold_quantity > 0 && item.status === "available"
            ? `${item.remaining_quantity} / ${item.initial_quantity} ${item.unit} left`
            : `${item.quantity} ${item.unit}`}
          {item.location?.address ? ` • ${item.location.address.slice(0, 36)}` : ""}
        </p>

        <div className="listing-actions">
          <div className="contact-icon-group">
            {phoneClean && (
              <a
                href={`tel:${phoneClean}`}
                className="icon-btn icon-btn--sm"
                title={`Call ${item.seller.name}`}
                aria-label={`Call ${item.seller.name}`}
              >
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                  <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z" />
                </svg>
              </a>
            )}
            {waDigits && (
              <a
                href={`https://wa.me/${waDigits}?text=${encodeURIComponent(`Hi, I am interested in ${item.name} listed on BuildBack.`)}`}
                target="_blank"
                rel="noopener noreferrer"
                className="icon-btn icon-btn--sm"
                title={`WhatsApp ${item.seller.name}`}
                aria-label={`WhatsApp ${item.seller.name}`}
              >
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                  <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
                </svg>
              </a>
            )}
          </div>

          <div style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
            {onCalculate ? (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => onCalculate(item)}
              >
                Calculate
              </button>
            ) : null}
            <Link href={`/materials/${item.id}`} className="btn btn-secondary btn-sm">
              Inspect &rarr;
            </Link>
          </div>
        </div>
      </div>
    </article>
  );
}
