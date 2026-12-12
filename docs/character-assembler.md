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

### Check where the skin shows through: Penetration Report

**Penetration Report** (under **Bind to Body**) finds the vertices of your meshes that go under
the character's skin, at the current frame or over a range of frames. The skin is the character's
LOD 0 body mesh and LOD 0 head mesh (on the same rig, or on the head rig with separate skeletons),
hidden or not.

1. **Select your meshes** (the ones you bound, or any others, a copy of the body too), in
   **Object Mode**.
2. **Click Penetration Report** and choose the options:
   - **Rig**: the character's armature (the active one, the only one in the scene, or the one your
     meshes are bound to).
   - **Frame Range**: check each frame from **Start** to **End**, every **Step** frames, as the
     animation poses it. It starts on the frame range of the rig's action, or of the scene. Off: the
     current frame only, as it shows, changes you haven't keyed included.
   - **Count Crossing Faces**: also count the faces of your meshes that cut through the skin with
     none of their vertices under it.
   - **Colour the Garments** and **Red At (mm)**: colour each mesh at the worst frame, in an
     `MFB Penetration` colour attribute. Blue-grey is above the skin, yellow to red is under it (red
     at Red At and deeper), magenta is ambiguous. Show it with **Viewport Shading → Color →
     Attribute**.
3. **Click OK.** The status bar says how many vertices go under the skin, the deepest one (its
   mesh, its vertex number and its depth in mm), the frame where it is deepest, and the skin meshes
   it checked against. The same figures are stored on the armature, as `mfb_penetration_report`.

Each vertex is measured, as the meshes show at that frame (pose, shape keys, modifiers), to the
nearest point of the skin's surface: under the skin when it lies on the inner side of the skin
there, deeper than 0.01 mm. The head and the body meet at the neck, where they make one closed
skin. Where the skin has an open edge (the body's neck without the head, or a neck seam an edit
moved), a vertex nearest that edge could be on either side: it is counted as **ambiguous**, never
as under the skin. The report gives back the frame, every value the animation writes (with your
changes that aren't keyed), and the skin's visibility.

The character's own LOD 0 body and head stay the skin even when selected: the Character Assembler
records them on the rig. A copy of them (Shift+D) can be checked as a garment. A character assembled
with an earlier version has no such record: with copies of its body or head on the rig, the report
can't tell them from the original and refuses.

A modifier that isn't a deformer (Subdivision, Triangulate, Geometry Nodes…), on in the viewport,
may add, remove or reorder a mesh's vertices. At the current frame, such a mesh is measured as it
shows (its vertex numbers are those of that mesh) and not coloured. Over a range it is refused,
since a vertex number must mean one vertex at every frame. A mesh that shares its data with other
objects isn't coloured either. The report's colour attribute (**MFB Penetration**, or
**MFB Penetration.001** when you already have one of that name) is a diagnostic: it stays the
report's even if you paint over it or edit the mesh, the next report replaces it, and **Export to
Unreal** leaves it out. Don't paint in it: add a colour attribute of your own, under another name,
which the report never touches and which still goes to Unreal. The report keeps the name it used: a
point colour attribute you make under that name is the report's too. To give that name back, run
the report with **Colours** off.

### Hide the skin under an outfit: Find Covered Skin

However well an outfit fits, some movement ends up pushing the skin through it. Unreal can remove the
body's skin where the clothes hide it, and needs a mask to know where. **Find Covered Skin** (under
**Bind to Body**) marks that skin, and [Export to Unreal](export-to-unreal.md#hide-the-skin-under-the-clothes)
writes the mask from the mark.

1. **Dress the character in the whole outfit** with [Bind to Body](#dress-the-character-bind-to-body),
   and put the character in its rest pose.
2. **Select every garment of the outfit that hides the skin**, in **Object Mode**: skin is marked under
   the selected garments only. Leave out see-through garments: the tool reads the shape of a mesh, not
   its material, so the skin that shows through lace, mesh or a cutout texture would be marked too.
3. **Click Find Covered Skin** and choose the options:
   - **Rig**: the character's armature.
   - **Max Distance**: how far from the skin a garment still covers it. Raise it for loose clothes.
   - **Start Depth**: a tight garment that goes under the skin by less than this still covers it.
   - **Margin**: the band of skin kept along the garments' edges. The mark fades in across it.
   - **Replace** (when the body is already marked): delete the vertex group of the earlier mark, with
     the corrections painted in it. Off: it stays. It is for the character the dialog opened on: if you
     change **Rig**, the box goes away. To replace the other character's mark, cancel, make its rig the
     active object and open the dialog again.
4. **Click OK.** The status bar says how many vertices are marked. The mark is a vertex group of the
   LOD 0 body, **MFB Hidden Skin**: 1 is hidden, 0 stays.
5. **Check the mark, and correct it.** Select the body, switch to **Weight Paint** and pick that
   group. Then pose the character and look at the cuffs, the neckline and the waist: skin that a
   movement uncovers must not be marked, or Unreal will show a hole there. Neither must skin that shows
   through a see-through part of a garment. Paint it to 0, or run the tool again with a larger
   **Margin**.

A spot of skin is covered when a garment stands in front of it and all around it, up to 60° from
straight out. So the skin just inside an open sleeve stays, and so does the skin under a skirt that
doesn't close around each leg. The body can close the view on the sides too, in a fold of the skin. A
garment counts for the skin it is worn on only: a hand resting on the trousers isn't marked.

The tool reads the garments in the current pose, as **Export to Unreal** writes them: the rig moves
them, their other modifiers (Mirror, Subdivision, Solidify…) are left out, and their shape keys are
at 0. The status bar names the garments where that makes a difference: apply a modifier to have it
count. The skin along the body's open neck always stays.

Run the tool again after you move or reshape a garment, or for another outfit: one body holds one
mark, the latest. Unless you tick **Replace**, the vertex group of the earlier mark stays, with your
corrections, and the new mark takes the next free name (**MFB Hidden Skin.001**), which the status bar
gives. Delete the earlier group yourself if you no longer need it. Deleting or renaming the mark's own
group removes the mark. The export finds the mark by that name, so don't give it to a group of your
own: it would be used as the mark. When the group isn't as the tool left it, the export says so beside
the mask's name.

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
- **The Penetration Report counts vertices at the toes or between the fingers.** The body's toes
  touch at rest, so a mesh that follows the skin closely there is under the next toe. Look at the
  colours: what counts is where the skin shows through your garment.
- **The Penetration Report finds little at a bent elbow or knee.** A mesh bound with Bind to Body
  follows the skin, so it stays above the skin nearest to it even where the arm folds into itself.
  Faces that cut through the skin with no vertex under it are counted apart: keep **Count Crossing
  Faces** on.
- **"… vertices are nearest an open edge of the skin".** The rig has no head mesh (assemble with
  **Combine Skeletons**), or the head's neck no longer meets the body's (an edit of one of them
  alone). Those vertices are left out of the count.
- **Find Covered Skin refuses.** Nothing is changed. Fix what the status bar names, then run it again:
  - *isn't skinned to …* or *has no weight on the exported bones*: bind the garment with Bind to Body.
    It must follow the body in Unreal, or the skin it hid would be a hole;
  - *isn't in the view layer*: tick its collection in the Outliner;
  - *isn't evaluated in the view layer*: turn off its **Disable in Viewports** in the Outliner;
  - *shares its mesh with other objects*: make the body single user (**Object → Relations → Make
    Single User**);
  - *its modifiers change or reorder its vertices*: turn those modifiers of the body off.
- **Find Covered Skin leaves patches of skin under a garment.** The garment is farther than **Max
  Distance** there, crosses itself, or goes deeper under the skin than **Start Depth**. Raise them, or
  paint the patches to 1.
- **"… not coloured"** or **"… its colours aren't changed".** A modifier may change or reorder the
  mesh's vertices (turn it off in the viewport to colour the mesh), or the mesh shares its data with
  other objects (make it single user: **Object → Relations → Make Single User**).
- **"… may change or reorder its vertices from frame to frame".** Over a range, turn off in the
  viewport the modifiers that aren't deformers, or check one frame at a time.
- **"The character has no LOD 0 … mesh".** Assemble the character with LOD 0.
- **"The character's skin can't be found".** The LOD 0 body or head that the Character Assembler
  built was taken off the rig, moved out of its LOD 0 collection, or deleted. The report never takes
  another mesh in its place: parent it to the rig again, in its LOD 0 collection, or assemble the
  character again.
- **"… are all LOD 0 body meshes of the character, and this rig doesn't record which is its
  own".** The character was assembled with an earlier version: delete the copies of the body or
  head, or take them off the rig (**Object → Parent → Clear Parent**), or assemble it again.
- **"… isn't in the view layer".** Include the collection that holds the mesh or the rig's body
  (its checkbox in the Outliner).
- **Hair stretches at the neck, or a collar turns with the head.** Move **Band Start** and
  **Band End**, or mark only the hair with a vertex group (**Hair: Vertex Group**).

Next, animate the face with the [Face Rig](face-rig.md).
