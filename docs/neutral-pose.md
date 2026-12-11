# Neutral Pose

*Part of the [MetaHuman for Blender guide](HOW_TO_USE.md), Expression Editor. Previous: [Face Rig](face-rig.md). Next: [Expression Poses](expression-poses.md).*

The **Neutral Pose** tab of the Expression Editor changes the shape of the face at rest: a wider
jaw, a longer nose, fuller lips. Every expression is built on top of the neutral face, so the
expressions follow the new shape.

**Open it:** in the 3D Viewport press <kbd>N</kbd>, open the **MetaHuman** tab and expand
**Expression Editor**, or use the **MetaHuman** menu in the top bar → **Expression Editor**.
Save your .blend file first: your changes go into a working copy of the DNA next to it.

![The Expression Editor on its Neutral Pose tab with numbered steps: 1 the rig picker, 2 the tabs, 3 the mode menu, 4 Match Joints and Update Lower LODs, 5 Apply Neutral, 6 Preview Selected and Neutral](images/howto/steps/expr_neutral.jpg)

## Reshape the face, step by step

1. **Pick the character's rig** in the field at the top (`Melanie_rig`, or `<name>_head_rig`
   with separate skeletons), then click the refresh button at its right to fill the expression
   list. The folder button loads a head DNA file instead.
2. **Open the Neutral Pose tab.**
3. **Reshape the head.** Select the head mesh (`head_lod0_mesh`), switch to **Edit Mode** or
   **Sculpt Mode** in the mode menu, and change its **Basis** shape key: move vertices, or use the
   sculpt brushes. Keep the Basis as the active shape key. Then **go back to Object Mode**:
   Blender only stores Edit Mode changes when you leave it.
4. **Choose what follows the new shape:**
   - **Match Joints** (on by default) moves the face joints with the skin, so the rig still fits
     the face. See [how joints are matched](joints-matching.md#how-joints-are-matched). The joints
     the head shares with the body (spine, neck, head, clavicles, upper arms) never move: the body
     DNA has them too, and both files have to agree.
   - **Update Lower LODs** (on by default) carries the change to the lower levels of detail. Each
     vertex of a lower LOD moves by a blend of the four nearest LOD 0 vertices, weighted by how
     close they are.
   - **Keep Neck Seam** (on by default) keeps the head joined to the body. The head's open edge at
     the neck stays where the body's open edge is, at every LOD, and your change fades in over the
     2 cm next to it. The head mesh is given the same shape, so you see what the DNA gets. It works
     on a character assembled with its body; a head alone has no seam to keep.
5. **Click Apply Neutral.** The status line says how far the face moved and how many LODs and
   joints were updated.
6. **Check the result:** pick an expression in the list and click **Preview Selected** to see it
   on the new face, then **Neutral** to go back to rest.

**From a mesh:** to take the neutral from a scan wrapped to the head's topology, or from another
head with the same topology, pick it in the field next to **Neutral From Mesh** and click it,
instead of steps 3 and 5. The mesh becomes the head's Basis (the other shape keys move with it,
as in Edit Mode), then Apply Neutral runs, with steps 4 and 6 as above. It needs the head's LOD 0
vertex count, in the same vertex order, and is read as it shows, in world space. To calibrate a
whole face from scans, see [Calibrate a face from scans](expression-poses.md#calibrate-a-face-from-scans).

When you're done checking, click **Face Board** in the [Face Rig](face-rig.md) panel: the preview
buttons switch the face to Raw Attributes, so the board doesn't drive the face until you do.

## Measure the fit to a reference mesh

**Fit Report**, under Neutral From Mesh, tells how close the head is to another mesh: a head
conformed in MetaHuman Creator, a head wrapped by another tool, a scan. The reference can have
any topology.

1. **Pick the reference mesh** in the field next to **Fit Report**.
2. **Click Fit Report.** For each vertex of the face, from the forehead to under the chin and
   between the ears, it measures the distance to the nearest point of the reference's surface.
   The status line gives the median, the 90th percentile and the largest distance in mm, and the
   number of vertices measured. The armature keeps the last report (`mfb_fit_report`).
3. **See where the fit is off:** with **Colour the Head** on, the head shows the distances, blue
   at 0 mm to red at **Red At**. Set the viewport's **Solid** shading to **Color > Attribute** to
   see them. Vertices outside the region are grey.

The head is measured at its neutral (its Basis), whatever expression the face shows; the
reference as it shows, modifiers included. Both are read in world space, and the distances are in
mm whether the character was assembled in metres or in centimetres. The face region is defined on the head's UVs, which every MetaHuman head shares, so the
same vertices are measured on every character, whatever its size or placement, and after an
edit.

**Your own region:** click **Region to Vertex Group**. The head gets an `MFB Fit Region` vertex
group holding the face region; paint it in Weight Paint mode. While the group exists, the report
measures its vertices with a weight of 0.5 or more. Delete the group to go back to the face
region. The colours and the group stay out of [Export to Unreal](export-to-unreal.md) and the DNA.
A colour attribute of your own keeps its name and goes to Unreal as before.

## Things to keep in mind

- Move vertices, but don't add or delete them: the DNA keeps a fixed vertex count for every mesh.
- If you reshaped with **Match Joints** off, run [Joints Matching](joints-matching.md) once
  afterwards.
- The change goes into the working copy of the DNA next to your .blend file (`<name>_edit.dna`,
  numbered if that name is taken), which the live rig reads. **Save MetaHuman DNA** (under *Bookmarks, Animation and Files*) writes
  it to a DNA file of your own, and [Export to Unreal](export-to-unreal.md) takes it to Unreal.

## If something doesn't work

- **The buttons are greyed out** and the panel says *Load or pick an assembled head*. Pick the
  rig in the field at the top (step 1). Only a rig with a head works: the combined rig or the
  `_head_rig`.
- **"The neutral face has not changed".** You are still in Edit Mode (switch to Object Mode and
  click again), or you changed another shape key than **Basis**, or another mesh than
  `head_lod0_mesh`.
- **"… has N vertices, the head of … M"** (Neutral From Mesh). The mesh doesn't have the head's
  LOD 0 topology. A scan has to be wrapped to the head first, keeping its vertex order.
- **The expression list is empty.** Click the refresh button next to the rig picker.
- **"Pick a reference mesh…"**, **"… is the head itself"** or **"… has no faces"** (Fit
  Report). Pick another mesh than `head_lod0_mesh`, one with faces.
- **"… isn't in the view layer"** or **"… isn't evaluated in the view layer"** (Fit Report). The
  reference's or the head's collection is excluded (its checkbox in the Outliner is off), or the
  object is disabled in viewports (its monitor icon). Turn it back on, so the mesh is measured
  where it is and as it shows, modifiers included.
- **"… is in Edit Mode"** (Fit Report, Region to Vertex Group). Switch the head to Object Mode:
  Blender stores Edit Mode changes only when you leave it.
- **"… has 2 LOD 0 head meshes"**. A copy of the head is still parented to the rig: delete it, or
  unparent it (an unparented copy can be the reference).
- **The head shows no colours after Fit Report.** Set the viewport's Solid shading to **Color >
  Attribute**, or check that **Colour the Head** is on.
- **The Fit Report numbers are large where the reference has no surface** (inside the mouth,
  behind the eyelids): those vertices measure to whatever lies nearest. Leave them out by painting
  your own region.
- **The face board stopped moving the face.** Click **Face Board** in the Face Rig panel.
- **The neck changed back near the body.** That is **Keep Neck Seam**: the seam stays on the body.
  To move the neckline itself, turn it off. The body doesn't follow, so a warning says how far
  the seam ended up from the body.
- **"The neck seam is up to … cm off the body".** You applied with **Keep Neck Seam** off, and the
  head no longer meets the body at the neck. Turn it on and click **Apply Neutral** again (no need
  to sculpt anything) to put the seam back.
- **"Can't keep the neck seam: …".** The seam can't be found: a head or body mesh no longer has
  the vertex count of the DNA file the character was assembled from, that file is gone and the
  seam has moved since, or the body mesh covers the neck itself (a body DNA that includes the
  head). Turn off **Keep Neck Seam** to apply anyway; a warning then says the seam wasn't
  checked.
