"""验证真实状态规则；不依赖工单、会话或数据库夹具。"""

import pytest

from app.m3.state_rules import InvalidStateTransition, validate_transition


@pytest.mark.parametrize(
    ("current_state", "target_state"),
    [
        pytest.param("REPORTED", "ASSIGNED", id="M3-R02-assign"),
        pytest.param("ASSIGNED", "IN_REPAIR", id="M3-R03-start-repair"),
        pytest.param("IN_REPAIR", "PENDING_ACCEPTANCE", id="M3-R03-submit-completion"),
        pytest.param("PENDING_ACCEPTANCE", "DONE", id="M3-R05-accept"),
        pytest.param("PENDING_ACCEPTANCE", "IN_REPAIR", id="M3-R05-reject"),
    ],
)
def test_m3_r02_r03_r05_allow_adjacent_forward_transitions(current_state, target_state):
    assert validate_transition(current_state, target_state) is None


@pytest.mark.parametrize(
    ("current_state", "target_state"),
    [
        pytest.param("REPORTED", "IN_REPAIR", id="skip-assignment"),
        pytest.param("ASSIGNED", "REPORTED", id="reverse-assignment"),
        pytest.param("IN_REPAIR", "ASSIGNED", id="reverse-start"),
        pytest.param("IN_REPAIR", "REPORTED", id="reverse-to-reported"),
        pytest.param("REPORTED", "REPORTED", id="repeat-reported"),
        pytest.param("ASSIGNED", "ASSIGNED", id="repeat-assigned"),
        pytest.param("IN_REPAIR", "IN_REPAIR", id="repeat-in-repair"),
        pytest.param("PENDING_ACCEPTANCE", "ASSIGNED", id="completion-back-to-assigned"),
        pytest.param("PENDING_ACCEPTANCE", "PENDING_ACCEPTANCE", id="repeat-completion"),
        pytest.param("PENDING_ACCEPTANCE", "REPORTED", id="completion-back-to-reported"),
        pytest.param("DONE", "REPORTED", id="done-back-to-reported"),
        pytest.param("DONE", "IN_REPAIR", id="done-back-to-in-repair"),
        pytest.param("DONE", "PENDING_ACCEPTANCE", id="done-back-to-pending"),
        pytest.param("DONE", "DONE", id="repeat-done"),
    ],
)
def test_m3_r02_r03_r05_reject_skip_reverse_repeat_and_done_terminal(current_state, target_state):
    with pytest.raises(InvalidStateTransition, match="不允许的工单状态转换") as caught:
        validate_transition(current_state, target_state)
    assert caught.value.current_state == current_state
    assert caught.value.target_state == target_state


@pytest.mark.parametrize(
    ("current_state", "target_state"),
    [
        pytest.param("UNKNOWN", "ASSIGNED", id="unknown-current"),
        pytest.param("REPORTED", "UNKNOWN", id="unknown-target"),
        pytest.param("UNKNOWN", "UNKNOWN", id="both-unknown"),
        pytest.param("", "ASSIGNED", id="empty-current"),
        pytest.param("REPORTED", "", id="empty-target"),
        pytest.param("reported", "ASSIGNED", id="lowercase-current"),
        pytest.param("REPORTED", "assigned", id="lowercase-target"),
        pytest.param(" REPORTED", "ASSIGNED", id="leading-space"),
        pytest.param("ASSIGNED", "IN_REPAIR ", id="trailing-space"),
        pytest.param("IN_REPAIR", "PENDING_ACCEPT", id="misspelled-acceptance"),
        pytest.param("DONE", "UNKNOWN", id="done-unknown-target"),
    ],
)
def test_m3_r02_r03_r05_reject_unknown_states(current_state, target_state):
    with pytest.raises(InvalidStateTransition, match="未知的工单状态") as caught:
        validate_transition(current_state, target_state)
    assert caught.value.current_state == current_state
    assert caught.value.target_state == target_state


@pytest.mark.parametrize(
    ("current_state", "target_state"),
    [
        pytest.param(None, "ASSIGNED", id="none-current"),
        pytest.param("REPORTED", None, id="none-target"),
        pytest.param(1, "ASSIGNED", id="number-current"),
        pytest.param("REPORTED", False, id="boolean-target"),
        pytest.param([], "ASSIGNED", id="unhashable-current"),
        pytest.param("REPORTED", {}, id="unhashable-target"),
    ],
)
def test_m3_r02_r03_r05_reject_non_string_states(current_state, target_state):
    with pytest.raises(InvalidStateTransition, match="未知的工单状态") as caught:
        validate_transition(current_state, target_state)
    assert caught.value.current_state == current_state
    assert caught.value.target_state == target_state
