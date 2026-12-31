"""Switching an entry between the cloud relay and a local bridge (needs pytest-homeassistant-custom-component)."""

import asyncio
import sys
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")
import pytest_socket  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

DOMAIN = "pellet_stove_manager"
CODE = "TESTCODE42"


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    import custom_components

    repo = str(Path(__file__).resolve().parents[1] / "custom_components")
    if repo not in list(custom_components.__path__):
        custom_components.__path__.append(repo)
    yield


@pytest.fixture
async def bridge():
    """Local serial bridge backed by the simulator; records the commands and open connections."""
    from custom_components.pellet_stove_manager.duepi.simulator import SimulatedStove

    pytest_socket.enable_socket()  # loopback only
    pytest_socket.socket_allow_hosts(["127.0.0.1"])
    stove, seen = SimulatedStove(), []

    async def handle(reader, writer):
        buf = b""
        while chunk := await reader.read(1024):
            buf += chunk
            while (end := buf.find(b"&")) >= 0:
                frame, buf = buf[: end + 1], buf[end + 1 :]
                seen.append(frame[2:7].decode())
                writer.write(b"\x1b" + stove.reply(seen[-1]).encode() + b"&")
                await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    yield server.sockets[0].getsockname()[1], seen
    server.close()


async def _entry(hass, **data):
    """A loaded entry on the simulator, then marked as a cloud entry (no relay is contacted)."""
    entry = MockConfigEntry(domain=DOMAIN, title="Poêle test", unique_id="cloud_test",
                            data={"mode": "simulator", "device_code": CODE, **data}, options={"poll_interval": 60})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _choose(hass, entry, mode):
    flow = await entry.start_reconfigure_flow(hass)
    assert flow["step_id"] == "reconfigure"
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"mode": mode})
    assert flow["step_id"] == "reconfigure_link"
    return flow


async def test_switch_to_local_keeps_entities_and_records(hass, bridge):
    port, seen = bridge
    entry = await _entry(hass)
    reg = er.async_get(hass)
    before = {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}
    assert before
    hass.data[DOMAIN][entry.entry_id].manager.refilled(remaining_percent=20, source="test")
    level = hass.data[DOMAIN][entry.entry_id].manager.c.kg_left()

    flow = await _choose(hass, entry, "local")
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"host": "127.0.0.1", "port": port})
    assert done["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["mode"] == "local" and entry.data["device_code"] == CODE
    assert entry.unique_id == "cloud_test" and entry.options == {"poll_interval": 60}
    assert {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)} == before
    coord = hass.data[DOMAIN][entry.entry_id]
    assert coord.mode == "local" and coord.data["hours_total"] == 1735
    assert coord.manager.c.kg_left() == level
    assert not coord.commands_enabled
    assert not any(c.startswith(("F0", "F2")) or c == "D6000" for c in seen)  # reads only

    # same link again: the running session is released, tested and restarted
    flow = await _choose(hass, entry, "local")
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"host": "127.0.0.1", "port": port})
    assert done["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    await hass.config_entries.async_unload(entry.entry_id)


async def test_unreachable_bridge_changes_nothing(hass):
    entry = await _entry(hass)
    data = dict(entry.data)
    flow = await _choose(hass, entry, "local")
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"host": "127.0.0.1", "port": 1})
    assert flow["errors"] == {"base": "cannot_connect"}
    assert dict(entry.data) == data and entry.state is ConfigEntryState.LOADED
    await hass.config_entries.async_unload(entry.entry_id)


async def test_back_to_cloud_reuses_the_code_and_drops_the_bridge(hass, monkeypatch):
    from custom_components.pellet_stove_manager import config_flow

    tested = []

    async def works(data):
        tested.append(data)
        return True

    monkeypatch.setattr(config_flow, "_link_works", works)
    monkeypatch.setattr(hass.config_entries, "async_schedule_reload", lambda _id: None)
    entry = MockConfigEntry(domain=DOMAIN, title="Poêle test", unique_id="cloud_test",
                            data={"mode": "local", "device_code": CODE, "host": "192.0.2.10", "port": 23})
    entry.add_to_hass(hass)
    flow = await _choose(hass, entry, "cloud")
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert done["reason"] == "reconfigure_successful"
    assert entry.data == {"mode": "cloud", "device_code": CODE} == tested[0]
    assert entry.unique_id == config_flow._cloud_unique_id(CODE)
