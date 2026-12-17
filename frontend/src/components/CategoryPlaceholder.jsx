import CategoryIcon from "./CategoryIcon";

export default function CategoryPlaceholder({ category = "other", compact = false, showLabel = true }) {
  return (
    <div
      className={`category-placeholder category-placeholder--${category}${
        compact ? " category-placeholder--compact" : ""
      }`}
    >
      <CategoryIcon category={category} />
      {showLabel && <span className="category-placeholder-label">No photo yet</span>}
    </div>
  );
}
