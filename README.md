# Optime

> ### This application is 100% vibe coded by GPT 6.3 Astra and my locally running Qwen model. Use it at your own discretion.

Optime is a native Linux desktop application for interacting with locally hosted language models. It combines a familiar conversational interface with persistent memory, project organization, document analysis, and controlled access to local files and the web.

Built for people who want a personal AI assistant without depending on cloud inference or a browser-based interface.

[Download latest release](https://github.com/Reason7322/Optime/releases/latest) · [Release history](https://github.com/Reason7322/Optime/releases)

---

## Why Optime?

Local language models have become increasingly capable, but the software surrounding them often remains unnecessarily complicated.

Optime was created to bridge that gap — providing a comfortable, everyday desktop experience for local AI without sacrificing access to advanced model capabilities.

The objective is simple: make interacting with a local language model as natural as using a modern cloud-based AI assistant, while retaining control over the model, hardware, data, and permissions.

## Features

### Conversations

- Persistent conversation history.
- Streaming responses and reasoning.
- Markdown and code rendering.
- Conversation organization, renaming, exporting, and deletion.
- Integrated model and reasoning-effort selection.
- Context usage and generation-speed monitoring.

### Projects and knowledge

- Independent projects with dedicated instructions.
- Project-specific document sources.
- Context-aware information retrieval.
- Document attachments and analysis.
- Workspace context and inspection.

### Persistent memory

- Automatic memory collection across conversations.
- Human-readable memory summaries.
- Conversational memory corrections.
- Advanced memory management.
- Evidence and provenance validation.
- Scoped memory access.

### Filesystem and web tools

- Local file reading and searching.
- Permission-controlled file creation and editing.
- Configurable filesystem access.
- Configuration backups and revision safeguards.
- Web search through SearXNG.
- Web page retrieval.
- User-controlled network approvals.

### Local inference

- llama.cpp backend integration.
- GGUF model support through llama.cpp.
- Connection to existing inference servers.
- Integrated model loading and unloading.
- Configurable inference parameters.
- Context capacity monitoring.
- Vulkan acceleration through compatible llama.cpp builds.

### Linux desktop integration

- Qt Quick interface built with PySide6 and QML.
- Native file picker integration.
- System tray controls.
- Close-to-tray behavior.
- Windowed and fullscreen modes.
- Adjustable scrolling sensitivity.
- Middle-button hold-to-scroll.
- AppImage distribution.

## Installation

Download the latest `Optime-x86_64.AppImage` from the [Releases](https://github.com/Reason7322/Optime/releases/latest) page.

Make the AppImage executable:

```sh
chmod +x Optime-x86_64.AppImage
```

Launch it:

```sh
./Optime-x86_64.AppImage
```

Optime requires a compatible local inference backend and model weights. Model weights are not included in the AppImage.

You can connect Optime to an existing llama.cpp server or configure its integrated model manager.

## Privacy and control

Optime is designed around local inference and locally stored application data.

Conversations, projects, memory, and settings are stored on your machine. Filesystem and web capabilities are governed by configurable access permissions.

External web requests are optional. Local inference does not require sending conversations to a cloud model provider.

## Technology

| Component | Technology |
|---|---|
| Application | Python |
| Desktop interface | PySide6 / Qt Quick / QML |
| Inference backend | llama.cpp |
| Model format | GGUF |
| Local storage | SQLite |
| Web search | SearXNG |
| Distribution | AppImage |
| Platform | Linux x86-64 |

## Development

Optime is independently developed by Reason with AI-assisted engineering collaboration.

Development focuses on practical usability, local model integration, controlled tool access, and verification in real desktop environments.

Internal engineering documentation and collaboration procedures are maintained separately from the product documentation.

## Releases

**Current release: Optime v1.2**

Visit the [Releases](https://github.com/Reason7322/Optime/releases) page for application downloads, release notes, and SHA-256 checksums.

---

## License

Optime is licensed under the [MIT License](LICENSE).

Copyright © 2026 Reason.

You are free to use, modify, distribute, and build upon Optime, including for commercial purposes, subject to the terms of the MIT License.
