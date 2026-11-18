"""Verlauf einer Person im Mockup-Stil (Blasen, Pillen, Personenkopf)."""

from PySide6.QtWidgets import QFrame, QLabel

from fritz_callhistory.db.repository import LocalPhonebookRepository, SyncStateRepository
from fritz_callhistory.gui.all_calls_view import _LAST_SEEN_KEY
from fritz_callhistory.gui.person_header import PersonHeader
from fritz_callhistory.sync.caller_directory import CallerDirectory
from tests.test_main_window import _people_window, _store_call, _store_voicemail


def _thread(window):
    return window._layout._thread


def _texts(widget):
    return [label.text() for label in widget.findChildren(QLabel)]


def _anna(connection):
    contact_id = LocalPhonebookRepository(connection).create(
        display_name="Anna", notes="Nachbarin",
        numbers=[("+491761111111", "+491761111111", "mobile", True),
                 ("+49301234567", "+49301234567", "home", False)],
    )
    CallerDirectory.for_connection(connection).refresh_names()
    return contact_id


def test_calls_become_bubbles_on_their_side_and_pills(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=1)  # eingehend
    _store_call(connection, "+49301234567", "2026-06-01T11:00:00", call_type=3)  # ausgehend
    _store_call(connection, "+49301234567", "2026-06-01T12:00:00", call_type=2)  # verpasst
    _store_call(connection, "+49301234567", "2026-06-01T13:00:00", call_type=10)  # abgelehnt
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")
    thread = _thread(window)

    bubbles = thread.findChildren(QFrame, "callBubble")
    assert [b.property("direction") for b in bubbles] == ["in", "out"]
    assert "Eingehend" in _texts(bubbles[0])
    assert "Ausgehend" in _texts(bubbles[1])
    pills = thread.findChildren(QFrame, "callPill")
    assert [p.property("kind") for p in pills] == ["missed", "rejected"]
    assert "Verpasst · 12:00" in _texts(pills[0])
    assert "Abgelehnt · 13:00" in _texts(pills[1])
    assert "Anruf angenommen" not in " ".join(_texts(thread))


def test_bubble_meta_has_duration_time_and_number_type_for_multi_number_contact(
    qtbot, connection
):
    contact_id = _anna(connection)
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=1)
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person(f"c{contact_id}")

    [bubble] = _thread(window).findChildren(QFrame, "callBubble")
    meta = next(t for t in _texts(bubble) if "10:00" in t)
    assert "1:05" in meta and "Privat" in meta


def test_day_separator_pills_between_days(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    _store_call(connection, "+49301234567", "2026-06-02T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")

    separators = [lb.text() for lb in _thread(window).findChildren(QLabel, "daySeparator")]
    assert separators == ["Mo., 1. Juni", "Di., 2. Juni"]


def test_unseen_entries_carry_unseen_property(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00", call_type=2)
    SyncStateRepository(connection).set(_LAST_SEEN_KEY, "2000-01-01T00:00:00")
    window, _gateway = _people_window(qtbot, connection)
    # Erster Aufruf markiert erst nach dem Aufbau als gesehen
    window._layout.show_person("n+49301234567")

    [pill] = _thread(window).findChildren(QFrame, "callPill")
    assert pill.property("unseen") is True


def test_voicemail_bubble_shows_player_and_delete(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-01T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")

    [bubble] = _thread(window).findChildren(QFrame, "voicemailBubble")
    assert bubble.position_label.text() == "0:00 / 0:05"
    assert "Anrufbeantworter" in _texts(bubble)
    assert bubble.delete_button.text() == "Löschen"
    assert bubble.play_button.objectName() == "playButton"


def test_play_starts_playback_and_second_click_pauses_without_refetch(qtbot, connection):
    _store_voicemail(connection, "+49301234567", "2026-06-01T10:00:00")
    window, gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")
    thread = _thread(window)
    [bubble] = thread.findChildren(QFrame, "voicemailBubble")

    bubble.play_button.click()
    qtbot.waitUntil(lambda: thread._voicemail_player.is_playing(), timeout=2000)
    assert gateway.count("voicemail_audio") == 1
    qtbot.waitUntil(lambda: not window.background_tasks.is_running("voicemail-audio"))

    [bubble] = thread.findChildren(QFrame, "voicemailBubble")  # nach dem Nachladen neu gebaut
    bubble.play_button.click()

    assert not thread._voicemail_player.is_playing()
    assert gateway.count("voicemail_audio") == 1


def test_strip_counts_entries_and_switches_when_filtered(qtbot, connection):
    _store_call(connection, "+491", "2026-11-05T10:00:00")
    _store_call(connection, "+491", "2026-11-10T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+491")
    thread = _thread(window)

    assert thread.filter_note.text() == "Gesamter Verlauf · 2 Einträge"
    assert not thread.filter_reset_button.isVisibleTo(thread)


def test_header_shows_numbers_with_type_tag_and_icon_delete(qtbot, connection):
    contact_id = _anna(connection)
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person(f"c{contact_id}")
    header = _thread(window).header

    assert isinstance(header, PersonHeader)
    assert header.title_label.text() == "Anna"
    assert "Mobil" in header.numbers_label.text() and "Privat" in header.numbers_label.text()
    assert header.tag_label.isVisibleTo(header)
    assert header.delete_contact_button.text() == ""
    assert header.delete_contact_button.toolTip() == "Löschen"
    assert header.edit_button.text() == "Bearbeiten"


def test_header_for_unknown_number_offers_save_contact_without_tag(qtbot, connection):
    _store_call(connection, "+49301234567", "2026-06-01T10:00:00")
    window, _gateway = _people_window(qtbot, connection)
    window._layout.show_person("n+49301234567")
    header = _thread(window).header

    assert header.save_contact_button.isVisibleTo(header)
    assert not header.tag_label.isVisibleTo(header)
    assert not header.delete_contact_button.isVisibleTo(header)
