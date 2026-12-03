# Compiled scripts

Open **Tools → Script editor…**, or use the corresponding button in **Events**. Select a script from your own data. The editor decodes supported compiled-script functions, instructions and constants; it does not recover the original source code.

Both entry points list compressed (`.bin.zst`) and uncompressed (`.bin`) scripts. When both versions of the same file are present, the compressed version is used.

## Supported edits

- **One string use:** select a `PGA` or `PshGPtr` instruction that references a string constant. Edit its text in **Selected value** and apply. The exporter creates a private constant for that instruction, so other uses of the shared value stay unchanged. This can change a character, appearance, flag or other text argument at one existing script location. The editor does not infer the argument's gameplay purpose.
- **String constants:** edit stored text with a live English/glossary preview. A constant can be shared by several instructions; its use list shows direct references within the selected script. Double-click a use to navigate to its instruction, or an instruction still using a shared string to open its constant. A private instruction string stays in its own editor.
- **Numeric literals:** edit supported 32/64-bit immediate values. Choose unsigned bits, signed integer or floating point. The original high-level numeric type cannot always be recovered, so select the interpretation appropriate to the command.
- **Conditions:** invert supported paired conditional branches while retaining their destination.
- **Calls:** choose another existing reference with a matching function signature. This preserves the supported call shape, not its gameplay meaning.

Other instructions remain read-only. Adding/removing instructions or functions, arbitrary jump destinations, new imports, signatures and stack-slot changes are unsupported. This is not a full source compiler.

## Save and verify

Apply the selected value or navigate with a valid pending value. Invalid input blocks the action. **Restore source value** resets the selection. Selected scripts join the normal project and export actions; their original compression and relative output paths are retained.

When invalid input blocks navigation, the highlight stays on the value being edited, or clears if that value is hidden by a filter or belongs to another pane. Applying or restoring a string also refreshes its visible instruction references. Inverting a condition keeps its branch destination visible.

For a private string edit, **Use shared constant** removes the override and reconnects that instruction to the current shared value, including any edits made in the String constants tab. Shared-constant use lists exclude private uses. Private character/class/item/skill IDs participate in the normal reference checks, and reference links reopen their exact instruction. Global-variable references remain read-only.

The scope is one bytecode reference. That instruction can run repeatedly or feed a value used elsewhere, so this does not guarantee that only one in-game event occurrence changes.

Projects containing private string edits use a v3 script subproject inside the normal suite project. Older editors cannot open those private edits. Repeated exports rebuild from the original source, so they do not accumulate extra constants. Private edits cannot overlap a reviewed tutorial replacement in the same function.

The writer rebuilds serialized strings and reparses edited payloads before export, checking the intended string/instruction changes. Unsupported layouts are rejected. Structural checks do not establish in-game correctness or show which commands will execute in a scene.

[Projects and export](Projects-and-export.md) · [Guide home](Home.md)
