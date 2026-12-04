import os
import threading
import uuid

from force_delete import single_instance


def test_second_instance_hands_paths_to_first():
    name = f"ForceDeleteTest-{uuid.uuid4().hex[:8]}"
    server = single_instance.InstanceServer.try_start(name)
    assert server is not None
    try:
        assert single_instance.InstanceServer.try_start(name) is None  # yalnızca bir dinleyici olabilir
        received = []
        event = threading.Event()
        server.serve(lambda paths: (received.append(paths), event.set()))
        paths = [os.path.join("C:", "klasör", "dosya ü.txt"), "ikinci"]
        assert single_instance.send_to_running(paths, name)
        assert event.wait(5)
        assert received == [paths]
    finally:
        server.close()


def test_no_running_instance():
    name = f"ForceDeleteTest-{uuid.uuid4().hex[:8]}"
    assert single_instance.send_to_running(["x"], name, attempts=1) is False
