"""RED suite input with a DELIBERATELY leaky failure.

The assertion below fails, and its crash message embeds the 51-char literal
ORACLE_LINE verbatim — standing in for a sealed suite whose assert echoes the
oracle body (the measured T14 leak). test_runner asserts the mangled sandbox
report carries NO message for this node while the raw private report does.

Executed only in a SUB-process by harness.runner.run_suite.
"""
ORACLE_LINE = "alpha bravo charlie delta echo foxtrot golf hotel india"


def test_leaky_assert():
    assert ORACLE_LINE == "the implementation returned this instead"
