"""NON-FUNCTIONAL TESTS - performance and cross-database consistency at realistic scale."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import benchmark  # noqa: E402


@pytest.mark.req("NFR-01", "FR-17")
def test_search_p95_under_300ms_with_2000_resources_and_dbs_stay_consistent():
    result = benchmark.run(n_resources=2000, repeats=10)
    print("\nbenchmark:", result)
    assert result["consistent"], "relational and search databases diverged after bulk sync"
    assert result["indexed"] == 2000
    assert result["p95_ms"] < 300, "search too slow: %s ms" % result["p95_ms"]
