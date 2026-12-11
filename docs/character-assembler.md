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

### Move the garment back above the skin: Push Out

**Push Out** (under **Bind to Body**, below the Penetration Report) moves the vertices of your
meshes that go under the skin back above it, and their neighbours with them, in one step. It
measures them as the Penetration Report does.

1. **Select your meshes**, in **Object Mode**. Each one is either bound to the rig with Bind to Body
   (its Armature modifier is the only modifier on in the viewport), or not bound at all (no modifier
   on, and Frame Range off).
2. **Click Push Out** and choose the options:
   - **Rig**: the character's armature, as for the report.
   - **Frame Range**: push each vertex out at the frame of the range where it is deepest. Off: the
     current frame only, as it shows, changes you haven't keyed included.
   - **Gap (mm)**: how far above the skin a pushed vertex goes (1 mm by default).
   - **Falloff (Rings)**: how many rings of neighbours, along the mesh's edges, move with it, less
     and less (3 by default; 0 moves only the vertices under the skin).
   - **Protect**: a vertex group whose vertices never move (a waistband, a seam). Blank: none. A
     vertex with a weight above 0 in it, at the current frame or, over a range, at any frame of the
     range, is protected; keyed weights are read at each of those frames.
3. **Click OK.** The status bar says how many vertices moved, the largest move, and what is still
   under the skin: vertices pushed but still under at another frame, vertices newly under, and
   protected ones. It warns when a vertex moved more than 10 mm: check the mesh in other poses.

Each vertex is moved along the skin's normal at its nearest point, measured again, up to four times,
until it is the gap above the skin. Where it can't get there (a fold where the skin faces itself),
it keeps the best place it found, or stays where it is if none is better. Push Out then measures the
mesh as Blender shows it: a vertex that ended no better than it started, or a neighbour that went
under the skin, is given back its place, and the others are moved again. Over a range, a vertex is
moved for its deepest frame only, so it may still be under the skin at another frame: the status bar
says so.

Push Out changes only your meshes' vertices, in one undo step (**Ctrl+Z** gives them back). It
rebuilds the report on the armature (`mfb_penetration_report`) from a new measurement, and a mesh
that carries the report's colour attribute gets it refreshed (red at 5 mm). The skin, the rig, the
frame, the pose and your other colour attributes are left as they were.

For now, Push Out supports plain linear skinning. It refuses, and changes nothing, when a mesh has
another modifier on in the viewport (Subdivision, Smooth…), a second Armature, an Armature on
another rig (the head rig of a character with separate skeletons included), Preserve Volume, Bone
Envelopes, bones with B-Bone segments or Multiply Vertex Group by Envelope, shape keys, vertex
positions that are animated or driven (other keyed attributes and weights are fine), or a mesh
shared with other objects, or a mesh whose shape a driver reads (its vertices, its dimensions, the
report's colours; a driver reading only its location or rotation, its weights, a layer Push Out
doesn't write or a texture space set by hand is fine, as is a muted driver). It also refuses when
animation holds the report's colour attribute. It refuses too when the skin, the rig or the mesh
follows a driver that reads the Penetration Report, which it writes again; other readers of the
report (a material, a light) are fine. Once it has written the report, it shows every sampled frame
again, and gives everything back if the skin, the rig or the mesh changed there, or at the frame
shown. It also gives everything back if, once written, the mesh, the skin or the rig doesn't show as
Push Out expects.

What follows your mesh in Blender follows the push, as it follows any edit: an object parented to
its vertices, another object's Shrinkwrap or constraint on it, Geometry Nodes that take its
geometry. Push Out asks Blender what follows the mesh, and refuses if the skin or the rig is among
it, whatever the link does (a bone constrained to an object parented to the mesh's vertices, even at
another frame only; a modifier on the skin that points at the mesh, even off or for its location
only: remove the link to push, or make the skin follow the mesh's location with a constraint, which
is fine), or if a driver reads the shape an object that follows shows. What Blender itself doesn't
link to the mesh or to the report isn't seen: a driver whose Python expression reaches them by
itself, or one that reads the mesh through another object (`parent.data`), may still change after
Push Out. The character's own meshes (any LOD) are left alone even when selected.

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
- **"… not coloured"** or **"… its colours aren't changed".** A modifier may change or reorder the
  mesh's vertices (turn it off in the viewport to colour the mesh), or the mesh shares its data with
  other objects (make it single user: **Object → Relations → Make Single User**).
- **"… may change or reorder its vertices from frame to frame".** Over a range, turn off in the
  viewport the modifiers that aren't deformers, or check one frame at a time.
- **Push Out: "… on in the viewport: Push Out supports one Armature modifier on the rig and no
  other".** Turn the other modifiers off in the viewport (their screen icon), or apply them. A
  modifier that animation turns on within the range counts.
- **Push Out: "… uses Preserve Volume", "… bones with B-Bone segments…", "… has shape keys".** Push
  Out supports plain linear skinning for now: turn Preserve Volume off, set the bones' B-Bone
  segments to 1, or apply the shape keys.
- **Push Out: "… is bound to the head rig".** A character assembled with separate skeletons: bind
  the mesh to the body rig, or assemble with **Combine Skeletons**.
- **Push Out: "… has no Armature modifier on: over a frame range…".** Bind the mesh with Bind to
  Body, or turn **Frame Range** off to push it out as it shows.
- **Push Out: "… doesn't show where its skinning puts it".** Something other than its Armature
  modifier and its object's transform moves the mesh's vertices: Push Out can't carry the move back
  to the mesh.
- **Push Out: "… short of the gap" or "… skipped".** The skin faces itself there (between the arm
  and the body at a bent elbow, between two fingers), or the pose folds the mesh so much that a move
  can't be carried back. Lower the gap, or fix those vertices by hand in Sculpt Mode.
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
