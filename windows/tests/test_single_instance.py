import uuid

from app import single_instance


def test_a_second_start_shows_the_running_app(qtbot):
    name = "ScreenTrans-test-" + uuid.uuid4().hex
    shown = []
    server = single_instance.listen(name, lambda: shown.append(1))
    try:
        assert single_instance.signal_running(name)
        qtbot.waitUntil(lambda: shown == [1], timeout=2000)
    finally:
        server.close()


def test_nothing_running_means_start_normally(qtbot):
    assert not single_instance.signal_running("ScreenTrans-test-" + uuid.uuid4().hex, timeout_ms=200)


def test_the_name_is_per_user_and_stable():
    assert single_instance.instance_name() == single_instance.instance_name()
    assert single_instance.instance_name().startswith("ScreenTrans-")
