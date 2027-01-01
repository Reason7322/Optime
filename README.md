> ### This application is 100% vibe coded by GPT Astra 6.3 and my locally running Qwen 4 Swift model. Use it at your own discretion.

# Optime

Optime is a Linux desktop application for chatting with locally running language models.

It provides a chat interface with project workspaces, document support, persistent memory, model management, and optional filesystem and web access.

Optime works with GGUF models through [llama.cpp](https://github.com/ggml-org/llama.cpp). You can launch models directly from the application or connect to a compatible server already running on your computer.

**Latest release: [Optime v1.3](https://github.com/Reason7322/Optime/releases/tag/v1.3)**

![Optime desktop interface](docs/overview.png)

## Features

### Conversations and projects

- Create and organize conversations in a desktop chat interface.
- Group conversations into separate projects.
- Give each project its own instructions and source documents.
- Search, rename, export, and delete conversations.
- Edit or retry messages to create alternative conversation branches.
- Import compatible Codex JSONL conversations.
- Attach text documents directly to messages.

### Memory

Optime includes a persistent memory system for local language models.

- Automatically maintain memories using the currently configured model.
- Keep global and project-specific memories.
- Inspect, edit, protect, and delete saved memories.
- Review previous memory revisions.
- Disable automatic memory processing when desired.
- Use `[private]` in a message to suppress memory retrieval and maintenance for that turn.

Memory is stored locally. Its accuracy depends on the model, and sensitive information may still be retained in conversations, attachments, logs, or backups.

### Local model management

Optime supports locally stored GGUF models and compatible llama.cpp servers.

- Add individual GGUF files or model directories.
- Load and unload models directly from the interface.
- Configure context size, GPU offloading, cache formats, sampling, and other supported inference settings.
- Select reasoning effort when supported by the model and backend.
- Create named model presets.
- Monitor token generation and performance information.

## Library compatibility

> **Warning: version 2 automatically upgrades older libraries to schema 3.**
>
> Keep a backup made with the previous version before opening a real library if
> you may need to downgrade. Older builds cannot read schema 3. The included
> SQLite build supports FTS5 with contentless deletion.

### Automatic titles

After the first successful response, Optime asks the configured local model to
name each new chat or branch during idle time.

- Uses up to 1,600 characters of the opening user message (the edited or
  retried turn for a branch).
- Excludes attachments, hidden reasoning, imported chats, and messages flagged
  as private or sensitive.
- Runs independently of memory. **••• → Rename** takes precedence even while a
  title is being generated. Existing chats keep their titles.

Use **••• → Delete chat** and confirm the title to remove a conversation. For
an import this deletes only the library copy. Deleting a project removes its
sources and moves its chats outside the project.

## Models and performance

### Loading and connecting

Open the top model selector. Select a GGUF profile and click **Load**, or
**Connect** to an existing server (Swift uses port 8082, Qwen4 uses 8081).

- Profiles appear automatically when the known files exist; selecting one
  populates its URL.
- Add a GGUF file or scan one folder at a time.
- **Parameters** saves port, context, CPU threads, CPU MoE and GPU layers.
  Qwen tuning enables the existing cache, reasoning, tensor placement and
  sampling flags.
- The launcher expects the existing Vulkan binary under
  `~/Projects/ChatGPTProjects/Qwen4/llama.cpp/llama-b12973/`. It never invokes
  a shell alias. Use trusted model files.

### Server lifecycle

- **Unload** and normal exit stop only the owned child; a crash can leave an
  external process. Connect to it instead of launching again.
- The profile directory contains `llama.log` for owned launches.
- A live llama-server blocks duplicate loading even during startup. Zombies are
  ignored. A busy port is reported separately.
- An owned server must pass its health check and advertise a model before it
  appears as loaded.
- Available combined RAM and VRAM is a rough admission check, not a guarantee
  of placement or KV allocation.

### Statistics and context

- Click the speed below a response for prompt and output statistics. Backend
  timings take priority. Overall speed marked ≈ includes the request round
  trip. Unknown token counts remain unknown.
- Context reflects the latest submitted request and available output accounting,
  not an unsent draft. An explicit output limit reserves space during generation.
- The app probes `/props` and `/v1/chat/completions/input_tokens` for loopback
  `/v1` bases. Set a fallback capacity and three percentage thresholds in
  Settings → Advanced. Estimated input uses UTF-8 bytes divided by three plus
  message overhead.
- **Context → Compact history** accepts a summary you write. Future requests
  substitute it for the completed prefix, keeping all original turns. Each
  answer's information panel shows its effective prompt and any submitted
  summary.

## Memory and references

### Managing memory

**Settings → Memory** shows global facts for ordinary chats and a separate
scope for the selected project. The switch controls automatic maintenance and
retrieval.

- Select a topic to edit it.
- **Save & protect** prevents autonomous changes; **Allow updates** releases
  the topic.
- **Delete** hides a topic and protects the key from recreation.
- **History** shows revisions of visible topics. Revisions, including
  deletions, persist in SQLite and backups.
- Removing a project retires its memory scope. Explicitly moving a chat carries
  its actual history and files.

### How maintenance works

After a successful turn or explicit connection, idle maintenance asks the same
configured model for structured changes. A new send cancels the maintenance
request.

- Input is eligible user text and scoped facts, excluding file contents,
  reasoning, and imported transcripts.
- Up to six relevant facts are injected by topic and word overlap with
  preference weighting. Uncertain facts are excluded.
- The model must quote the user and copy the proposed fact from that quote.
- A network outage defers work until another successful chat or connection.
  Fresh jobs take priority over retries.
- Three invalid proposals for one message quarantine that job. Memory shows the
  latest unresolved diagnostic and distinguishes older rejections without
  recorded reasons as **legacy rejected**. Neither group is automatically
  replayed. Save a missing preference manually with **Save & protect**.

### Private turns

Use `[private]` in a message to suppress retrieval and maintenance for that
turn, or in system instructions for a whole scope. Common opt-out and credential
patterns are filtered heuristically. This does not redact saved chats, logs,
attachments, or backups. Avoid pasting secrets. Treat model decisions as
fallible.

### Attachments and file references

**+ → Attach file** or drag multiple files onto the window. Click a chip to
remove it before sending, or click a saved filename to read its snapshot.

- Chat attachments accept extensionless UTF-8 text files. Supported extensions
  include text, Markdown, JSON, YAML, TOML, CSV and common programming
  languages.
- Limits: ten files, 1 MiB per file, 2 MiB per message. Binary, symlink and
  unsupported paths are rejected.
- Contents go into a delimited JSON reference in the user turn, never a system
  prompt. Models can still misinterpret untrusted content.
- Full files are stored in the library, JSON exports and SQLite backups.
- Over-budget requests are saved as failed turns without requesting generation.

[Memory](docs/evidence/v2/memory.png) · [Local models](docs/evidence/v2/models.png) · [References](docs/evidence/v2/attached.png) · [Statistics](docs/evidence/v2/stats.png) · [Context](docs/evidence/v2/context.png)

## Data and recovery

### Profiles and storage

Version 2 migrates a v1 library transactionally on first open. Keep a v1
backup for rollback with the prior executable. Current restore supports both
versions.

- The default profile is `$XDG_DATA_HOME/LlmUi` (usually `~/.local/share/LlmUi`).
  Supply `--library /absolute/directory` to use another directory.
- Use a private local filesystem. One instance owns each library.
- SQLite uses WAL and full synchronization. A sent message and pending response
  commit together. Streaming content is checkpointed about once per second as
  tokens arrive. A crash can lose the latest uncommitted tokens. A failed final
  save keeps the response in memory for retry.
- Under **Library & backups**, select a path or use the file picker. Exports and
  backups require new filenames. Data is private by file permissions and is
  stored in plaintext. Keep backups private.

### Backup, restore, export

- **Backup** creates a consistent SQLite snapshot with settings, projects,
  prompts and messages. Copy the themes folder separately. Avoid copying a live
  database by itself.
- **Restore** accepts a trusted LlmUi backup in an empty library. Launch with a
  new `--library` directory first. Restore replaces that profile's preferences.
  Keep the original until verified.
- **Export** writes the current conversation and request metadata to JSON,
  including historical prompts.

### Import

**Import** reads a file or recursively reads a directory. Supported: Codex
JSONL, `.jsonl.gz`, `.jsonl.zst` and `.jsonl.zstd`. A standalone Codex SQLite
threads index can select transcript basenames within its archive tree; index
rows alone contain insufficient text. Prefer finished transcripts.

- Imports never write back, follow embedded absolute paths, or execute content.
- The importer takes user and assistant text, prefers response items over
  duplicate event streams, and keeps timestamps and selected metadata.
- It skips existing session IDs, including later revisions.
- Limits: 8 MiB per line and 128 MiB decompressed per file.
- Images, tools, encrypted reasoning and arbitrary SQLite schemas are
  unsupported. Imported threads are read-only for chat, with local organization
  and export available.

## Appearance

Choose **LiquidGlass** in Appearance to use the active LiquidGlass Kvantum
theme. Optime reads the installed theme and renders native surfaces inside Qt
Quick. Your compositor controls background blur. When the theme or plugin is
unavailable, the selection is retained and Dark is used. No desktop settings
are changed.

Custom themes:

- Copy [Lake.json](docs/Lake.json) to the profile's `themes/` directory, then
  use **Settings → Reload** and choose Lake. Each JSON filename becomes a theme.
- Start with `"base": "Light"` or `"base": "Dark"` and override any subset of
  the tokens in [appearance.py](appearance.py). Use #RRGGBB colors, readable
  contrast and installed font names.
- Size accepts 12–24, padding and gap 3–20, radius 0–22 and line 0–3.
- Invalid files are skipped with an error in Settings. Missing selections fall
  back to Dark. Appearance changes apply immediately.

## Development

Use Fedora 45 Python 3.15 with PySide6 6.12, Qt Quick Controls Basic, Qt Quick
Dialogs and Qt Test.

- Run the app against a test profile:
  `python3 main.py --library /path/to/test-profile`
- Run the test suite with local loopback available:
  `python3 -m unittest -v test_library test_client test_bridge test_extensions test_loader`
- The packaged exercise
  `./dist/Optime-x86_64.AppImage --smoke /path/to/new-test-directory` creates a
  fresh profile and screenshots, uses Qt-local input and a temporary HTTP
  fixture, then exits. No real model is called.
- Build with
  `APPIMAGETOOL=/path/to/appimagetool-x86_64.AppImage bash packaging/build.sh`.
  The script pins the tool hash, extracts mksquashfs under build, stages Python,
  Qt, bindings, QML, plugins and dependencies from Fedora packages, and uses the
  tool's Type 2 runtime. It needs rsync and the paths in the script.

See [status](PROJECT_STATUS.md) for verified scope.
