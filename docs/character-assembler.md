# Character Assembler

*Part of the [MetaHuman for Blender guide](HOW_TO_USE.md). Next: [Face Rig](face-rig.md).*

The Character Assembler brings a MetaHuman into Blender: it builds the rig, the meshes and the
materials from the character's DNA files. It reads files in either handedness: those Unreal exports
from an assembled MetaHuman declare left-handed axes (`left, down, front`), and are written back
that way when you export or edit them. Files Unreal exports with its Default axes (`left, front,
up`, with their own rotation signs) are read too.

**Open it:** in the 3D Viewport press <kbd>N</kbd>, open the **MetaHuman** tab and expand
**Character Assembler**. Or use the **MetaHuman** menu in the top bar → **Character Assembler**,
which opens it as a floating panel. Work in **Object Mode**.

![The Character Assembler with numbered steps: 1 the MetaHumans Directory, 2 the character's picture, 3 Head, Body, Textures and Combine Skeletons, 4 Advanced, 5 Assemble](images/howto/steps/assembler.jpg)

## Build a character, step by step

1. **Set the MetaHumans Directory** to the folder that holds your exported characters, one folder
   per character. Blender remembers it between sessions. A single character's folder works too.
2. **Click the character's picture.** Type in **Filter** to narrow a long list, and click the
   refresh button next to it (**Refresh Characters**) after you add a new export.
3. **Choose what to build:**
   - **Head** and **Body**: one or both halves.
   - **Textures**: materials with the character's maps, including the wrinkle maps.
   - **Combine Skeletons**: one armature for head and body. With it off you get two armatures,
     `<name>_head_rig` and `<name>_body_rig`, and the head follows the body.
     **Turn it on if you plan to use [Export to Unreal](export-to-unreal.md):** with two
     armatures, Export to Unreal finds only the body.
4. **Open Advanced** if you need more control:
   - Set the DNA and texture paths by hand, or use **Load MetaHuman Folder**.
   - Choose the name, which LODs to build, and single meshes.
   - Switch blend shapes, the face board, materials or the light rig on or off.
   - Build into a new scene, or choose the scene units.
5. **Click Assemble.** The status bar says *Assembled &lt;name&gt;: &lt;N&gt; meshes in &lt;t&gt;s*.

> **Tip:** save your .blend file before you edit the character with the Expression Editor or the
> Pose Editor. Their changes go into a working copy of the DNA next to the .blend file; with an
> unsaved file it lands in Blender's temporary folder.

## What you get

- **The armature:** the face joints are in a hidden bone collection called *Face Joints*.
- **The meshes:** with shape keys and skin weights.
- **Materials:** with wrinkle maps.
- **The face board and eye aim controls.**
- **A live rig:** RigLogic drives the face and body, including the correctives and twist joints,
  so the character moves the way it does in Unreal.

## Dress the character: Bind to Body

**Bind to Body** skins your own meshes (clothes, hair cards or shells, jewellery) to an assembled
character's rig, with the skin weights of its body. Open **Bind to Body** under **Character
Assembler**. Work in **Object Mode**, on a character assembled with its body.

1. **Place your meshes on the character at rest**, as they should sit on the body: they are
   bound where they stand.
2. **Select them**, then the character's rig last if the file holds more than one character.
3. **Click Bind to Body** and choose the options:
   - **Rig**: the character's armature.
   - **Copy From Head Too**: vertices nearer the head than the body take the head's weights,
     face joints included (a mask, a beard). It needs a character assembled with
     **Combine Skeletons**.
   - **Hair**: which vertices follow the `head` joint above the neck: none, the vertices of a
     vertex group (**Hair Group**, `hair` by default, by its weight), or the whole selected
     meshes. **Band Start** and **Band End** place the hand-over along the neck, from 0 at
     `neck_01` to 1 at `head`: below the start, hair keeps the body's weights; above the end, it
     follows the head joint only. The band follows the joints, so it fits any character's size.
   - **Influences per Vertex**: the joints kept per vertex, the largest weights first, then
     scaled to add up to 1. **0** uses the body DNA's limit (12 for Epic's archetype).
   - **Hide Body**: hide the body under the clothes, in the viewport and in renders.
4. **Click OK.** The status bar says how many meshes and vertices were bound. Pose the
   character to check that they follow.

Each vertex takes the weights of the nearest point on the body, blended over the triangle it
lands in, where the mesh's shape keys put it. Your meshes are parented to the rig where they stand.
A mesh that already has an **Armature** modifier keeps it where it is in its stack, set to the rig
and to deform the whole mesh; otherwise a new one goes first in the stack. Their vertex groups named
after a joint are replaced; other vertex groups (such as `hair`) stay. The face rig leaves the shape
keys of bound meshes alone.
The character's own meshes are never changed, and a hidden body stays in the rig:
**Export to Unreal** still writes it. Run Bind to Body again after you move or reshape a mesh.

## If something doesn't work

- **Assemble is greyed out.** Switch to Object Mode, and make sure **Head** or **Body** is ticked
  with a DNA file found for it. The tick boxes stay greyed out while their file is missing.
- **"No MetaHumans in this folder".** The directory must hold the character folders directly
  (`MetaHumans/Melanie/head.dna`), not deeper. Each character folder needs a `.dna` file or an
  `ExportManifest.json` at its top level.
- **"&lt;file&gt; looks like a body DNA, not a head DNA"** (or the other way round). A file is in the
  wrong slot: open **Advanced** and swap the Head DNA and Body DNA paths.
- **"… is not a DNA file"** or **"… uses DNA file version …; only 2.2 to 2.5 are supported".**
  Export the character again from MetaHuman Creator with *Export to DCC* (UE 5.6 or newer).
- **"… stores its joint rotations in another order".** The file was imported in Unreal with a
  rotation order other than XYZ. Import the .dna again in Unreal, choose *MetaHuman Assembly
  Compatible* (Left, Down, Front), and export the DNA asset again.
- **"… declares left-handed axes and its … use a joint quaternion directly".** The file reads a
  joint's rotation somewhere the add-on can't convert to right-handed axes (MetaHuman files don't).
  Use the right-handed source DNA (MetaHuman Creator's *Export to DCC*), or remove that connection
  before exporting from Unreal.
- **"… give the joints they share other axes".** The neck joints that the head and the body share
  have other local axes in one file than in the other, for example a head exported with Unreal's
  Default axes beside a MetaHuman body. Export both with the same axes. A left-handed head in
  MetaHuman axes (`left, down, front`) on a right-handed body is fine.
- **The character's picture is missing.** The gallery uses `<name>.png`, `<folder>.png`,
  `thumbnail.png` or `preview.png` from the character folder; the character still builds without one.
- **Bind to Body is greyed out.** Switch to Object Mode, select your meshes, and assemble the
  character with its body. The character's own meshes can't be bound.
- **"&lt;mesh&gt; shares its mesh with …".** Another object, selected or not, uses the same mesh
  data, which holds one set of weights: make it single user (**Object → Relations → Make Single
  User**).
- **A mesh is refused before anything changes.** Nothing is changed until every selected mesh can
  be bound. Fix what the status bar names, then bind again:
  - *has a Mirror modifier*: apply it, so each side takes the weights of its own side of the body;
  - *has 2 active Armature modifiers*: keep one on, or remove the others;
  - *is moved by object constraints*: apply them (**Object → Constraint → Apply**) or turn them off;
  - *has absolute shape keys*: Bind to Body reads relative shape keys only;
  - *shape keys … are masked by vertex groups named after joints*: rename those groups, since
    binding replaces the groups named after joints;
  - *has a scale of zero*: fix the mesh's or the rig's scale.
- **A glove or a shoe moves with the wrong finger or toe.** A vertex between two fingers or toes
  can be nearer the next one, and takes its weights (the body's toes touch). Paint those vertices
  by hand in Weight Paint.
- **Hair stretches at the neck, or a collar turns with the head.** Move **Band Start** and
  **Band End**, or mark only the hair with a vertex group (**Hair: Vertex Group**).

Next, animate the face with the [Face Rig](face-rig.md).
