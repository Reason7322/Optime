# Bundled fonts

IBM Plex Sans and IBM Plex Mono, SIL Open Font License 1.1.

- Source: https://github.com/IBM/plex releases `@ibm/plex-sans@1.3.6` and
  `@ibm/plex-mono@2.5.0` (complete TTF subsets).
- Licenses: LICENSE-IBMPlex-Sans.txt, LICENSE-IBMPlex-Mono.txt.
- Integrity: SHA256SUMS (recheck with `sha256sum -c SHA256SUMS`).

IBM Plex Sans carries conversation text and UI controls; IBM Plex Mono
carries code. Fonts are registered at startup by main.py via
QFontDatabase.addApplicationFont; appearance.py falls back to system
sans/mono families when a family is unavailable.
