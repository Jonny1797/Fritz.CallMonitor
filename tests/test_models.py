import pytest

from fritz_callhistory.db.repository import LocalPhonebookContact, PhonebookNumber
from fritz_callhistory.gui.models import default_or_first_number, port_device_display


@pytest.mark.parametrize(
    "device,port,expected",
    [
        ("-1", "1", "1"),
        ("-1", None, "-"),
        (None, None, "-"),
        ("Fritz!Fon", "1", "Fritz!Fon / 1"),
        ("Fritz!Fon", None, "Fritz!Fon"),
    ],
)
def test_port_device_display_filters_placeholder(device, port, expected):
    assert port_device_display(device, port) == expected


def test_default_or_first_number_returns_none_without_numbers():
    contact = LocalPhonebookContact(
        id=1, display_name="Nur Name", notes=None, box_uniqueid=None, numbers=[]
    )

    assert default_or_first_number(contact) is None


def test_default_or_first_number_returns_first_when_no_default_set():
    contact = LocalPhonebookContact(
        id=1,
        display_name="Max Mustermann",
        notes=None,
        box_uniqueid=None,
        numbers=[
            PhonebookNumber(
                id=1,
                number_raw="A",
                number_normalized="+491111111",
                number_type="home",
                is_default=False,
            ),
            PhonebookNumber(
                id=2,
                number_raw="B",
                number_normalized="+492222222",
                number_type="mobile",
                is_default=False,
            ),
        ],
    )

    assert default_or_first_number(contact) == "+491111111"


def test_default_or_first_number_prefers_the_default_number():
    contact = LocalPhonebookContact(
        id=1,
        display_name="Max Mustermann",
        notes=None,
        box_uniqueid=None,
        numbers=[
            PhonebookNumber(
                id=1,
                number_raw="A",
                number_normalized="+491111111",
                number_type="home",
                is_default=False,
            ),
            PhonebookNumber(
                id=2,
                number_raw="B",
                number_normalized="+492222222",
                number_type="mobile",
                is_default=True,
            ),
        ],
    )

    assert default_or_first_number(contact) == "+492222222"
