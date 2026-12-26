"""The "Select input" action: the InputSelector, its adapter and the registration."""

from types import SimpleNamespace

import pytest
from fakes import run

from qlick import services
from qlick.ha.media import HaMedia
from qlick.input_selector import InputSelector

TV = "media_player.tv"


def hass_with(state, **attributes):
    sent = []

    async def async_call(*args, **kwargs):
        sent.append((args, kwargs))

    states = {TV: SimpleNamespace(state=state, attributes=attributes)} if state else {}
    registered = {}
    return SimpleNamespace(
        states=states,
        sent=sent,
        registered=registered,
        services=SimpleNamespace(
            async_call=async_call,
            async_register=lambda domain, name, handler, schema: registered.update({(domain, name): handler}),
        ),
    )


@pytest.mark.parametrize(
    ("state", "attributes", "sends"),
    [
        ("on", {"source": "HDMI 1"}, False),
        ("playing", {"source": "HDMI 1"}, False),
        ("on", {"source": "HDMI 2"}, True),
        ("on", {}, True),
        ("on", {"source": "HDMI 1", "assumed_state": True}, True),
        ("off", {"source": "HDMI 1"}, True),
        ("unavailable", {}, True),
        (None, {}, True),
    ],
)
def test_the_command_is_sent_unless_the_player_reports_that_input(state, attributes, sends):
    hass = hass_with(state, **attributes)
    run(InputSelector(HaMedia(hass)).select(TV, "HDMI 1", "ctx"))
    call = (("media_player", "select_source", {"entity_id": TV, "source": "HDMI 1"}),
            {"blocking": True, "context": "ctx"})
    assert hass.sent == ([call] if sends else [])


def test_the_action_is_registered_and_passes_its_data_on():
    hass = hass_with("on")
    services.async_register(hass, InputSelector(HaMedia(hass)))
    call = SimpleNamespace(data={"entity_id": TV, "input": "HDMI 1"}, context="ctx")
    run(hass.registered["qlick", "select_input"](call))
    assert hass.sent[0][0][2] == {"entity_id": TV, "source": "HDMI 1"}
