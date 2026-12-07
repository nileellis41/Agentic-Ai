"""Write synthetic DEMO traces for the app's Process page (not results; labelled DEMO everywhere).

    uv run python scripts/app_demo_traces.py
"""

from pathlib import Path

from tc.app_data import AppPaths, demo_traces


def main() -> None:
    paths = AppPaths(Path(__file__).resolve().parents[1])
    paths.traces.mkdir(parents=True, exist_ok=True)
    out = paths.traces / "DEMO-synthetic.parquet"
    df = demo_traces()
    df.write_parquet(out)
    print(f"wrote {df.height} DEMO rows to {out}")


if __name__ == "__main__":
    main()
