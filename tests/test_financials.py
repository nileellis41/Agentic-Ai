"""Quant arm v2: XBRL parsing, point-in-time industry KPIs, signed composite, pooled fit."""

from __future__ import annotations

import json
import random
from datetime import date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest

from tc.backtest.quant_v2 import ZParam, fit_z_params, quant_v2_signal, score_row
from tc.config import Config, Industry
from tc.data.edgar import EdgarClient
from tc.data.ingest import COMPANY_SIC, XBRL_FACTS, IngestLog, ingest_financials
from tc.data.store import read_dataset
from tc.data.xbrl import FACT_SCHEMA, parse_concept, parse_sic
from tc.features.financials import (
    KPI_NAMES,
    build_financial_features,
    event_features,
    known_facts,
    kpi_col,
    quarter_series,
    yoy_pair,
)
from tests.conftest import make_fetcher

FORMS = ["10-Q", "10-K", "10-Q/A", "10-K/A", "10-KT"]


def fact(tag: str, end: date, val: float, filed: date, *, start: date | None = None,
         form: str = "10-Q", accn: str = "a") -> dict:
    return {"symbol": "ACME", "cik": 1, "taxonomy": "us-gaap", "tag": tag, "unit": "USD",
            "start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": accn}


def frame(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=FACT_SCHEMA)


def quarter(tag: str, y: int, m: int, val: float, filed: date, **kw: object) -> dict:
    """A calendar quarter ending in month m of year y."""
    starts = {3: date(y, 1, 1), 6: date(y, 4, 1), 9: date(y, 7, 1), 12: date(y, 10, 1)}
    ends = {3: date(y, 3, 31), 6: date(y, 6, 30), 9: date(y, 9, 30), 12: date(y, 12, 31)}
    return fact(tag, ends[m], val, filed, start=starts[m], **kw)


def industry(cfg: Config, sic: int) -> Industry:
    ind = cfg.financials.industry_for(sic)
    assert ind is not None
    return ind


# ---- parsing ---------------------------------------------------------------------------------

def test_parse_concept_keeps_every_fact_and_start_only_on_durations() -> None:
    body = json.dumps({"taxonomy": "us-gaap", "tag": "Revenues", "units": {"USD": [
        {"start": "2024-01-01", "end": "2024-03-31", "val": 10, "accn": "x", "fy": 2024,
         "fp": "Q1", "form": "10-Q", "filed": "2024-04-30"},
        {"end": "2024-03-31", "val": 5, "accn": "x", "fy": 2024, "fp": "Q1", "form": "10-Q",
         "filed": "2024-04-30"},
    ]}})
    rows = parse_concept(body, "ACME", 1)
    assert [r["start"] for r in rows] == [date(2024, 1, 1), None]
    assert rows[0]["val"] == 10.0 and rows[0]["filed"] == date(2024, 4, 30)


def test_parse_sic_blank_is_none() -> None:
    assert parse_sic(json.dumps({"sic": "6021", "sicDescription": "Banks"})) == (6021, "Banks")
    assert parse_sic(json.dumps({"sic": "", "sicDescription": ""})) == (None, None)


# ---- point in time ---------------------------------------------------------------------------

def test_known_facts_cut_at_release_and_take_latest_filing_before_it() -> None:
    cutoff = date(2024, 7, 25)
    facts = frame([
        quarter("Revenues", 2024, 3, 100.0, date(2024, 4, 30), accn="orig"),
        quarter("Revenues", 2024, 3, 105.0, date(2024, 6, 1), accn="restated"),
        quarter("Revenues", 2024, 3, 999.0, date(2024, 8, 1), accn="later"),  # after cutoff
        quarter("Revenues", 2024, 6, 120.0, cutoff, accn="same_day"),  # filed on release day
        quarter("Revenues", 2023, 12, 1.0, date(2024, 1, 20), form="8-K"),  # not periodic
    ])
    known = known_facts(facts, cutoff, FORMS)
    assert known["accn"].to_list() == ["restated"]


def test_reported_quarter_never_enters_features(cfg: Config) -> None:
    """The 10-Q for the quarter being released is filed on the release day: excluded."""
    release = date(2024, 7, 25)
    facts = frame([
        quarter("Revenues", 2023, 3, 100.0, date(2023, 4, 30)),
        quarter("Revenues", 2024, 3, 110.0, date(2024, 4, 30)),
        quarter("Revenues", 2023, 6, 100.0, date(2023, 7, 30)),
        quarter("Revenues", 2024, 6, 500.0, release),
    ])
    out = event_features(known_facts(facts, release, FORMS), release, industry(cfg, 3571),
                         cfg.financials)
    assert out["fin_period_end"] == date(2024, 3, 31)
    assert out["kpi_rev_growth"] == pytest.approx(0.10)


def test_industry_by_sic_first_match_and_explicit_catch_all(cfg: Config) -> None:
    assert industry(cfg, 7372).name == "software_internet"
    assert industry(cfg, 3571).name == "tech_hardware"
    assert industry(cfg, 3721).name == "aerospace_industrial"
    assert industry(cfg, 6021).name == "bank"
    assert industry(cfg, 6798).name == "general"
    assert "inv_vs_sales" not in industry(cfg, 7372).kpis


def test_retail_inventory_spread_and_only_industry_kpis(cfg: Config) -> None:
    a, b = date(2023, 4, 30), date(2024, 4, 30)
    facts = frame([
        quarter("Revenues", 2023, 3, 100.0, a), quarter("Revenues", 2024, 3, 110.0, b),
        quarter("OperatingIncomeLoss", 2023, 3, 10.0, a),
        quarter("OperatingIncomeLoss", 2024, 3, 13.2, b),
        fact("InventoryNet", date(2023, 3, 31), 50.0, a),
        fact("InventoryNet", date(2024, 3, 31), 65.0, b),
    ])
    release = date(2024, 7, 15)
    out = event_features(known_facts(facts, release, FORMS), release, industry(cfg, 5331),
                         cfg.financials)
    # v3's gross-margin trend needs 8 quarters of gross profit; this fixture has none
    assert out["industry"] == "retail" and out["fin_missing"] == "gross_margin_trend"
    assert out["kpi_inv_vs_sales"] == pytest.approx(0.30 - 0.10)
    assert out["kpi_margin_chg"] == pytest.approx(0.12 - 0.10)
    assert "kpi_rec_vs_sales" not in out  # not a retail KPI


def test_fourth_quarter_is_year_minus_nine_month_ytd(cfg: Config) -> None:
    s = date(2023, 1, 1)
    facts = frame([
        fact("Revenues", date(2023, 12, 31), 400.0, date(2024, 2, 10), start=s, form="10-K"),
        fact("Revenues", date(2023, 9, 30), 290.0, date(2023, 10, 30), start=s),
        quarter("Revenues", 2023, 9, 100.0, date(2023, 10, 30)),
    ])
    series = quarter_series(known_facts(facts, date(2024, 3, 1), FORMS), "Revenues",
                            cfg.financials)
    assert series[date(2023, 12, 31)] == pytest.approx(110.0)
    assert series[date(2023, 9, 30)] == pytest.approx(100.0)


def test_yoy_pair_uses_first_tag_with_both_periods() -> None:
    end = date(2024, 3, 31)
    series = {
        "Revenues": {end: 50.0},  # no year-ago value
        "SalesRevenueNet": {end: 120.0, date(2023, 4, 5): 100.0},  # 52/53-week year
    }
    pair = yoy_pair(series, end, tolerance=10)
    assert pair is not None and pair.tag == "SalesRevenueNet" and pair.ago == 100.0
    assert yoy_pair(series, end, tolerance=0) is None


def test_stale_anchor_nulls_every_feature(cfg: Config) -> None:
    facts = frame([quarter("Revenues", 2020, 3, 1.0, date(2020, 4, 30))])
    release = date(2024, 7, 25)
    out = event_features(known_facts(facts, release, FORMS), release, industry(cfg, 3571),
                         cfg.financials)
    assert out["fin_missing"] == "stale_financials" and "kpi_rev_growth" not in out


def test_bank_features(cfg: Config) -> None:
    filed_a, filed_b = date(2023, 4, 30), date(2024, 4, 30)
    facts = frame([
        quarter("InterestIncomeExpenseNet", 2023, 3, 100.0, filed_a),
        quarter("InterestIncomeExpenseNet", 2024, 3, 90.0, filed_b),
        quarter("ProvisionForLoanLeaseAndOtherLosses", 2023, 3, 10.0, filed_a),
        quarter("ProvisionForLoanLeaseAndOtherLosses", 2024, 3, 30.0, filed_b),
        fact("Deposits", date(2023, 3, 31), 1000.0, filed_a),
        fact("Deposits", date(2024, 3, 31), 1100.0, filed_b),
        fact("LoansAndLeasesReceivableNetReportedAmount", date(2023, 3, 31), 800.0, filed_a),
        fact("LoansAndLeasesReceivableNetReportedAmount", date(2024, 3, 31), 1000.0, filed_b),
    ])
    release = date(2024, 7, 15)
    out = event_features(known_facts(facts, release, FORMS), release, industry(cfg, 6021),
                         cfg.financials)
    assert out["industry"] == "bank" and out["fin_missing"] is None
    assert out["kpi_nii_growth"] == pytest.approx(-0.10)
    assert out["kpi_dep_growth"] == pytest.approx(0.10)
    assert out["kpi_loan_growth"] == pytest.approx(0.25)
    assert out["kpi_prov_chg"] == pytest.approx(20.0 / 1000.0)


def test_build_records_missing_sic_without_guessing(cfg: Config) -> None:
    events = pl.DataFrame({"symbol": ["ACME"], "accession": ["x"],
                           "release_ts": [datetime(2024, 7, 25, 16, 5)]})
    out = build_financial_features(events, frame([]), {"ACME": None}, cfg.financials)
    assert out["fin_missing"].to_list() == ["no_sic"] and out["industry"][0] is None


# ---- ingest ----------------------------------------------------------------------------------

def test_ingest_financials_writes_facts_and_logs_absent_tags(cfg: Config, tmp_path: Path) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        url = str(r.url)
        if "submissions" in url:
            return httpx.Response(200, json={"sic": "6021", "sicDescription": "Banks"})
        if url.endswith("/Deposits.json"):
            return httpx.Response(200, json={"taxonomy": "us-gaap", "tag": "Deposits",
                                             "units": {"USD": [{"end": "2024-03-31", "val": 1,
                                                                "accn": "a", "form": "10-Q",
                                                                "filed": "2024-04-30"}]}})
        return httpx.Response(404, text="nope")

    log = IngestLog()
    ingest_financials(cfg, EdgarClient(make_fetcher(tmp_path, handler)), "ACME", 1, log)
    facts = read_dataset(cfg.paths.data_dir, XBRL_FACTS)
    sic = read_dataset(cfg.paths.data_dir, COMPANY_SIC)
    assert facts is not None and facts["tag"].to_list() == ["Deposits"]
    assert sic is not None and sic["sic"].to_list() == [6021]
    statuses = log.frame().filter(pl.col("dataset") == XBRL_FACTS)["status"]
    assert statuses.to_list().count("ok") == 1
    assert statuses.len() == len(cfg.financials.tags.all_tags())


# ---- signed composite and model --------------------------------------------------------------

def test_score_row_applies_fixed_signs_clips_and_needs_min_kpis(cfg: Config) -> None:
    fin = cfg.financials
    z = {("retail", k): ZParam(0.0, 0.1, 20)
         for k in ("rev_growth", "margin_chg", "inv_vs_sales")}
    values = {kpi_col("rev_growth"): 0.1, kpi_col("margin_chg"): 0.0,
              kpi_col("inv_vs_sales"): 0.2}  # z = +1, 0, +2; inventory sign is minus
    score, n, parts = score_row("retail", values, z, fin)
    assert n == 3 and score == pytest.approx((1.0 + 0.0 - 2.0) / 3)
    assert "inv_vs_sales=-2.00" in parts
    big = {**values, kpi_col("rev_growth"): 10.0}
    assert score_row("retail", big, z, fin)[0] == pytest.approx((fin.z_clip - 2.0) / 3)
    assert score_row("retail", {kpi_col("rev_growth"): 0.1}, z, fin)[0] is None  # < min_kpis


def test_z_params_need_min_rows(cfg: Config) -> None:
    rows = [{"industry": "energy", **{kpi_col(k): None for k in KPI_NAMES},
             kpi_col("rev_growth"): 0.01 * i} for i in range(cfg.financials.min_z_obs - 1)]
    z = fit_z_params(pl.DataFrame(rows), cfg.financials)
    assert z[("energy", "rev_growth")] is None


def _model_inputs(n: int = 80) -> tuple[pl.DataFrame, pl.DataFrame]:
    rng = random.Random(0)
    ev, ft = [], []
    for i in range(n):
        year = 2016 + i % 8  # 2016-2023: half inside calibration_window
        bank = i % 2 == 0
        kpis = (["loan_growth", "dep_growth", "nii_growth", "prov_chg"] if bank
                else ["rev_growth", "margin_chg", "inv_vs_sales"])
        acc = f"e{i}"
        ev.append({"symbol": "BNK" if bank else "SHOP", "accession": acc,
                   "decision_ts": datetime(year, 5, 1, 9, 30), "sue": rng.uniform(-1, 1),
                   "rev_surprise": rng.uniform(-0.1, 0.1),
                   "ret_tradable": rng.gauss(0, 0.02), "holdout": False})
        ft.append({"symbol": ev[-1]["symbol"], "accession": acc,
                   "industry": "bank" if bank else "retail",
                   **{kpi_col(k): None for k in KPI_NAMES},
                   **{kpi_col(k): rng.uniform(-0.3, 0.3) for k in kpis}, "fin_tags": ""})
    ev.append({"symbol": "SHOP", "accession": "sealed", "decision_ts": datetime(2025, 5, 1),
               "sue": 1.0, "rev_surprise": 1.0, "ret_tradable": None, "holdout": True})
    schema = {kpi_col(k): pl.Float64 for k in KPI_NAMES}
    return pl.DataFrame(ev), pl.DataFrame(ft, schema_overrides=schema)


def test_v2_fits_scores_and_model_on_calibration_only(cfg: Config) -> None:
    events, feats = _model_inputs()
    signal, fit = quant_v2_signal(events, feats, cfg)
    assert "sealed" not in signal["accession"].to_list()
    assert fit.model.columns == ("sue", "rev_surprise", "fund_score")
    late_ids = events.filter(pl.col("decision_ts").dt.year() >= 2020)["accession"].to_list()
    late = pl.col("accession").is_in(late_ids)
    shocked_events = events.with_columns(
        pl.when(late).then(pl.col("ret_tradable") * 50).otherwise(pl.col("ret_tradable"))
        .alias("ret_tradable")
    )
    shocked_feats = feats.with_columns(
        pl.when(late).then(pl.col(c) * 3).otherwise(pl.col(c)).alias(c)
        for c in [kpi_col(k) for k in KPI_NAMES]
    )
    _, fit_after = quant_v2_signal(shocked_events, shocked_feats, cfg)
    assert fit_after.model.coefs == pytest.approx(fit.model.coefs)
    assert fit_after.z == fit.z


def test_v2_signal_is_null_without_a_score(cfg: Config) -> None:
    events, feats = _model_inputs()
    feats = feats.with_columns(
        pl.when(pl.col("accession") == "e1").then(None).otherwise(pl.col(c)).alias(c)
        for c in [kpi_col("rev_growth"), kpi_col("margin_chg")]
    )
    signal, _ = quant_v2_signal(events, feats, cfg)
    by_acc = dict(signal.select("accession", "signal").iter_rows())
    assert by_acc["e1"] is None and by_acc["e3"] is not None
