import pytest

from helpdesk.errors import InvalidEmployeeId, InvalidName
from helpdesk.identity import (
    allocate_username,
    build_username,
    canonical_employee_id,
    next_employee_id,
)


def test_username_is_first_initial_plus_last_name():
    assert build_username("Casey", "Dalton") == "cdalton"
    assert build_username("  Sam ", "Okonkwo") == "sokonkwo"


def test_username_drops_accents_and_punctuation():
    assert build_username("José", "Nuñez") == "jnunez"
    assert build_username("Mary-Jane", "O'Brien") == "mobrien"


def test_username_requires_a_letter():
    with pytest.raises(InvalidName):
        build_username("123", "Dalton")
    with pytest.raises(InvalidName):
        build_username("Casey", "7")


def test_username_collision_adds_a_number():
    taken = {"cdalton", "cdalton2"}
    assert allocate_username("Casey", "Dalton", taken) == "cdalton3"


def test_employee_ids():
    assert canonical_employee_id(" e10021 ") == "E10021"
    assert next_employee_id(["E10021", "E10026"]) == "E10027"
    assert next_employee_id([]) == "E10001"
    with pytest.raises(InvalidEmployeeId):
        canonical_employee_id("10021")
