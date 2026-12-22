# Picard Protocol 4.0 rehearsal

Use a fresh folder. See **Start here.txt** for pairing, playback, and recovery.
The Mac needs Python 3.10 or newer. No packages need installing.
Run `python3 server.py` from this folder or use Start.command.
Keep the server on trusted Wi-Fi. This repository contains puzzle solutions.

## Editing scenario.json

Stop the server before editing. A changed scenario starts a fresh session.
Copy session-v4.json first if you want to return to an earlier rehearsal.
Version 3.1 uses session.json separately. Keep a separate 3.1 folder for fallback.

- **stages** lists GM checkpoints in order. Each has a unique id, title, and note.
  The required event enables Next after playback. The last stage omits
  `requires`. The engine runs `onEnter` each time a stage begins.
- **messages** maps event IDs to inbox titles and optional prefixes and intro clips.
  **initialMail** arrives silently. Later deliveries play the **notification** cue.
  A replay displays the message without repeating the original consequences.
- **buttons** defines actions on main, footer, or comms. Use a unique lowercase
  operation name. The same conditions control visibility and server acceptance.
  Set pin to keep the text on the bridge and finish to mark completion after playback.
- **sensors.rules** uses the first match. Finish with an empty condition as a
  fallback. **routes** accepts six numeric characters or a stored pad with a label.
  Keep the pad and numeric routes mutually exclusive within each game state.
- **views** controls the transporter warning, lost-contact screen, and ending.
  **events** selects display mode, mute, audio, tone, and completion actions.
  Audio defaults to audio/ID.mp3. An audio alias selects a different recording
  and fallback line. The bridge uses **lines** for speech when recordings are absent.

### Conditions

All tests in a condition must pass. Use stage for an exact stage or minStage
for that stage onward. Use completed for all listed events and notCompleted
for none of them. Both accept a single ID or a list. An empty object always matches.

### Actions

Actions run in order. For example, this event delivers one message one second after its
playback finishes, even if the crew repeats the scan.

```json
"scan4": {
  "onComplete": [
    { "after": 1, "label": "Relay", "actions": [{ "deliver": "wave" }] }
  ]
}
```

- `deliver` adds a named message once. `mark` completes a named event once.
- `cue` queues an event with optional title and boolean finish. Set finish
  to true to mark the event on acknowledgment or GM skip.
- `display` accepts an object with title and body, or null to clear the screen.
- `after` takes seconds, with sibling fields label and actions. Timers run
  independently, pause together, and survive a restart. Force next event
  clears pending cues and timers before marking the prerequisite.
- `end` set to true locks crew actions and shows the ending.

Run `python3 -m unittest discover -s tests -v` for the Christmas rehearsal.
For a different mission, update its expected sequence in tests/test_mission.py.
The server validates references on startup. Validation cannot prove every
branch is reachable. Rehearse with the Mac, iPad, and GM phone before live use.

## Bridge cartography

The map uses the first matching rule in views.chart.states. Keep the last rule
unconditional. Each state has three pairs of labels and values. The five
drawing modes are offline, online, wave, absent, and array. Labels and mission
conditions live in scenario.json. Only the current chart goes to the bridge.

A selected transcript stays visible until the crew returns to Main command.
The pocket transition clears any open transcript so the loss of contact is
visible even if the crew stays in Communications. The final array appears on
the map after the return recording finishes and the transcript is closed.
