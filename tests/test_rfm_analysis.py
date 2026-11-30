"""Unit tests for Customer Segmentation & RFM Analysis."""

import os
import sys

import pandas as pd
import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PYTHON_DIR = os.path.join(REPO_ROOT, "Python")
if PYTHON_DIR not in sys.path:
    sys.path.insert(0, PYTHON_DIR)

import rfm_analysis


def test_assign_segment_and_tier_mapping():
    assert rfm_analysis.assign_segment(5, 5, 5) == "Champions"
    assert rfm_analysis.assign_segment(3, 3, 2) == "Loyal"
    assert rfm_analysis.assign_segment(5, 1, 1) == "New Customers"
    assert rfm_analysis.assign_segment(5, 1, 4) == "Potential"
    assert rfm_analysis.assign_segment(3, 1, 3) == "Need Attention"
    assert rfm_analysis.assign_segment(2, 1, 1) == "About to Sleep"
    assert rfm_analysis.assign_segment(1, 1, 1) == "At Risk"

    assert rfm_analysis.assign_tier("Champions") == "High Value"
    assert rfm_analysis.assign_tier("Potential") == "Medium Value"
    assert rfm_analysis.assign_tier("At Risk") == "Low Value/At Risk"


def test_validate_transactions_parses_dayfirst_and_filters_cancellations():
    raw = pd.DataFrame(
        [
            {
                "InvoiceNo": "489434",
                "Quantity": 12,
                "InvoiceDate": "01-12-2009 07:45",
                "UnitPrice": 6.95,
                "CustomerID": 13085,
                "Country": "United Kingdom",
            },
            {
                "InvoiceNo": "C489435",
                "Quantity": -2,
                "InvoiceDate": "02-12-2009 09:00",
                "UnitPrice": 5.00,
                "CustomerID": 13085,
                "Country": "United Kingdom",
            },
            {
                "InvoiceNo": "489436",
                "Quantity": 1,
                "InvoiceDate": "03-12-2009 10:00",
                "UnitPrice": 10.00,
                "CustomerID": None,
                "Country": "United Kingdom",
            },
        ]
    )

    cleaned = rfm_analysis.validate_transactions(raw)
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["InvoiceDate"].month == 12
    assert cleaned.iloc[0]["InvoiceDate"].day == 1
    assert cleaned.iloc[0]["TotalPrice"] == pytest.approx(83.4)


def test_validate_transactions_raises_on_missing_columns():
    bad = pd.DataFrame([{"InvoiceNo": "1", "Quantity": 1}])
    with pytest.raises(ValueError, match="Missing required transaction columns"):
        rfm_analysis.validate_transactions(bad)


def test_compute_rfm_analysis_end_to_end(tmp_path):
    csv_path = tmp_path / "tx.csv"
    rows = []
    for idx in range(1, 7):
        rows.append(
            {
                "InvoiceNo": f"INV-{idx}-A",
                "Quantity": idx * 2,
                "InvoiceDate": f"0{idx}-12-2011 10:00",
                "UnitPrice": 10.0 * idx,
                "CustomerID": 1000 + idx,
                "Country": "United Kingdom",
            }
        )
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    rfm, summary = rfm_analysis.compute_rfm_analysis(
        transactions_csv=csv_path, output_dir=tmp_path
    )
    assert len(rfm) == 6
    assert (tmp_path / "customer_segments_generated.csv").is_file()
    assert (tmp_path / "segment_summary_statistics.csv").is_file()
    assert summary["Customer_Count"].sum() == 6
    assert summary["Customer_Share_%"].sum() == pytest.approx(100.0, abs=0.1)


def test_sql_contains_nullif_guards_and_indexes():
    sql_path = os.path.join(REPO_ROOT, "SQL", "rfm_customer_queries.sql")
    with open(sql_path, encoding="utf-8") as f:
        sql = f.read()

    assert "NULLIF(" in sql
    assert "CREATE INDEX idx_transactions_customer" in sql
    assert "NTILE(5)" in sql
