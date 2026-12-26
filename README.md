# Optime

Optime is a Linux desktop app for chatting with local language models. Keep conversations and documents together in projects, give each project its own instructions, and review what the assistant remembers. Run a GGUF model with llama.cpp or connect to a server already running on your computer.

[Download v1.3](https://github.com/Reason7322/Optime/releases/tag/v1.3) · [First chat](#first-chat) · [Privacy](#privacy-and-permissions) · [Development](#development)

![A sample astronomy project with recent conversations, project instructions and a Markdown source](docs/overview.png)

## Install on Linux

The x86-64 AppImage bundles Python, PySide6 and Qt Quick. It was built on Fedora 45. You need a compatible glibc, graphics stack and Wayland or X11 desktop. Older distributions may lack required libraries. **Model weights and llama-server are separate downloads.** Use a trusted build of [llama.cpp](https://github.com/ggml-org/llama.cpp) suitable for your hardware and a GGUF you have permission to use.

Download both files from the same release into one folder. Open a terminal there and run

```sh
sha256sum -c Optime-x86_64.AppImage.sha256 &&
chmod +x Optime-x86_64.AppImage &&
./Optime-x86_64.AppImage
```

If FUSE is unavailable, try `./Optime-x86_64.AppImage --appimage-extract-and-run`. To try Optime without opening an existing library, pass `--library "$HOME/Optime-Trial"` with a new directory.

**Upgrading from v1.2 or earlier?** Back up your library before opening it. Older libraries upgrade automatically. Review **Settings → Advanced → Permissions**. Explicitly saved grants are retained, including any broad grants. New profiles start empty. If you relied on implicit folders, startup instructions or automatic model discovery, select those files again. Saved model profiles remain available. Set a default server or choose one per model.

## First chat

### Start a model from Optime

1. Open **Settings → Advanced → Model**. Choose **Add GGUF** or **Add folder**, then select a model. Start with a modest context size.
2. Open **Connection**. Optime uses the executable saved for the selected profile, then `OPTIME_LLAMA_SERVER`, then the first executable named `llama-server` in an absolute directory on `PATH`. To override discovery, choose a trusted executable and click **Check support**. This runs the program with `--help`.
3. Review **Performance** and **Generation**. Clear optional settings your backend does not advertise. Under **Profiles**, save named presets for different workloads. **Load** starts the selected model. Switching presets does not restart a running server.
4. Start a chat. Enter sends, Shift+Enter adds a line, and Ctrl+. stops generation. Unload the current model before loading another.

For a custom installation, launch with an absolute path

```sh
OPTIME_LLAMA_SERVER="$HOME/bin/llama-server" ./Optime-x86_64.AppImage
```

![Advanced model settings with a disposable example profile](docs/unified.png)

### Connect to a running server

In **Advanced → Connection**, enter a loopback HTTP API base such as `http://127.0.0.1:8080/v1`. Choose **Discover models**, select or enter the model ID, then connect. The server must support the OpenAI-style endpoints used by Optime. Only connect to a server you trust with your prompts. Optime never unloads an independently started server.

## Working with Optime

| Task | How it works |
| --- | --- |
| Organize chats | Use Ctrl+N for a new conversation, Ctrl+K to search, and Ctrl+B to toggle the sidebar. Editing or retrying creates a branch. Move, export or delete a chat from its menu. |
| Work on a project | Create a project and set its instructions. Add text, Markdown or supported code files under **Sources**. Optime saves a copy. Editing the original does not update that copy. |
| Read a document | Ask a specific question for relevant excerpts. To request full coverage, try “Read the entire document Orbit notes.md.” Long documents are processed in sections. Resume a paused analysis before sending another message. |
| Attach files | Drag text files into the conversation or use **+ → Attach file**. Up to ten files, 1 MiB each and 2 MiB total per message. Attachments are stored with the chat. |
| Manage memory | Open **Settings → Memory** to inspect global or project facts, protect a correction, review revisions or delete a fact. Idle title generation and memory processing use the configured model. |
| Tune inference | Adjust context, offload, cache, sampling and reasoning in **Advanced**. Blank overrides inherit defaults. Inspect the launch command and local logs in **Diagnostics**. |
| Use the desktop | Adjust the theme and zoom under **Appearance**. Closing the window can leave Optime and its model in the tray. Use **Quit Optime** to exit. Without a tray host, closing exits normally. |

## Privacy and permissions

Optime requires no account and includes no telemetry. Inference connections are limited to loopback. The server receives the prompt and relevant context, including selected files, instructions and memory. A local server can itself forward data elsewhere.

- **Files** are opt-in. Under **Advanced → Permissions**, grant only dedicated folders you trust. Read access can expose file contents to the model. Write access permits supported text changes, including some changes without a separate prompt. Review configuration edits carefully. Revisions for edits are stored in `file-revisions/`. Project sources and attachments do not grant directory access.
- **Startup files** are included automatically when configured. Preview them before chatting. Untrusted instructions in documents or tool results can influence model behavior.
- **Web access** starts off. Enable it for public page requests. Search also requires a SearXNG JSON endpoint ending in `/search` over public HTTPS or local loopback HTTP. Review outgoing URLs and queries. **Allow all in this chat** lasts until revoked or the app closes. External services can see requests.
- **Memory** can be disabled. Use `[private]` to suppress memory retrieval and maintenance for a turn. Chat history, attachments, logs and backups can still retain the content. Secret detection is imperfect.
- **Storage** is local and unencrypted. The default profile is `$XDG_DATA_HOME/LlmUi`, normally `~/.local/share/LlmUi`. The legacy name preserves library and desktop compatibility. Keep exported prompts, request metadata and backups private.

Use **Library & backups** for a consistent SQLite snapshot. Preserve custom themes and workspace settings separately. Restore only trusted backups into an empty library and verify the result before retiring the original. Conversation exports use JSON. Import supports Codex JSONL transcripts, including gzip and Zstandard compression.

## Limitations

Optime runs one generation at a time. Tool calling, reasoning, token counts and timing information depend on the backend and model. Memory estimates cannot guarantee a successful load. Another running llama-server can block managed startup. Connect to it instead if appropriate. Crash recovery may require checking for an existing server. Document analysis accepts text, with no built-in PDF extraction or OCR. Review answers and generated edits before relying on them.

## Development

Use the [v1.3 source](https://github.com/Reason7322/Optime/tree/v1.3) for the matching release. The reference environment is Fedora 45 x86-64 with Python 3.15, PySide6 and Shiboken6 6.12, Qt Quick Controls Basic, Qt Quick Dialogs, Qt SVG and Qt Test. Wayland integration requires the Qt Wayland plugins. From the repository root, run

```sh
mkdir -p build
python3 -B main.py --library "$PWD/build/trial"
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software python3 -B -m unittest discover
```

Tests use disposable data and loopback HTTP fixtures. The Fedora packaging script expects the distribution's Python and Qt directory layout, Bash, RPM, rsync, coreutils and a compatible Type 2 x86-64 appimagetool with bundled mksquashfs and desktop-file-validate. It checks the tool digest before extraction. For another trusted tool build, set `APPIMAGETOOL_SHA256` to an independently verified digest.

```sh
APPIMAGETOOL=/absolute/path/to/appimagetool-x86_64.AppImage bash packaging/build.sh
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
  OPTIME_LLAMA_SERVER="$PWD/packaging/mock-server" \
  dist/Optime-x86_64.AppImage --appimage-extract-and-run --smoke "$PWD/build/smoke-$$"
```

The smoke fixture advertises sample capabilities and cannot run inference. Screenshots above come from disposable test data. Report bugs with the Optime version, distribution, desktop session and reproduction steps. Remove personal data from logs and screenshots.

### AI-assisted development

Reason develops Optime with substantial assistance from OpenAI Codex and Qwen for implementation, debugging, testing and documentation. Reason directs the project and makes final acceptance and release decisions.

## License

Optime's own code is available under the [MIT License](LICENSE). [IBM Plex](fonts/README.md) is distributed under the SIL Open Font License 1.1. Third-party components retain their own licenses. Extract the AppImage with `--appimage-extract` to inspect the package inventory and notices in `squashfs-root/usr/share/licenses/`.
