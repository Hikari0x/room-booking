import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain_rules import assert_transition, overlaps
from app.enums import ReservationStatus
from app.errors import AppError

# hypothesis 是可选依赖；缺失时用 pytest 的参数化替代
try:
    import hypothesis  # noqa: F401

    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False


def test_overlap_true():
    assert overlaps(100, 200, 150, 250)
    assert overlaps(150, 200, 100, 250)
    assert overlaps(100, 300, 150, 200)


def test_adjacent_not_overlap():
    assert not overlaps(100, 200, 200, 300)
    assert not overlaps(200, 300, 100, 200)


def test_separate_not_overlap():
    assert not overlaps(100, 200, 300, 400)


@pytest.mark.skipif(not HAS_HYPOTHESIS, reason="hypothesis 未安装")
@given(
    a_start=st.integers(min_value=0, max_value=10000),
    a_len=st.integers(min_value=1, max_value=1000),
    b_start=st.integers(min_value=0, max_value=10000),
    b_len=st.integers(min_value=1, max_value=1000),
)
@settings(max_examples=200)
def test_overlap_symmetric(a_start, a_len, b_start, b_len):
    a_end = a_start + a_len
    b_end = b_start + b_len
    assert overlaps(a_start, a_end, b_start, b_end) == overlaps(b_start, b_end, a_start, a_end)


@pytest.mark.parametrize(
    "current,target,ok",
    [
        (ReservationStatus.PENDING, ReservationStatus.APPROVED, True),
        (ReservationStatus.PENDING, ReservationStatus.REJECTED, True),
        (ReservationStatus.PENDING, ReservationStatus.CANCELLED, True),
        (ReservationStatus.APPROVED, ReservationStatus.CANCELLED, True),
        (ReservationStatus.APPROVED, ReservationStatus.APPROVED, False),
        (ReservationStatus.REJECTED, ReservationStatus.APPROVED, False),
        (ReservationStatus.CANCELLED, ReservationStatus.PENDING, False),
    ],
)
def test_transition_table(current, target, ok):
    if ok:
        assert_transition(current, target)
    else:
        with pytest.raises(AppError) as exc:
            assert_transition(current, target)
        assert exc.value.code == "INVALID_TRANSITION"
