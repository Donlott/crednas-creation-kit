# Dialogue and text editor

Open **Tools → Text editor…** to edit conversations, their speakers and attached scene commands, as well as character names, item/skill descriptions and other MSBT messages. The workspace can be used on its own or alongside your GameData project.

## Open and find text

- **Open folder…** accepts a language folder, a `Msg` folder, or a parent containing message banks. **Open file…** opens an individual `.msbt` or `.msbt.zst` bank. Compressed files take precedence when both forms exist.
- If you already loaded English names, that folder is offered automatically. The last text and comparison folders are remembered.
- Search across loaded banks by message ID, text, bank name or language. Narrow the source dropdown to one bank, or enable **Edited only**. Large results are paged in groups of 250.
- Select a message to edit it. The source bank, index and all label aliases are shown. Aliases pointing to one index share the edit.
- The results include the speaker. Searches also find speaker names, native actor IDs and attached commands. **Edited only** includes speaker/command changes even when the words did not change.

For files outside a recognizable language folder, set the language code before opening them. `USen` is English; `JPja` is Japanese. A recognized language folder or `Msg` path supplies the code automatically.

## Read and edit a conversation

The **Dialogue** tab groups lines by their message-label family. Choose a scene or **All bank messages**, then click a line or use **‹ Line / Line ›**. The conversation list shows speakers, dialogue and the number of attached command rows. This is source-bank order, not a reconstruction of branching gameplay: conditions and jumps can change which lines run.

**Speaker / actor ID**, **Displayed name override**, **Expression / reaction** and **Appearance** edit the actual stored attributes. English actor names are resolved from the loaded character table and name messages, or a nearby original `GameData/Person.bin`. Unresolved IDs remain visible. A blank speaker is shown as **Unspecified**; CCK does not invent a narrator or inherit a previous speaker. Changing an actor does not automatically rewrite their motions, voice cues or other scene actors.

### Scene, sound and expression commands

- **Commands** shows the attached `Event` and `Sound` streams with their original line numbers. Recognised commands receive readable action labels, including motion/expression, visibility, look-at, camera, waits, fades and sound/music playback. Actor names and recognised expressions are translated for display; their native IDs are saved.
- Select a command to see its native source line. Recognised simple calls also show argument boxes, such as **Actor**, **Expression**, **Motion**, **Cue** or **Fade**. **Use arguments** updates that row. Alternatively edit its source line and choose **Set command**.
- **Add…** appends a native command template to the chosen stream. Fill its arguments before applying the dialogue. **Remove** clears the selected command row. Use **Raw commands** for moving commands or editing complex/unrecognised syntax.
- Unknown commands, comments, blank arguments and `*` markers remain available in the raw source. CCK does not execute or silently discard them. Complex nested/quoted calls stay in the raw editor rather than being split into misleading argument boxes.

The two command streams are displayed separately in field order. Their relative timing, `*` markers and exact runtime effects are controlled by the game. This is an editor, not an animation/audio player or a scene emulator. Commands in separate compiled scripts remain in the [script editor](Scripts.md).

**Conditions & other fields** exposes the remaining stored attributes, including conditions, jump targets, reaction voice and lip sync when present. Keeping the original `Msg.msbp` beside a message bank supplies readable enum choices automatically; without it, enum values remain editable byte numbers. Fields stripped from a bank are not created. Unrecognised attribute layouts stay read-only while ordinary text editing remains available.

Choose **Apply dialogue** to keep the current words and attribute edits in the project. Changing lines, saving, exporting or closing also applies a valid pending edit. Invalid text markers or attribute values block that action without partially applying other fields. **Reset message** restores both the words and attached attributes.

## Edit text and preserve inline controls

Type in **Edited text**, then choose **Apply dialogue**. Line breaks are ordinary editable newlines.

Engine controls appear as highlighted markers such as `⟦C0000⟧`. Keep every marker exactly once and in the original order; edit the words around them. The **Controls** tab identifies their group/type and original bytes. Missing, duplicated or reordered markers block saving/exporting that pending edit.

Inline control parameters and embedded control payloads remain protected bytes. These formatting/substitution controls are separate from the editable speaker, scene and sound attributes in **Dialogue**. The editor does not guess the meaning of unknown inline controls.

**Original** shows the unchanged source message. **Text preview** hides the markers for easy reading; it does not reproduce the game's fonts, layout, variable substitution or dialogue timing.

Edited English messages update CCK's readable previews. Gameplay effects still come from the corresponding data or script: changing a skill's description does not change its effect.

## Japanese or another comparison language

Use **Compare folder…** to load a read-only second language. The **Comparison** tab matches the corresponding bank and message ID, rather than assuming both languages have the same row order. No translation is invented when a counterpart is absent.

To edit the other language, open that folder as a primary source with **Open folder…** and select its bank. Loading it only as a comparison never includes it in your exported mod.

## References

**Find references** searches the current values in loaded character/class/item/skill/event tables and loaded script documents. This can identify a name or description's users. It is not a complete usage map: unopened scripts and engine-generated message IDs can select messages without a direct stored reference.

## Projects and mod export

Use **Save project…**, **Open project…** and **Export mod…** in the text window. They share CCK's normal project/export system. **Open last project** also restores text-only projects. Keep the matching original message banks: saved projects record source fingerprints and remember their local paths.

Browsing does not add untouched banks to your project. Only banks you edit are registered, and only banks with current edits are written to the mod. Existing message IDs, indexes, labels, unknown sections, inline control bytes and untouched attributes are preserved. Editing an attribute appends its new string and redirects only that row's pointer; shared source strings are never overwritten. Attribute-only edits leave the text section byte-for-byte unchanged. UTF-8 and UTF-16 little-endian banks are supported; edited banks export in Fortune's Weave's compressed `.msbt.zst` form under their language paths.

Old text-only projects still load. Projects containing dialogue-attribute changes use `fw-message-edits-v2` and require this dialogue-capable version of CCK; older versions refuse that format instead of silently dropping speaker/command edits.

Existing text edits and CCK's generated skill/purchase text are merged when they use matching original banks. A source mismatch stops export. Re-exporting protects the loaded originals, refuses unrelated output files and creates no automatic backups. Resetting all edits in a previously exported text bank removes only CCK's unchanged, fingerprint-matched output for it; other generated content can keep that bank in the mod.

New message creation, automatic voice reassignment, full scene simulation and in-game layout validation are not included. Changes to dialogue length, speakers, commands, conditions or jumps need an in-game check. No game files or message schemas are bundled with CCK.

[Guide home](Home.md)
