import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMessage

from common.mail import DisabledEmailBackend


def test_disabled_backend_refuses_to_send() -> None:
    backend = DisabledEmailBackend()
    assert backend.send_messages([]) == 0
    with pytest.raises(ImproperlyConfigured):
        backend.send_messages([EmailMessage("s", "b", to=["x@example.edu"])])
