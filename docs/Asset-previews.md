# AID visual previews

Open **Module → AIDs**, select an AID and choose **Visual preview**. This read-only view connects the appearance references to your own model, portrait and voice assets.

## First use

1. Choose **Locate assets…** and select your extracted `romfs` folder, or its parent. The asset folder is remembered locally. The small reference tables alone do not contain the visual/audio files.
2. Select the body, head, hair, portrait and voice IDs to inspect. Suggested values come from the AID's references. Leave a component blank to omit it.
3. Use **Referenced alternatives** to inspect class/outfit/story references. Select a row and choose **Use components from selected row** to fill its available IDs. Other selected components remain as they were.
4. Choose English or Japanese voices. Optionally enter a **Clip filter**, such as `LevelUp` or `Damage`, to choose which matching files are prepared. Turn off voice preparation for a faster visual preview.
5. Choose **Open visual viewer**. CCK prepares the selected assets in the background and opens a self-contained local browser page. No web server or internet connection is required by that page.

These are component candidates, not a simulation of the game's condition engine. CCK does not decide which class, costume, story flag or side-file override is active. Raw model-part modifiers are listed but not automatically applied.

## Controls and associated data

- **3D model:** drag to rotate, scroll to zoom, Shift-drag to pan. **Frame model** restores the camera. Toggle textures or wireframe as needed.
- **Model parts:** show/hide individual meshes. Shadow proxy meshes start hidden.
- **Associated model data:** inspect mesh/bone counts, bone names, material parameters and texture references.
- **Portrait:** displays the default skin's static setup pose, assembled from atlas regions and weighted meshes.
- **Voice clips:** filter the prepared exact voice-set matches and select a clip to play. Each preview includes at most 100 clips or 32 MiB of converted audio, whichever comes first. If matching files were omitted, use CCK's **Clip filter** before opening another preview to reach other clips.

IDs without files in the selected asset folder remain valid references; they simply cannot be previewed. One missing component does not prevent other supported components from opening.

## Linux / Python source setup

The normal editor, untextured models and voice playback use the existing Python setup. Decoding compressed textures and portraits additionally requires `texture2ddecoder`.

On Pop!_OS/Ubuntu, ensure Python's Tk and virtual-environment support are installed:

```sh
sudo apt install python3-tk python3-venv libzstd1
```

From the CCK application folder, run:

```sh
bash install.sh --with-previews
```

This installs the pinned preview decoder in a local `.venv` and makes the desktop shortcut use it. It does not change system Python packages. You can also launch directly with:

```sh
.venv/bin/python fw_editor.py
```

Windows executables built with the viewer's updated build requirements bundle the texture decoder. Use a current browser with WebGL enabled on either platform.

## Coverage and limits

The first implementation supports the supplied FW 1.00 BFRES **9.x** model layout, MATB material metadata, single-layer 2D BNTX textures including Switch 2/Ounce tiling, Spine **4.1** default-skin setup portraits, and mono/stereo Nintendo Opus voice containers. Voice packets are rewrapped as Ogg Opus without transcoding.

Models are shown in their **static bind pose with basic materials**. The viewer does not reproduce game shaders, material color-mask effects, animation, physics, mounts, weapons or runtime attachments. Missing external textures use fallback material colors. Portrait constraints, special inheritance behavior, clipping attachments and animation timelines are not simulated; unsupported parts are reported. This is a visual inspection aid rather than a prediction of the final in-game appearance.

Preview generation never edits source assets, appearance rules or project data. Generated HTML contains the selected user assets, stays in temporary local files, and is excluded from mod exports and CCK distributions. CCK retains at most three generated pages during a session and removes them when the application closes. Do not expect an old preview URL to remain available after closing CCK.

## Format references

CCK's readers and renderer are independent implementations. Public format research used for cross-checking:

- [BfresLibrary](https://github.com/KillzXGaming/BfresLibrary) and [bfrespy](https://github.com/ranidspace/bfrespy): BFRES structure and independent readback comparisons.
- [ScarletNX Ounce surface notes](https://scarletnx.github.io/manual/snx/platforms/nx/ounce/surfaces.html): the Switch 2 GOB address-bit order, verified against the supplied textures.
- [Spine 4.1 binary reader](https://github.com/EsotericSoftware/spine-runtimes/blob/4.1/spine-cpp/spine-cpp/src/spine/SkeletonBinary.cpp): binary field layout; the Spine runtime itself is not bundled or executed.
- [vgmstream's Nintendo Opus reader](https://github.com/vgmstream/vgmstream/blob/master/src/meta/opus.c) and [RFC 6716](https://www.rfc-editor.org/rfc/rfc6716): container fields and Opus packet duration.
- [texture2ddecoder](https://github.com/K0lb3/texture2ddecoder): optional compressed-block decoder; its license is included in Windows bundles.

[AID browser](AIDs.md) · [Guide home](Home.md)
