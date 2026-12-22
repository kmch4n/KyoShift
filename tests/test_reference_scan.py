"""The scan used on real feeds must agree with the judge on small networks."""

import pytest
from reference.generate import generate
from reference.scan import Scan, first_option_problem
from reference.search import solve


@pytest.mark.parametrize("part", range(4))
def test_scan_agrees_with_the_judge(part: int) -> None:
    compared = 0
    for seed in range(part, 2_000, 4):
        network, request = generate(seed)
        options = solve(network, request)
        after = request.mode == "depart_after"
        best = (
            (options[0].arrival if after else options[0].departure) if options else None
        )
        scan = Scan(network, request.pace)
        assert first_option_problem(scan, request, best) is None, seed
        if best is not None:
            compared += 1
            assert first_option_problem(scan, request, best + 60) is not None, seed
            assert first_option_problem(scan, request, best - 60) is not None, seed
            assert first_option_problem(scan, request, None) is not None, seed
    assert compared > 100
