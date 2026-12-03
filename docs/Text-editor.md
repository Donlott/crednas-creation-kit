# Text editor

Open **Tools → Text editor…** to edit existing message text: dialogue, support conversations, character names, item/skill descriptions and other MSBT messages. The text workspace can be used on its own or alongside your GameData project.

## Open and find text

- **Open folder…** accepts a language folder, a `Msg` folder, or a parent containing message banks. **Open file…** opens an individual `.msbt` or `.msbt.zst` bank. Compressed files take precedence when both forms exist.
- If you already loaded English names, that folder is offered automatically. The last text and comparison folders are remembered.
- Search across loaded banks by message ID, text, bank name or language. Narrow the source dropdown to one bank, or enable **Edited only**. Large results are paged in groups of 250.
- Select a message to edit it. The source bank, index and all label aliases are shown. Aliases pointing to one index share the edit.

For files outside a recognizable language folder, set the language code before opening them. `USen` is English; `JPja` is Japanese. A recognized language folder or `Msg` path supplies the code automatically.

## Edit text and preserve controls

Type in **Edited text**, then choose **Apply text**. Line breaks are ordinary editable newlines. Saving, exporting or closing the text window also applies a valid pending edit.

Engine controls appear as highlighted markers such as `⟦C0000⟧`. Keep every marker exactly once and in the original order; edit the words around them. The **Controls** tab identifies their group/type and original bytes. Missing, duplicated or reordered markers block saving/exporting that pending edit.

Control parameters and embedded control payloads are preserved as opaque bytes. This version edits the surrounding text; it does not provide a rich-text control-code authoring interface. Speaker/portrait commands, variable substitutions and other presentation choices may live inside those controls, message attributes or the surrounding event/script.

**Original** shows the unchanged source message. **Text preview** hides the markers for easy reading; it does not reproduce the game's fonts, layout, variable substitution or dialogue timing. **Reset message** restores the original text and controls.

Edited English messages update CCK's readable previews. Gameplay effects still come from the corresponding data or script: changing a skill's description does not change its effect.

## Japanese or another comparison language

Use **Compare folder…** to load a read-only second language. The **Comparison** tab matches the corresponding bank and message ID, rather than assuming both languages have the same row order. No translation is invented when a counterpart is absent.

To edit the other language, open that folder as a primary source with **Open folder…** and select its bank. Loading it only as a comparison never includes it in your exported mod.

## References

**Find references** searches the current values in loaded character/class/item/skill/event tables and loaded script documents. This can identify a name or description's users. It is not a complete usage map: unopened scripts and engine-generated message IDs can select messages without a direct stored reference.

## Projects and mod export

Use **Save project…**, **Open project…** and **Export mod…** in the text window. They share CCK's normal project/export system. **Open last project** also restores text-only projects. Keep the matching original message banks: saved projects record source fingerprints and remember their local paths.

Browsing does not add untouched banks to your project. Only banks you edit are registered, and only banks with current edits are written to the mod. Existing message IDs, indexes, label tables, attributes, unknown sections and control bytes are preserved. UTF-8 and UTF-16 little-endian banks are supported; edited banks export in Fortune's Weave's compressed `.msbt.zst` form under their language paths.

Existing text edits and CCK's generated skill/purchase text are merged when they use matching original banks. A source mismatch stops export. Re-exporting protects the loaded originals, refuses unrelated output files and creates no automatic backups. Resetting all edits in a previously exported text bank removes only CCK's unchanged, fingerprint-matched output for it; other generated content can keep that bank in the mod.

New message creation, bulk replacement, full speaker/portrait editing and in-game layout validation are not included in this version. Adding longer text may require an in-game layout check.

[Guide home](Home.md)
