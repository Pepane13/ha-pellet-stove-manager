# Changelog

## 0.4.1

- Texts: the « Commands allowed » switch guards the power command only; resetting an alarm by hand was
  never guarded by it, contrary to what the setup screen said. No change of behaviour.
- README: precautions for the local bridge.

## 0.4.0

- Reconfigure flow: switch an existing entry between the Duepi cloud relay and a local serial bridge.
  The entry id is unchanged, so entities, history and pellet / cleaning records are kept.
- The new link is tested (one read-only status request) before it is saved.
- The device code is kept when switching to the local bridge, to go back to the relay without typing it.
