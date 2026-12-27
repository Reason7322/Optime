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
- Inspect supported backend options before loading a model.
- Connect to an existing local server without restarting or taking ownership of it.

The available settings depend on the llama.cpp version and model being used.

![Optime Advanced model settings](docs/unified.png)

### Documents and workspace access

Optime can use documents and files as context for conversations.

- Add text, Markdown, and supported code files to projects.
- Ask questions about stored documents.
- Analyze longer documents in sections.
- Attach files to individual conversations.
- Configure startup instructions for particular workflows.
- Grant specific folders read or write access for model tools.
- Review supported text-file modifications and stored file revisions.

Filesystem access is optional and controlled through the application's permissions settings.

### Desktop integration

- Native Linux desktop application built with Python, PySide6, and Qt Quick.
- Supports Wayland and X11.
- Customizable appearance and interface scaling.
- System tray integration with model management and window controls.
- Keyboard shortcuts for common conversation actions.
- Local conversation storage and backups.
- No account required.

## Download and launch

Optime is distributed as an **x86-64 Linux AppImage**.

Download the latest release:

**[Optime v1.3 — GitHub Releases](https://github.com/Reason7322/Optime/releases/tag/v1.3)**

Download `Optime-x86_64.AppImage` and make it executable:

```zsh
cd ~/Downloads
chmod +x Optime-x86_64.AppImage
./Optime-x86_64.AppImage
```

The AppImage bundles Python, PySide6, Qt Quick, and the required application components.

**Optime does not include language models or llama-server.** These must be obtained separately.

The AppImage was built on Fedora 45. Other Linux distributions may work, provided their system libraries and graphics environment are compatible. Older distributions may lack required libraries.

If your system cannot launch the AppImage through FUSE, try:

```zsh
./Optime-x86_64.AppImage --appimage-extract-and-run
```

### Verify your download

The release includes `Optime-x86_64.AppImage.sha256`.

Download it into the same directory as the AppImage and run:

```zsh
sha256sum -c Optime-x86_64.AppImage.sha256
```

The checksum verifies that the file matches the published digest. It does not independently establish the trustworthiness of the publisher.

## Getting started

Optime requires a local language model and a compatible inference server.

There are two ways to get started.

### Option 1: Load a GGUF model from Optime

1. Download a compatible GGUF model.
2. Obtain a trusted `llama-server` executable from [llama.cpp](https://github.com/ggml-org/llama.cpp).
3. Open Optime and navigate to **Settings → Advanced → Model**.
4. Choose **Add GGUF** or **Add folder** to register your model.
5. Under **Connection**, select your `llama-server` executable and use **Check support**.
6. Review the model's performance settings and select **Load**.
7. Create a conversation and start chatting.

Optime manages the server process when launching a model this way.

The model must fit your available system resources. Performance depends on your CPU, GPU, RAM, model size, quantization, and selected context length.

### Option 2: Connect to an existing server

If you already run a compatible local inference server, you can connect Optime to it.

1. Open **Settings → Advanced → Connection**.
2. Enter the server's local API address, for example `http://127.0.0.1:8080/v1`.
3. Discover or enter the model identifier.
4. Connect and start chatting.

Optime does not stop or unload servers started independently of the application.

### Custom llama-server executable

Optime can find the backend through a configured model profile, the `OPTIME_LLAMA_SERVER` environment variable, or your system's `PATH`.

For example:

```zsh
OPTIME_LLAMA_SERVER="$HOME/bin/llama-server" ./Optime-x86_64.AppImage
```

You can also select the executable through the graphical interface.

## Privacy and permissions

Optime is designed primarily for local use. It requires no online account and includes no telemetry.

Conversations, project documents, memory, and application data are stored on your computer.

### Filesystem access

New profiles start without filesystem grants.

You can explicitly authorize directories under **Settings → Advanced → Permissions**.

Read access allows the model to retrieve information from authorized files. Write access permits supported file modifications, including some changes that do not require a separate confirmation.

**Only grant access to directories you trust.** Review the permissions carefully, especially when working with unfamiliar models or documents.

### Internet access

Web access is disabled by default.

When enabled, Optime can retrieve public pages and use a configured SearXNG search endpoint. Requests to external websites disclose the relevant URLs and queries to those services.

### Local storage

Application data is stored locally without built-in encryption.

The default data directory is normally:

`~/.local/share/LlmUi`

The older directory name is retained for compatibility with existing Optime installations.

**Important:** Locally running inference does not automatically make every part of a workflow private. A separately configured server may forward data elsewhere, and enabling web tools sends requests to external services.

### Backups

Optime includes library backup and restore functionality.

Back up your library before major upgrades or potentially destructive operations. Keep backups and exported conversations in a secure location.

## Important limitations

- Optime processes one model generation at a time.
- Model compatibility and available inference settings depend on the selected backend.
- Token counts, timing information, and reasoning support may vary between models.
- Document analysis currently supports text, without built-in PDF extraction or OCR.
- Memory maintenance can make mistakes.
- Filesystem tools can modify authorized files.
- An already running llama-server may conflict with starting another managed instance.
- Application data is not encrypted by Optime.

This is a personal project. Review generated content and file modifications before relying on them.

## Upgrading from older versions

Optime v1.3 changes how model configuration, filesystem permissions, and startup context are managed.

If upgrading from v1.2 or earlier:

1. Back up your existing library.
2. Launch the new AppImage.
3. Review **Settings → Advanced → Permissions**.
4. Reconfigure any previously implicit startup files or model discovery settings.
5. Select a default `llama-server` executable if needed.

Existing explicitly saved filesystem grants are retained, including broad grants. Review them after upgrading.

Older libraries are upgraded automatically when opened by a compatible newer version.

## Building from source

Optime is written in Python and uses PySide6 with Qt Quick.

The v1.3 release was developed and packaged using Fedora 45 x86-64, Python 3.15, and PySide6 6.12.

The repository includes application source code, QML interface components, tests, and packaging scripts.

To run Optime from source in a suitable environment:

```zsh
python3 -B main.py
```

To execute the included test suite:

```zsh
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
python3 -B -m unittest discover
```

Building the AppImage requires additional packaging tools and compatible Fedora system libraries. The packaging process is defined in `packaging/build.sh`.

The included smoke-test backend is intended for application testing and cannot perform actual language-model inference.

## Additional information

- **Current version:** 1.3
- **Platform:** Linux x86-64
- **GUI:** Python / PySide6 / Qt Quick
- **Inference backend:** llama.cpp / compatible local API
- **Model format:** GGUF
- **Storage:** Local SQLite-based application library
- **License:** MIT

Optime is a personal open-source project developed with AI-assisted coding tools, primarily for my own Linux desktop workflow.

The source code, documentation, tests, and packaging scripts are included in this repository.

Optime is provided as-is, without any warranty. Third-party dependencies and bundled IBM Plex fonts retain their respective licenses.

See [LICENSE](LICENSE) for the application's MIT License and [fonts/README.md](fonts/README.md) for font licensing information.
