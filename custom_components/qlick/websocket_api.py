"""Commands the Qlick setup panel sends over Home Assistant's websocket connection.

All of them are admin-only, like the panel. A rejected change returns the error
message and saves nothing.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .const import DOMAIN, GLOBAL
from .errors import ConfigError
from .trigger_importer import Pick


def _find(hass: HomeAssistant, connection: Any, msg: dict) -> tuple[Any, Any, str] | None:
    """Find Qlick and the remote a command is about, or reply with an error."""
    qlick = hass.data.get(DOMAIN)
    if qlick is None:
        connection.send_error(msg["id"], "not_ready", "Qlick is not set up")
        return None
    remote = qlick.remote(msg["remote_id"])
    entry = hass.config_entries.async_get_entry(msg["remote_id"])
    if remote is None or entry is None:
        connection.send_error(msg["id"], "not_found", "That remote is not set up")
        return None
    return qlick, remote, entry.title


def payload(qlick: Any, remote: Any, name: str) -> dict[str, Any]:
    """What the setup panel shows of one remote: its configuration and its problems."""
    return {
        "id": remote.id,
        "name": name,
        "remote": {
            "id": remote.definition.id,
            "name": remote.definition.name,
            "groups": [g.to_payload() for g in remote.groups()],
            "buttons": [b.to_payload() for b in remote.buttons()],
        },
        "own_buttons": [b.id for b in remote.own_buttons()],
        "activities": [a.to_dict() for a in remote.activities()],
        "icons": remote.icons(),
        "bindings": remote.bindings(),
        "repeating": qlick.health_check.repeating(remote),
        "mappings": remote.mappings(),
        "problems": qlick.health_check.problems(remote),
    }


async def _change(
    qlick: Any,
    remote: Any,
    name: str,
    connection: Any,
    msg: dict,
    change: Callable[[], Awaitable[Any]],
) -> None:
    """Run a configuration change. Reply with the new state, or the error.

    The error's code is "invalid_config", or "invalid_" and the part of the change that was
    refused, such as "invalid_hold". Either way nothing is changed.
    """
    try:
        await change()
    except ConfigError as err:
        connection.send_error(msg["id"], f"invalid_{err.part or 'config'}", str(err))
        return
    connection.send_result(msg["id"], payload(qlick, remote, name))


@websocket_api.websocket_command({"type": f"{DOMAIN}/remotes/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_remotes_list(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    qlick = hass.data.get(DOMAIN)
    if qlick is None:
        connection.send_error(msg["id"], "not_ready", "Qlick is not set up")
        return
    remotes = []
    for remote_id in qlick.remote_ids():
        entry = hass.config_entries.async_get_entry(remote_id)
        if entry is None:
            continue
        definition = qlick.remote(remote_id).definition
        remotes.append(
            {
                "id": remote_id,
                "name": entry.title,
                "model": definition.id,
                "model_name": definition.name,
            }
        )
    remotes.sort(key=lambda r: r["name"].casefold())
    connection.send_result(msg["id"], {"remotes": remotes})


@websocket_api.websocket_command({"type": f"{DOMAIN}/remote/get", "remote_id": str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_remote_get(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        connection.send_result(msg["id"], payload(qlick, remote, name))


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/binding/set",
        "remote_id": str,
        "button": str,
        "triggers": dict,  # {gesture: [trigger, ...]}, for the gestures that change
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_binding_set(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.set_binding(
                remote, msg["button"], msg["triggers"]
            ),
        )


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/actions/set",
        "remote_id": str,
        "button": str,
        "actions": dict,  # {gesture: [action, ...]}, for the gestures that change
        "scope": str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_actions_set(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.set_actions(
                remote,
                msg["button"],
                msg["actions"],
                msg.get("scope", GLOBAL),
            ),
        )


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/switch/set",
        "remote_id": str,
        "button": str,
        "target": object,  # an activity id, null for Off, or CURRENT; QlickRemote checks it
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_switch_set(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.set_switch(remote, msg["button"], msg["target"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/switch/clear", "remote_id": str, "button": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_switch_clear(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.clear_switch(remote, msg["button"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/button/add", "remote_id": str, "name": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_button_add(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.add_button(remote, msg["name"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/button/rename", "remote_id": str, "button": str, "name": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_button_rename(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.rename_button(remote, msg["button"], msg["name"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/button/move", "remote_id": str, "button": str, "position": int}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_button_move(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.move_button(remote, msg["button"], msg["position"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/button/delete", "remote_id": str, "button": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_button_delete(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.delete_button(remote, msg["button"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/activity/add", "remote_id": str, "name": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_activity_add(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.add_activity(remote, msg["name"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/activity/copy", "remote_id": str, "activity_id": str, "name": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_activity_copy(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.copy_activity(remote, msg["activity_id"], msg["name"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/activity/rename", "remote_id": str, "activity_id": str, "name": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_activity_rename(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.rename_activity(
                remote, msg["activity_id"], msg["name"]
            ),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/activity/move", "remote_id": str, "activity_id": str, "position": int}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_activity_move(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.move_activity(
                remote, msg["activity_id"], msg["position"]
            ),
        )


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/icon/set",
        "remote_id": str,
        "target": object,  # as in switch/set
        "icon": object,  # an icon name, or null for none; QlickRemote checks it
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_icon_set(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.set_icon(remote, msg["target"], msg["icon"]),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/devices/set", "remote_id": str, "activity_id": str, "devices": list}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_devices_set(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.set_activity_devices(
                remote, msg["activity_id"], msg["devices"]
            ),
        )


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/activity_actions/set",
        "remote_id": str,
        "activity_id": str,
        "phase": str,
        "actions": list,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_activity_actions_set(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: qlick.configurator.set_activity_actions(
                remote, msg["activity_id"], msg["phase"], msg["actions"]
            ),
        )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/activity/delete", "remote_id": str, "activity_id": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_activity_delete(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is not None:
        qlick, remote, name = found
        await _change(
            qlick,
            remote,
            name,
            connection,
            msg,
            lambda: _delete_activity(qlick, remote, msg["activity_id"]),
        )


async def _delete_activity(qlick: Any, remote: Any, activity_id: str) -> None:
    """Delete an activity. If it is current or being started, switch to Off first.

    A switch between other activities, or away from this one, finishes first.
    """
    activity = remote.activity(activity_id)
    while activity is not None:
        if remote.switching and remote.switch_target != activity:
            await qlick.coordinator.finish(remote)
        elif activity in (remote.switch_target, remote.current_activity):
            await qlick.coordinator.switch(remote, None)
        else:
            break
        activity = remote.activity(activity_id)
    await qlick.configurator.delete_activity(remote, activity_id)


@websocket_api.websocket_command({"type": f"{DOMAIN}/import/remotes"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_import_remotes(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    qlick = hass.data.get(DOMAIN)
    if qlick is None:
        connection.send_error(msg["id"], "not_ready", "Qlick is not set up")
        return
    remotes = [
        {
            "id": remote.id,
            "name": remote.name,
            "buttons": [
                {"id": b.id, "name": b.name, "choices": [str(c) for c in b.sets]}
                for b in remote.buttons
            ],
        }
        for remote in qlick.trigger_importer.source_remotes()
    ]
    connection.send_result(msg["id"], {"remotes": remotes})


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/import/propose", "remote_id": str, "source_id": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_import_propose(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is None:
        return
    qlick, remote, _name = found
    try:
        matches = qlick.trigger_importer.propose(remote, msg["source_id"])
    except ConfigError as err:
        connection.send_error(msg["id"], "invalid_config", str(err))
        return
    connection.send_result(msg["id"], {"matches": matches})


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/import/apply",
        "remote_id": str,
        "source_id": str,
        "picks": dict,  # {button: {"source_button": id, "choice": one of its choices}, or None}
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_import_apply(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is None:
        return
    qlick, remote, name = found
    picks = {
        button: pick and Pick(pick["source_button"], pick["choice"])
        for button, pick in msg["picks"].items()
    }
    try:
        failed = await qlick.trigger_importer.apply(remote, msg["source_id"], picks)
    except ConfigError as err:
        connection.send_error(msg["id"], "invalid_config", str(err))
        return
    connection.send_result(
        msg["id"], {**payload(qlick, remote, name), "failed": failed}
    )


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/suggestions/propose", "remote_id": str, "activity_id": str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_suggestions_propose(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is None:
        return
    qlick, remote, _name = found
    try:
        proposed = qlick.action_suggester.propose(remote, msg["activity_id"])
    except ConfigError as err:
        connection.send_error(msg["id"], "invalid_config", str(err))
        return
    connection.send_result(msg["id"], proposed)


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/suggestions/apply",
        "remote_id": str,
        "activity_id": str,
        "picks": dict,  # {button: id of a choice, or None}
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_suggestions_apply(hass: HomeAssistant, connection: Any, msg: dict) -> None:
    if (found := _find(hass, connection, msg)) is None:
        return
    qlick, remote, name = found
    try:
        failed = await qlick.action_suggester.apply(remote, msg["activity_id"], msg["picks"])
    except ConfigError as err:
        connection.send_error(msg["id"], "invalid_config", str(err))
        return
    connection.send_result(
        msg["id"], {**payload(qlick, remote, name), "failed": failed}
    )


COMMANDS = (
    ws_suggestions_propose,
    ws_suggestions_apply,
    ws_import_remotes,
    ws_import_propose,
    ws_import_apply,
    ws_remotes_list,
    ws_remote_get,
    ws_binding_set,
    ws_actions_set,
    ws_switch_set,
    ws_switch_clear,
    ws_button_add,
    ws_button_rename,
    ws_button_move,
    ws_button_delete,
    ws_activity_add,
    ws_activity_copy,
    ws_activity_rename,
    ws_activity_move,
    ws_icon_set,
    ws_activity_delete,
    ws_devices_set,
    ws_activity_actions_set,
)
