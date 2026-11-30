"""
Customer Segmentation & RFM Analysis Engine
Processes retail transaction logs, validates data integrity, computes Recency,
Frequency, Monetary (RFM) metrics, calculates quantile-based scores (1-5),
and assigns actionable behavioral segments and value tiers.
"""

import argparse
from pathlib import Path
import pandas as pd

REQUIRED_COLUMNS = (
    "InvoiceNo",
    "Quantity",
    "InvoiceDate",
    "UnitPrice",
    "CustomerID",
    "Country",
)


def assign_segment(r: int, f: int, m: int) -> str:
    """Map R, F, M quantile scores (1-5) to a behavioral customer segment."""
    if r >= 4 and f >= 4 and m >= 4:
        return "Champions"
    if r >= 3 and f >= 3:
        return "Loyal"
    if r >= 4 and f <= 2:
        return "New Customers" if m <= 2 else "Potential"
    if r == 3 and f <= 2:
        return "Need Attention"
    if r == 2 and f >= 3:
        return "At Risk"
    if r <= 2 and f <= 2:
        return "About to Sleep" if r == 2 else "At Risk"
    return "At Risk"


def assign_tier(segment: str) -> str:
    """Map behavioral segment name to a commercial value tier."""
    if segment in ("Champions", "Loyal"):
        return "High Value"
    if segment in ("Potential", "Need Attention", "New Customers"):
        return "Medium Value"
    return "Low Value/At Risk"


def validate_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Validate schema, parse dates (DD-MM-YYYY), and filter valid positive sales."""
    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required transaction columns: {', '.join(missing)}")

    cleaned = df.copy()
    cleaned["CustomerID"] = pd.to_numeric(cleaned["CustomerID"], errors="coerce")
    cleaned = cleaned.dropna(subset=["CustomerID"]).copy()
    cleaned["CustomerID"] = cleaned["CustomerID"].astype(int)

    cleaned["InvoiceDate"] = pd.to_datetime(
        cleaned["InvoiceDate"], dayfirst=True, errors="coerce"
    )
    cleaned = cleaned.dropna(subset=["InvoiceDate"]).copy()

    cleaned["Quantity"] = pd.to_numeric(cleaned["Quantity"], errors="coerce")
    cleaned["UnitPrice"] = pd.to_numeric(cleaned["UnitPrice"], errors="coerce")
    cleaned = cleaned.dropna(subset=["Quantity", "UnitPrice"]).copy()

    if "TotalPrice" not in cleaned.columns:
        cleaned["TotalPrice"] = cleaned["Quantity"] * cleaned["UnitPrice"]
    else:
        cleaned["TotalPrice"] = pd.to_numeric(cleaned["TotalPrice"], errors="coerce")

    valid_df = cleaned[
        (cleaned["Quantity"] > 0)
        & (cleaned["UnitPrice"] > 0)
        & (cleaned["TotalPrice"] > 0)
    ].copy()

    if valid_df.empty:
        raise ValueError("No valid positive transactions remain after filtering.")
    return valid_df


def _score_quantile(series: pd.Series, descending: bool = False) -> pd.Series:
    """Compute 1-5 quantile scores deterministically, handling small cohorts."""
    n_unique = len(series)
    if n_unique == 1:
        return pd.Series([5 if descending else 3], index=series.index, dtype=int)
    n_bins = min(5, n_unique)
    labels = list(range(n_bins, 0, -1)) if descending else list(range(1, n_bins + 1))
    ranked = series.rank(method="first", ascending=True)
    return pd.qcut(ranked, q=n_bins, labels=labels).astype(int)


def compute_rfm_analysis(transactions_csv=None, output_dir=None):
    """Run the full RFM segmentation pipeline and export segment + summary CSVs."""
    base_dir = Path(__file__).resolve().parent.parent
    transactions_path = Path(transactions_csv) if transactions_csv else base_dir / "cleaned_transactions.csv"
    out_path = Path(output_dir) if output_dir else base_dir
    out_path.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("CUSTOMER SEGMENTATION & RFM ANALYTICS ENGINE")
    print("=" * 70)
    print(f"Transactions source: {transactions_path}")

    if not transactions_path.is_file():
        raise FileNotFoundError(
            f"Transactions file not found at: {transactions_path}\n"
            "Please ensure 'cleaned_transactions.csv' is present in the project directory."
        )

    print("\nStep 1: Ingesting transaction records...")
    df = pd.read_csv(transactions_path)
    print(f"  Loaded {df.shape[0]:,} transaction rows across {df.shape[1]} columns.")

    print("\nStep 2: Validating transactions and handling data hygiene...")
    valid_df = validate_transactions(df)
    print(f"  Valid analytical transactions: {valid_df.shape[0]:,} records.")
    print(f"  Unique customers: {valid_df['CustomerID'].nunique():,}")

    print("\nStep 3: Calculating customer-level RFM metrics...")
    snapshot_date = valid_df["InvoiceDate"].max() + pd.Timedelta(days=1)
    print(f"  Analysis Snapshot Date: {snapshot_date.strftime('%Y-%m-%d %H:%M:%S')}")

    rfm = valid_df.groupby("CustomerID").agg(
        Recency=("InvoiceDate", lambda x: (snapshot_date - x.max()).days),
        Last_Purchase_Date=("InvoiceDate", "max"),
        Customer_Tenure_Days=("InvoiceDate", lambda x: (snapshot_date - x.min()).days),
        Frequency=("InvoiceNo", "nunique"),
        Monetary=("TotalPrice", "sum"),
        Country=("Country", "first"),
    ).reset_index()
    rfm["Monetary"] = rfm["Monetary"].round(2)

    print(f"  Aggregated RFM table shape: {rfm.shape}")

    print("\nStep 4: Computing transparent quantile scores (1 to 5)...")
    rfm["Recency_Score"] = _score_quantile(rfm["Recency"], descending=True)
    rfm["Frequency_Score"] = _score_quantile(rfm["Frequency"], descending=False)
    rfm["Monetary_Score"] = _score_quantile(rfm["Monetary"], descending=False)

    rfm["RFM_Score"] = (
        rfm["Recency_Score"].astype(str)
        + rfm["Frequency_Score"].astype(str)
        + rfm["Monetary_Score"].astype(str)
    ).astype(int)

    print("Step 5: Assigning behavioral segments based on RFM profile...")
    rfm["Segment"] = rfm.apply(
        lambda row: assign_segment(
            int(row["Recency_Score"]),
            int(row["Frequency_Score"]),
            int(row["Monetary_Score"]),
        ),
        axis=1,
    )
    rfm["Segment_Tier"] = rfm["Segment"].apply(assign_tier)

    cols_order = [
        "CustomerID", "Recency", "Frequency", "Monetary", "Country",
        "Last_Purchase_Date", "Customer_Tenure_Days",
        "Recency_Score", "Frequency_Score", "Monetary_Score",
        "RFM_Score", "Segment", "Segment_Tier",
    ]
    rfm = rfm[cols_order]

    summary = rfm.groupby("Segment").agg(
        Customer_Count=("CustomerID", "count"),
        Avg_Recency_Days=("Recency", "mean"),
        Avg_Frequency=("Frequency", "mean"),
        Avg_Monetary=("Monetary", "mean"),
        Total_Revenue=("Monetary", "sum"),
    ).round(2).reset_index()

    total_customers = max(len(rfm), 1)
    total_revenue = rfm["Monetary"].sum() or 1.0
    summary["Customer_Share_%"] = (summary["Customer_Count"] * 100.0 / total_customers).round(2)
    summary["Revenue_Share_%"] = (summary["Total_Revenue"] * 100.0 / total_revenue).round(2)
    summary = summary.sort_values(by="Total_Revenue", ascending=False)

    print("\nSegment Performance Summary:")
    print(summary.to_string(index=False))

    output_csv = out_path / "customer_segments_generated.csv"
    rfm.to_csv(output_csv, index=False)
    print(f"\n[SUCCESS] Generated customer segments saved: {output_csv.name}")

    summary_csv = out_path / "segment_summary_statistics.csv"
    summary.to_csv(summary_csv, index=False)
    print(f"[SUCCESS] Segment summary table saved: {summary_csv.name}")

    return rfm, summary


def main():
    parser = argparse.ArgumentParser(description="Compute customer RFM scores and behavioral segments")
    parser.add_argument("--input", dest="transactions_csv", help="Path to cleaned transactions CSV")
    parser.add_argument("--output-dir", dest="output_dir", help="Directory for generated CSV outputs")
    args = parser.parse_args()
    compute_rfm_analysis(transactions_csv=args.transactions_csv, output_dir=args.output_dir)


if __name__ == "__main__":
    main()
