# Changelog

## 0.4.0

- Reconfigure flow: switch an existing entry between the Duepi cloud relay and a local serial bridge.
  The entry id is unchanged, so entities, history and pellet / cleaning records are kept.
- The new link is tested (one read-only status request) before it is saved.
- The device code is kept when switching to the local bridge, to go back to the relay without typing it.
