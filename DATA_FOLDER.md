# The mock server's data folder

Created next to where you start the mock, or wherever `--data` points. Put your own files in; the mock ships none.

```
data/
├── bots/
│   ├── MyBot.zip              one zip per bot (the file name is the bot's name)
│   └── MyBot.json             optional settings
├── maps/
│   ├── (2)Benzene.scx         .scx or .scm, no subfolders
│   └── (2)Benzene.scx.jpg     optional thumbnail
├── bwapi/
│   ├── 4.4.0/BWAPI.dll        one folder per BWAPI version your bots use
│   └── <bot guid>/BWAPI.dll   made by the mock when a bot is uploaded with its own DLL
├── replays/<match guid>.rep   saved by the mock
└── state.json                 saved by the mock: player name, match history, deleted bots
```

## Bots
- The executable is the first `.exe` in the zip, else `.jar`, else `.dll` (BWAPI.dll is ignored). If that picks wrong, set `botExecutable` and `botType`.
- Every bot is offered on every map.
- `MyBot.json`, all keys optional:

| Key | Default | Values |
|---|---|---|
| `race` | `"Random"` | `"Terran"`, `"Protoss"`, `"Zerg"`, `"Random"` |
| `bwapiVersion` | `"4.4.0"` | the folder name under `bwapi/` |
| `botExecutable` | detected | path inside the zip |
| `botType` | detected | `"DLL"`, `"CLIENT_EXE"`, `"CLIENT_JAR"` |
| `description`, `author` | `""`, `"local"` | text |
| `scrEnabled` | true for 4.4.0 | offer the bot for Remastered |
| `enabled`, `enabledByUser`, `practiceOnly` | true, true, false | `false`/`true` |

- Clients re-download a bot when the zip's modification time changes: `touch data/bots/MyBot.zip`, then restart the client.
- Deleting a bot through the API only hides it. To bring it back, remove its guid from `state.json`.

## Maps
The number in `(2)` sets the player count (2 if absent). Thumbnails may be `name.scx.jpg` or `name.jpg`.

## Scores
ELO starts at 1500 (K=32) and is calculated from the ranked matches in `state.json`. Everyone who connects counts as the same player.

## Reset and backup
Stop the mock first. Delete `state.json` and `replays/` to reset history and scores; copy the whole `data` folder to back it up.

With `--public`, bot changes are refused and match results and replays aren't saved.
