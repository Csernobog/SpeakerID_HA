"""MQTT connection-state regression; no network, broker or private data."""
from types import SimpleNamespace
from unittest.mock import patch

import speaker_service as s


class FakeClient:
    def __init__(self):
        self.connected = False
        self.messages = []
        self.waited = False
        self.stopped = False
        self.subscriptions = []

    def is_connected(self):
        return self.connected

    def publish(self, topic, payload, **kwargs):
        self.messages.append((topic, payload, kwargs))
        return SimpleNamespace(rc=0, wait_for_publish=self.wait_for_publish)

    def wait_for_publish(self, timeout):
        assert timeout == 1
        self.waited = True

    def subscribe(self, topic, **kwargs):
        self.subscriptions.append((topic, kwargs))
        return (0, 1)

    def disconnect(self):
        self.connected = False

    def loop_stop(self):
        self.stopped = True


def test():
    with patch.object(s, "MQTT_HOST", ""):
        publisher = s.Publisher()
        assert publisher.status() == "NOT_CONFIGURED"
        publisher.publish("studysat", {})
        publisher.close()

    client = FakeClient()
    publisher.client = client
    publisher.connection_state = "CONNECTING"
    with patch.object(s, "MQTT_HOST", "test-broker"), \
         patch.object(s.device_policy, "entries", return_value={"studysat": {"enabled": True}, "other": {"enabled": False}}), \
         patch.object(s.device_policy, "is_allowed", side_effect=lambda d: d == "studysat"):
        s.app.state.publisher = publisher
        assert s.health()["mqtt_state"] == "CONNECTING"
        assert not s.health()["mqtt_connected"]
        publisher.on_connect(client, None, None, SimpleNamespace(value=135), None)
        assert s.health()["mqtt_state"] == "AUTHENTICATION_FAILED"
        publisher.on_disconnect(client, None, None, 135, None)
        assert publisher.status() == "AUTHENTICATION_FAILED"
        publisher.publish("studysat", {})
        assert client.messages == []
        publisher.on_connect(client, None, None, 128, None)
        assert publisher.status() == "CONNECTION_REJECTED"
        publisher.on_connect_fail(client, None)
        assert publisher.status() == "DISCONNECTED"
        client.connected = True
        publisher.on_connect(client, None, None, 0, None)
        assert s.health()["mqtt_connected"]
        assert s.health()["mqtt_state"] == "CONNECTED"
        assert len(client.messages) == 4  # satellite discovery, family discovery/state, online
        assert client.messages[-1][1] == "online"
        publisher.publish("other", {})
        assert len(client.messages) == 4
        publisher.publish("studysat", {"speaker_id": "PERSON_A"})
        assert client.messages[-1][0].endswith("/studysat/state")
        assert len(client.messages) == 5
        with patch.object(client, "publish", side_effect=OSError("test failure")):
            publisher.publish("studysat", {})
        client.connected = False
        assert publisher.status() == "DISCONNECTED"
        publisher.on_disconnect(client, None, None, 128, None)
        publisher.publish("studysat", {})
        assert len(client.messages) == 5
        client.connected = True
        publisher.on_connect(client, None, None, 0, None)
        assert len(client.messages) == 9  # satellite and family re-announced
        publisher.close()
        assert client.messages[-1][1] == "offline"
        assert client.waited and client.stopped
        assert publisher.status() == "DISCONNECTED"
    print("MQTT STATE PASS")


if __name__ == "__main__":
    test()
