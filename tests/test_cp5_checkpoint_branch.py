"""Exact CP5-B0 exception under the same synthetic Git checks as CP10."""
import pytest

from test_dev_checkpoint import checkout, test_checkpoint_branch_policy as _check

_BRANCH = "wip/127.30.20-hardfixes-memory-generation-retrieval-20261212"


@pytest.mark.parametrize("branch", [
    _BRANCH, _BRANCH[:-1], _BRANCH + "-extra", _BRANCH + "/child",
    _BRANCH.upper(), _BRANCH.replace("20261212", "20261213"),
])
def test_cp5_checkpoint_branch(checkout, capsys, branch):
    _check(checkout, capsys, branch, branch == _BRANCH)
