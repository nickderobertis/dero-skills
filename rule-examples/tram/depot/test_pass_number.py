from pass_number import pass_number


def test_a_pass_number_has_the_prefix_the_gate_reads():
    # board/src/passNumber.test.ts holds the gate to the same number.
    assert pass_number(42) == "TP-000042"
