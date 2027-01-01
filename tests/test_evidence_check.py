# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""What a bundle refuses by name (evidence_check.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_data_of_a_lookup_cache_table_never_leaves_in_a_bundle():
    import evidence_check
    for name in ("drishti/data/delta/newslake/news/lookup-news/part-0.parquet", "drishti/data/delta/newslake/news/lookup-quote/_delta_log/0.json",
                 "drishti/data/testdata/news-and-markets/lookup-quote/a.jsonl.gz", "x/lookup-news.jsonl"):
        assert evidence_check.refuse([(name, b"{}")]), name
    for name in ("drishti/modules/news_and_events/packs/news-and-markets/contracts/lookup-quote.contract.yaml", "drishti/tools/lake/test_lookup_caches_refused.py",
                 "drishti/data/testdata/news-and-markets/quote/a.jsonl.gz"):
        assert not evidence_check.refuse([(name, b"{}")]), name
